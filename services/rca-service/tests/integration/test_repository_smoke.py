import importlib
import inspect
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncConnection

from rca.core.db import create_engine

pytestmark = pytest.mark.integration

DOMAINS = Path(__file__).resolve().parents[2] / "src" / "rca" / "domains"
REPOSITORIES = sorted(DOMAINS.glob("*/repository.py"))

# "<domain>.<function>" -> a call that runs the repository function once against the migrated
# database. Each domain task adds its entries; a function without one fails the test below.
SMOKE_CALLS: dict[str, Callable[[AsyncConnection], Awaitable[object]]] = {}


def repository_functions() -> set[str]:
    found = set()
    for path in REPOSITORIES:
        domain = path.parent.name
        module = importlib.import_module(f"rca.domains.{domain}.repository")
        for name, function in inspect.getmembers(module, inspect.iscoroutinefunction):
            if function.__module__ == module.__name__ and not name.startswith("_"):
                found.add(f"{domain}.{name}")
    return found


def test_every_repository_function_is_smoked():
    assert repository_functions() - set(SMOKE_CALLS) == set()


async def test_smoke_calls_run(database):
    """Every call once, as blyzk_api, in a transaction that is rolled back: catches SQL that no
    longer matches the schema (a renamed column, a wrong cast) before an endpoint does."""
    engine = create_engine(database.api_url)
    try:
        for key, call in SMOKE_CALLS.items():
            async with engine.connect() as conn:
                transaction = await conn.begin()
                try:
                    await call(conn)
                except Exception as exc:
                    raise AssertionError(f"smoke call {key} failed: {exc!r}") from exc
                finally:
                    await transaction.rollback()
    finally:
        await engine.dispose()

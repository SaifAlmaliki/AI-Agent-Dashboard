import importlib
import inspect
import re
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncConnection

from rca.core.db import create_engine

pytestmark = pytest.mark.integration

DOMAINS = Path(__file__).resolve().parents[2] / "src" / "rca" / "domains"

# "<domain>.<function>" -> a call that runs the repository function once against the migrated
# database. Each domain task adds its entries; a function without one fails the test below.
SMOKE_CALLS: dict[str, Callable[[AsyncConnection], Awaitable[object]]] = {}


def repository_modules(domains: Path) -> list[tuple[str, str]]:
    """(domain, dotted module) of every repository module: `repository.py`, a `repository/`
    package with its modules, and `repository_<part>.py` files next to it."""
    found = []
    for path in sorted(domains.glob("*/repository*")):
        domain = path.parent.name
        base = f"rca.domains.{domain}"
        if path.is_dir():
            found.append((domain, f"{base}.{path.name}"))
            found.extend(
                (domain, f"{base}.{path.name}.{part.stem}")
                for part in sorted(path.glob("*.py"))
                if part.stem != "__init__"
            )
        elif path.suffix == ".py" and re.fullmatch(r"repository(_\w+)?", path.stem):
            found.append((domain, f"{base}.{path.stem}"))
    return found


def repository_functions() -> set[str]:
    found = set()
    for domain, name in repository_modules(DOMAINS):
        module = importlib.import_module(name)
        for function_name, function in inspect.getmembers(module, inspect.iscoroutinefunction):
            if function.__module__ == module.__name__ and not function_name.startswith("_"):
                found.add(f"{domain}.{function_name}")
    return found


def test_repository_modules_are_found_in_every_layout(tmp_path):
    for relative in (
        "alpha/repository.py",
        "beta/repository/__init__.py",
        "beta/repository/reads.py",
        "gamma/repository_writes.py",
        "gamma/service.py",
        "delta/repository.txt",
    ):
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / relative).write_text("")
    assert repository_modules(tmp_path) == [
        ("alpha", "rca.domains.alpha.repository"),
        ("beta", "rca.domains.beta.repository"),
        ("beta", "rca.domains.beta.repository.reads"),
        ("gamma", "rca.domains.gamma.repository_writes"),
    ]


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

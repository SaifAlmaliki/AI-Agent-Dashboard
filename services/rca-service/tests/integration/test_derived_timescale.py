import pytest
from sqlalchemy import text
from tests.unit.test_derived_contract import *  # noqa: F403  (reuse the contract tests)

from rca.core.db import create_engine
from rca.ingest.derived import DerivedStore
from rca.ingest.derived_timescale import TimescaleDerivedStore

pytestmark = pytest.mark.integration

DERIVED_TABLES = ("twin.stops", "twin.incidents", "twin.anomalies")


def test_timescale_derived_store_satisfies_protocol():
    assert isinstance(TimescaleDerivedStore(None), DerivedStore)


@pytest.fixture
async def derived(database):
    # The store runs as twin_app, like the service; only the owner may TRUNCATE.
    owner = create_engine(database.owner_url)
    async with owner.begin() as conn:
        await conn.execute(text(f"TRUNCATE {', '.join(DERIVED_TABLES)}"))
    await owner.dispose()
    engine = create_engine(database.twin_url)
    try:
        yield TimescaleDerivedStore(engine)
    finally:
        await engine.dispose()

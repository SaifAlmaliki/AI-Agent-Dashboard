import asyncio
import os
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from tests.integration.opcua_fault import reset_system, trigger_emergency_stop

from rca.connectors.opcua import NodeMap, OpcuaPointParser, OpcuaSource
from rca.core.models import TagPoint
from rca.core.settings import Settings
from rca.ingest.memory import InMemoryStore
from rca.workers.ingest_mqtt import IngestWorker

pytestmark = pytest.mark.integration

ENDPOINT = os.environ.get("RCA_TEST_OPCUA_ENDPOINT")

if not ENDPOINT:
    pytest.skip(
        "set RCA_TEST_OPCUA_ENDPOINT (e.g. opc.tcp://127.0.0.1:4840/freeopcua/server/) to the "
        "twin-opcua-sim container (docker run -p 127.0.0.1:4840:4840 twin-opcua-sim)",
        allow_module_level=True,
    )

ROOT = Path(__file__).resolve().parents[2]
ASSET = "sim/plant/1/M"


def make_source() -> OpcuaSource:
    settings = Settings(
        _env_file=None,
        RCA_DATABASE_URL="postgresql+asyncpg://x",
        RCA_SHARED_SECRET="x" * 32,
        OPCUA_ENABLED=True,
        OPCUA_ENDPOINT=ENDPOINT,
    )
    return OpcuaSource(settings, NodeMap.load(ROOT / "config" / "opcua-nodes.sim.yaml"))


async def wait_for(source: OpcuaSource, match: Callable[[TagPoint], bool], timeout_s: float):
    async with asyncio.timeout(timeout_s):
        async for point in source.points():
            if match(point):
                return point


@pytest.fixture
async def calm_plant():
    await reset_system(ENDPOINT)
    await asyncio.sleep(2.5)  # the mock processes commands once a second
    yield
    await reset_system(ENDPOINT)


async def test_source_yields_points_from_the_simulator():
    source = make_source()
    points: list[TagPoint] = []
    async with asyncio.timeout(5):
        async for point in source.points():
            points.append(point)
            if len(points) >= 3:
                break

    assert len(points) >= 3
    assert {p.source for p in points} == {"opcua"}
    assert {p.asset_path for p in points} == {ASSET}
    assert all(p.timestamp.utcoffset().total_seconds() == 0 for p in points)
    assert all(p.quality == "good" for p in points)


async def test_every_mapped_node_is_delivered_once_on_subscribe():
    source = make_source()
    seen: dict[str, TagPoint] = {}
    async with asyncio.timeout(8):
        async for point in source.points():
            seen.setdefault(point.tag, point)
            if len(seen) == 6:
                break

    assert set(seen) == {
        "temperature",
        "pressure",
        "flow_rate",
        "motor_speed",
        "system_mode",
        "production_rate",
    }
    assert seen["temperature"].unit == "degC"
    assert isinstance(seen["system_mode"].value, str)


async def test_emergency_stop_is_observed_as_a_mode_change(calm_plant):
    source = make_source()

    before = await wait_for(source, lambda p: p.tag == "system_mode", 5)
    assert before.value == "MANUAL"

    await trigger_emergency_stop(ENDPOINT)
    after = await wait_for(source, lambda p: p.tag == "system_mode" and p.value != before.value, 6)
    # the mock switches to MAINTENANCE and zeroes production; it publishes no value for
    # EmergencyStop that we map, so the mode change is what the twin can see
    assert after.value == "MAINTENANCE"
    assert after.timestamp >= before.timestamp

    await reset_system(ENDPOINT)
    restored = await wait_for(source, lambda p: p.tag == "system_mode" and p.value == "MANUAL", 6)
    assert restored.value == "MANUAL"


@asynccontextmanager
async def no_bus():
    class Bus:
        async def publish(self, events):
            return None

    yield Bus()


async def test_simulator_points_flow_through_the_ingest_worker():
    source = make_source()
    store = InMemoryStore()

    async def two_bursts():
        count = 0
        async for batch in source.batches():
            yield batch
            count += 1
            if count == 2:
                return

    worker = IngestWorker(two_bursts(), OpcuaPointParser(source.stats), store, no_bus, flush_s=0.05)
    async with asyncio.timeout(10):
        await worker.run()

    tags = {t.tag for t in await store.list_tags(ASSET)}
    assert {"temperature", "system_mode"} <= tags
    assert worker.stats["written"] >= 1 and worker.stats["write_dropped"] == 0

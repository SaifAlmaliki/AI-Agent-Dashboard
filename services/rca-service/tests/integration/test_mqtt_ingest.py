import asyncio
import os
import uuid
from pathlib import Path

import aiomqtt
import pytest
from sqlalchemy import text
from tests.integration.test_timescale_store import TABLES

from rca.connectors.mqtt import MqttSource
from rca.core.db import create_engine
from rca.core.settings import Settings
from rca.core.template import load_template
from rca.ingest.bus import BusPublisher
from rca.ingest.timescale import TimescaleStore
from rca.workers.ingest_mqtt import IngestWorker, _build_parser

pytestmark = pytest.mark.integration

HOST = os.environ.get("RCA_TEST_BUS_HOST")
PORT = os.environ.get("RCA_TEST_BUS_PORT")

if not HOST or not PORT:
    pytest.skip(
        "set RCA_TEST_BUS_HOST and RCA_TEST_BUS_PORT to a Mosquitto broker without auth "
        "(it plays the plant broker) and RCA_TEST_DATABASE_URL to a TimescaleDB",
        allow_module_level=True,
    )

ROOT = Path(__file__).resolve().parents[2]
LINES = (ROOT / "tests" / "fixtures" / "maa_stacker7.jsonl").read_bytes().splitlines()
TOPIC = "maa/test"
STACKER = "de.sz/cp/stacking/7"


async def test_fixture_through_mosquitto_into_timescale(database, migrated_url):
    settings = Settings(
        _env_file=None,
        RCA_DATABASE_URL=migrated_url,
        RCA_SHARED_SECRET="x" * 32,
        MQTT_HOST=HOST,
        MQTT_PORT=int(PORT),
        MQTT_TOPICS=TOPIC,
        MQTT_CLIENT_ID=f"twin-test-ingest-{uuid.uuid4().hex[:8]}",
        # same broker as the "plant", but a different host string passes the live-mode guard
        BUS_HOST="localhost",
        BUS_PORT=int(PORT),
    )
    template = load_template(ROOT / "config" / "stacker.yaml")
    owner = create_engine(database.owner_url)
    async with owner.begin() as conn:
        await conn.execute(text(f"TRUNCATE {', '.join(TABLES)}"))
    await owner.dispose()
    engine = create_engine(migrated_url)
    store = TimescaleStore(engine, template)
    worker = IngestWorker(
        MqttSource(settings).messages(),
        _build_parser(settings, template),
        store,
        lambda: BusPublisher(settings),
        flush_s=0.2,
    )
    task = asyncio.create_task(worker.run())
    try:
        await asyncio.sleep(1.0)  # let the worker subscribe before the "plant" talks
        async with aiomqtt.Client(HOST, int(PORT)) as plant:
            for line in LINES:
                await plant.publish(TOPIC, line, qos=1)
        for _ in range(30):
            await asyncio.sleep(0.1)
            if worker.stats["received"] >= len(LINES) and worker.stats["written"]:
                break
        await asyncio.sleep(0.5)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    try:
        tags = await store.list_tags(STACKER)
    finally:
        await engine.dispose()
    assert worker.stats["received"] == len(LINES)
    assert worker.stats["write_dropped"] == 0
    assert tags

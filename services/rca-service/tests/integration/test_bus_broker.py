import asyncio
import os
from datetime import UTC, datetime

import pytest

from rca.core.models import AlarmEvent
from rca.core.settings import Settings
from rca.ingest.bus import BusPublisher, bus_subscribe

pytestmark = pytest.mark.integration

HOST = os.environ.get("RCA_TEST_BUS_HOST")
PORT = os.environ.get("RCA_TEST_BUS_PORT")

if not HOST or not PORT:
    pytest.skip(
        "set RCA_TEST_BUS_HOST and RCA_TEST_BUS_PORT to a Mosquitto broker without auth "
        "(docker run -d --name twin-mqtt-test -p 127.0.0.1:1884:1883 eclipse-mosquitto:2 "
        "mosquitto -c /mosquitto-no-auth.conf)",
        allow_module_level=True,
    )


async def test_alarm_roundtrip_through_mosquitto():
    settings = Settings(
        _env_file=None,
        RCA_DATABASE_URL="postgresql+asyncpg://u:p@localhost/twin",
        RCA_SHARED_SECRET="x" * 32,
        BUS_HOST=HOST,
        BUS_PORT=int(PORT),
    )
    alarm = AlarmEvent(
        asset_path="de.sz/cp/stacking/7/E",
        stacker=7,
        station="E",
        alert_number=12,
        alert_type="alarm",
        text="Blade jam",
        state="active",
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        event_id="evt-1",
        source="mqtt",
    )
    received: list = []

    async def consume() -> None:
        async for event in bus_subscribe(settings):
            received.append(event)
            return

    consumer = asyncio.create_task(consume())
    try:
        async with BusPublisher(settings) as pub:
            # QoS 0, no ack visible from the iterator: republish until the subscriber is live
            for _ in range(50):
                await pub.publish([alarm])
                if received:
                    break
                await asyncio.sleep(0.1)
        await asyncio.wait_for(consumer, timeout=5)
    finally:
        consumer.cancel()

    assert received == [alarm]

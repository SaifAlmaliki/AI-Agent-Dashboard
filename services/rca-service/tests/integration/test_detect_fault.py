import asyncio
import os
from contextlib import suppress

import httpx
import pytest
from tests.conftest import FakeBus, session_headers, session_principal, session_token
from tests.fixtures.builders import at, scripted_fault
from tests.helpers import StaticPrincipals

from rca.api.app import create_app
from rca.core.clock import SourceClock
from rca.core.lock import WriterLock
from rca.ingest.bus import BusPublisher, bus_subscribe
from rca.ingest.derived_timescale import TimescaleDerivedStore
from rca.ingest.timescale import TimescaleStore
from rca.workers.detect import DetectTaskDied, DetectWorker

pytestmark = pytest.mark.integration

HOST = os.environ.get("RCA_TEST_BUS_HOST")
PORT = os.environ.get("RCA_TEST_BUS_PORT")
TIMEOUT_S = 10.0

if not HOST or not PORT:
    pytest.skip(
        "set RCA_TEST_BUS_HOST and RCA_TEST_BUS_PORT to a Mosquitto broker without auth",
        allow_module_level=True,
    )


async def eventually(check, timeout: float = TIMEOUT_S) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not await check():
        assert asyncio.get_running_loop().time() < deadline, "condition not reached"
        await asyncio.sleep(0.05)


async def test_a_scripted_fault_becomes_one_incident_with_its_timeline(
    engine, template, replay_settings
):
    settings = replay_settings.model_copy(update={"BUS_HOST": HOST, "BUS_PORT": int(PORT)})
    store = TimescaleStore(engine, template)
    derived = TimescaleDerivedStore(engine)
    worker = DetectWorker(
        settings,
        template,
        store,
        derived,
        WriterLock(engine),
        lambda: BusPublisher(settings),
        lambda on_status: bus_subscribe(settings, on_status=on_status),
        SourceClock("replay"),
        tick_s=1.0,
        heartbeat_s=1.0,
    )

    async def live() -> bool:
        return worker.stats["live"] or task.done()

    async def ended() -> bool:
        found = await derived.incidents(7, None, at(-1000), at(1000), 10)
        return any(i.ended_at == at(45) for i in found) or task.done()

    task = asyncio.create_task(worker.run())
    try:
        await eventually(live)
        events = scripted_fault()
        await store.write(events)  # what rca-ingest stores while it publishes
        async with BusPublisher(settings) as publisher:
            await publisher.send(events)
        await eventually(ended)
        assert not task.done()
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError, DetectTaskDied):
            await task

    app = create_app(
        settings,
        store=store,
        derived=derived,
        template=template,
        bus_source=FakeBus(),
        principals=StaticPrincipals({session_token(): session_principal()}),
    )
    headers = session_headers()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            listed = await client.get("/v1/incidents", params={"stacker": 7}, headers=headers)
            assert listed.status_code == 200 and len(listed.json()) == 1
            detail = await client.get(f"/v1/incidents/{listed.json()[0]['id']}", headers=headers)

    body = detail.json()
    assert body["incident"]["endedAt"] is not None and len(body["stops"]) == 1
    timeline = body["timeline"]
    assert any(i["kind"] == "alarm" and i["code"] == 51176 for i in timeline)
    assert any(
        i["kind"] == "anomaly" and i["tag"] == "e_stacking_separator_tension" for i in timeline
    )

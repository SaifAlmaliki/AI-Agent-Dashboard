import asyncio
from datetime import timedelta

import pytest
from tests.fixtures.events import T0, alarm, point, tags

from rca.core.clock import SourceClock
from rca.detect.state import StateTracker
from rca.ingest.hub import AlarmMessage, StateMessage, StreamFilter, StreamHub, TagsMessage
from rca.workers.bus_consumer import BusConsumer

pytestmark = pytest.mark.filterwarnings("error")


@pytest.fixture
def parts(template):
    clock = SourceClock("replay")
    tracker = StateTracker(template, 300, clock)
    hub = StreamHub()
    return clock, tracker, hub, hub.register(StreamFilter(assets=["de.sz"]))


async def eventually(check, timeout: float = 2.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while not check():
        assert asyncio.get_running_loop().time() < deadline, "condition not reached"
        await asyncio.sleep(0.005)


def consumer_for(bus, parts, **kw) -> BusConsumer:
    _, tracker, hub, _ = parts
    return BusConsumer(lambda _status: bus, tracker, hub, tick_s=0.01, restart_delay_s=0.01, **kw)


async def test_events_reach_the_tracker_and_the_hub(bus, parts):
    clock, tracker, _, queue = parts
    consumer = consumer_for(bus, parts)
    consumer.start()
    try:
        await bus.push(tags(point(7, "E", "x", 1.0, T0)))
        await bus.push(alarm(10, T0 + timedelta(seconds=1)))
        kinds = [type(await asyncio.wait_for(queue.get(), 2)) for _ in range(3)]
    finally:
        await consumer.stop()
    assert kinds == [TagsMessage, AlarmMessage, StateMessage]
    assert tracker.snapshot()[6].active_alarms == 1
    assert clock.now() == T0 + timedelta(seconds=1)


async def test_tick_broadcasts_staleness_changes(bus, parts):
    clock, tracker, _, queue = parts
    tracker.apply(tags(point(7, "M", "machine_packml_state", 6, T0)))
    assert tracker.snapshot()[6].status == "running"
    consumer = consumer_for(bus, parts)
    consumer.start()
    try:
        clock.observe(T0 + timedelta(seconds=400))
        message = await asyncio.wait_for(queue.get(), 2)
    finally:
        await consumer.stop()
    assert isinstance(message, StateMessage)
    assert message.item.stacker == 7 and message.item.status == "unconfirmed"


async def test_connected_follows_the_source(bus, parts):
    consumer = consumer_for(bus, parts)
    assert consumer.connected is False
    consumer.start()
    await eventually(lambda: consumer.connected)
    await consumer.stop()
    assert consumer.connected is False


async def test_a_crash_is_logged_and_the_consumer_restarts(parts):
    _, tracker, hub, queue = parts
    attempts = []

    def source(_status):
        attempts.append(1)

        async def events():
            if len(attempts) == 1:
                raise RuntimeError("boom")
            yield alarm(10, T0)

        return events()

    consumer = BusConsumer(source, tracker, hub, tick_s=60, restart_delay_s=0.01)
    consumer.start()
    try:
        message = await asyncio.wait_for(queue.get(), 2)
    finally:
        await consumer.stop()
    assert isinstance(message, AlarmMessage) and len(attempts) >= 2


async def test_a_crash_in_the_ticker_restarts_it(parts, monkeypatch, bus):
    clock, tracker, hub, queue = parts
    tracker.apply(tags(point(7, "M", "machine_packml_state", 6, T0)))
    real_tick, calls = tracker.tick, []

    def flaky_tick():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")
        return real_tick()

    monkeypatch.setattr(tracker, "tick", flaky_tick)
    clock.observe(T0 + timedelta(seconds=400))
    consumer = consumer_for(bus, parts)
    consumer.start()
    try:
        message = await asyncio.wait_for(queue.get(), 2)
    finally:
        await consumer.stop()
    assert isinstance(message, StateMessage) and len(calls) >= 2


async def test_a_source_reporting_its_own_status_drives_connected(parts):
    _, tracker, hub, _ = parts
    reports = []

    async def idle():
        reports.append(True)
        await asyncio.sleep(60)
        yield alarm(10, T0)

    def source(status):
        reports.append(status)
        return idle()

    consumer = BusConsumer(source, tracker, hub, reports_status=True, tick_s=60)
    consumer.start()
    await eventually(lambda: bool(reports))
    assert consumer.connected is False  # the source has not said "connected" yet
    reports[0](True)
    assert consumer.connected is True
    await consumer.stop()
    assert consumer.connected is False


async def test_stop_cancels_cleanly_twice(bus, parts):
    consumer = consumer_for(bus, parts)
    consumer.start()
    await consumer.stop()
    await consumer.stop()
    with pytest.raises(RuntimeError):
        consumer.start()
        consumer.start()
    await consumer.stop()

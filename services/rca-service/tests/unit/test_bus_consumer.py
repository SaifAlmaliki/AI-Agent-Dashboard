import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from tests.fixtures.events import T0, alarm, anomaly, incident, point, tags

from rca.core.clock import SourceClock
from rca.core.models import AnomalyEvent, HeartbeatEvent, IncidentEvent
from rca.detect.state import StateTracker
from rca.ingest.hub import (
    AlarmMessage,
    AnomalyMessage,
    IncidentMessage,
    StateMessage,
    StreamFilter,
    StreamHub,
    TagsMessage,
)
from rca.ingest.store import StateInputs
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


async def test_a_heartbeat_is_not_broadcast_and_does_not_hold_up_the_events_after_it(bus, parts):
    clock, tracker, _, queue = parts
    consumer = consumer_for(bus, parts)
    consumer.start()
    try:
        await bus.push(HeartbeatEvent(sent_at=T0))
        await bus.push(alarm(10, T0 + timedelta(seconds=1)))
        message = await asyncio.wait_for(queue.get(), 2)
    finally:
        await consumer.stop()
    assert isinstance(message, AlarmMessage)
    assert consumer.event_errors == 0
    assert clock.now() == T0 + timedelta(seconds=1)


WALL = datetime(2026, 12, 8, 9, 30, tzinfo=UTC)


async def test_incident_event_is_broadcast_and_marks_detect_seen(bus, parts):
    clock, tracker, _, queue = parts
    consumer = consumer_for(bus, parts, wall=lambda: WALL)
    assert consumer.detect_last_seen is None
    consumer.start()
    try:
        await bus.push(IncidentEvent(asset_path="de.sz/cp/stacking/7", item=incident()))
        message = await asyncio.wait_for(queue.get(), 2)
    finally:
        await consumer.stop()
    assert isinstance(message, IncidentMessage) and message.item.stacker == 7
    assert message.model_dump(mode="json")["type"] == "incident"
    assert consumer.detect_last_seen == WALL
    assert tracker.snapshot()[6].last_seen is None
    assert clock.observed is False


async def test_anomaly_event_is_broadcast_and_marks_detect_seen(bus, parts):
    clock, _, _, queue = parts
    consumer = consumer_for(bus, parts, wall=lambda: WALL)
    consumer.start()
    try:
        await bus.push(AnomalyEvent(item=anomaly()))
        message = await asyncio.wait_for(queue.get(), 2)
    finally:
        await consumer.stop()
    assert isinstance(message, AnomalyMessage) and message.item.stacker == 7
    assert consumer.detect_last_seen == WALL
    assert clock.observed is False


async def test_heartbeat_only_marks_detect_seen(bus, parts):
    clock, tracker, hub, queue = parts
    consumer = consumer_for(bus, parts, wall=lambda: WALL)
    before = tracker.snapshot()
    consumer.start()
    try:
        await bus.push(HeartbeatEvent(sent_at=T0))
        await eventually(lambda: consumer.detect_last_seen == WALL)
    finally:
        await consumer.stop()
    assert queue.qsize() == 0 and tracker.snapshot() == before
    assert clock.observed is False and consumer.event_errors == 0


async def test_a_heartbeat_that_is_not_live_neither_sets_nor_advances_detect_seen(bus, parts):
    clock, _, _, _ = parts
    now = [WALL]
    consumer = consumer_for(bus, parts, wall=lambda: now[0])
    consumer.start()
    try:
        await bus.push(HeartbeatEvent(sent_at=T0, live=False))
        await bus.push(alarm(10, T0))  # barrier: the heartbeat was handled before it
        await eventually(lambda: clock.observed)
        assert consumer.detect_last_seen is None

        await bus.push(HeartbeatEvent(sent_at=T0, live=True))
        await eventually(lambda: consumer.detect_last_seen == WALL)

        now[0] = WALL + timedelta(seconds=30)
        await bus.push(HeartbeatEvent(sent_at=T0, live=False))
        await bus.push(alarm(11, T0 + timedelta(seconds=1)))
        await eventually(lambda: clock.now() == T0 + timedelta(seconds=1))
        assert consumer.detect_last_seen == WALL
    finally:
        await consumer.stop()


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


# --- warm-up ------------------------------------------------------------------------------------


def _warm_inputs(state: int, at):
    return StateInputs(
        packml_state=state,
        packml_state_at=at,
        packml_mode=None,
        counters={},
        last_mode=None,
        active_alarms={},
        last_seen=at,
    )


async def test_a_failed_warm_is_retried_until_the_store_answers(bus, parts):
    _, tracker, hub, queue = parts
    calls = []

    async def warm():
        calls.append(1)
        if len(calls) < 3:
            raise ConnectionError("db not ready")
        return tracker.warm(7, _warm_inputs(6, T0))

    consumer = BusConsumer(
        lambda _status: bus,
        tracker,
        hub,
        warm=warm,
        tick_s=60,
        restart_delay_s=0.01,
        warm_retry_s=0.01,
    )
    consumer.request_warm()
    try:
        message = await asyncio.wait_for(queue.get(), 2)
    finally:
        await consumer.stop()
    assert len(calls) == 3
    assert isinstance(message, StateMessage) and message.item.status == "running"


async def test_a_lost_bus_event_is_recovered_by_the_rewarm_on_reconnect(bus, parts):
    clock, tracker, hub, queue = parts
    stored = [_warm_inputs(6, T0)]
    statuses = []

    async def warm():
        return tracker.warm(7, stored[-1])

    def source(status):
        statuses.append(status)
        return bus

    consumer = BusConsumer(
        source, tracker, hub, warm=warm, reports_status=True, tick_s=60, restart_delay_s=0.01
    )
    consumer.start()
    await eventually(lambda: bool(statuses))
    statuses[0](True)
    first = await asyncio.wait_for(queue.get(), 2)
    assert first.item.status == "running"
    statuses[0](False)
    stored.append(_warm_inputs(2, T0 + timedelta(seconds=30)))  # the stop event was lost
    statuses[0](True)
    try:
        second = await asyncio.wait_for(queue.get(), 2)
    finally:
        await consumer.stop()
    assert second.item.status == "stopped" and second.item.packml_state == 2


async def test_a_throwing_event_does_not_restart_the_subscription(parts, monkeypatch):
    _, tracker, hub, queue = parts
    attempts = []
    real_apply = tracker.apply

    def flaky_apply(event):
        if getattr(event, "alert_number", None) == 1:
            raise RuntimeError("bad event")
        return real_apply(event)

    monkeypatch.setattr(tracker, "apply", flaky_apply)

    def source(_status):
        attempts.append(1)

        async def events():
            yield alarm(1, T0)
            yield alarm(2, T0 + timedelta(seconds=1))
            await asyncio.sleep(60)

        return events()

    consumer = BusConsumer(source, tracker, hub, tick_s=60, restart_delay_s=0.01)
    consumer.start()
    try:
        message = await asyncio.wait_for(queue.get(), 2)
    finally:
        await consumer.stop()
    assert isinstance(message, AlarmMessage) and message.item.alert_number == 2
    assert attempts == [1] and consumer.event_errors == 1

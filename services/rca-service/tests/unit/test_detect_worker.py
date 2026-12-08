import asyncio
from collections.abc import Awaitable, Callable, Sequence
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta

import pytest
from structlog.testing import capture_logs
from tests.fixtures.derived_rows import (
    all_incidents,
    fail_once,
    row_counts,
    run_catch_up,
    snapshot,
)
from tests.fixtures.gap_bus import GapBus
from tests.fixtures.stacker_events import (
    STATE,
    T0,
    alarm,
    at,
    batch,
    packml,
    point,
    scripted_fault,
)

from rca.core.clock import MAX_SKEW, SourceClock
from rca.core.lock import InMemoryWriterLock
from rca.core.models import (
    AnomalyEvent,
    BusEvent,
    BusMessage,
    HeartbeatEvent,
    IncidentEvent,
)
from rca.detect.pipeline import DerivedChanges
from rca.ingest.derived_memory import InMemoryDerivedStore
from rca.ingest.memory import InMemoryStore
from rca.workers.detect import (
    DetectTaskDied,
    DetectWorker,
    WriterLockBusy,
    recompute_command,
    run_retention,
    serve,
)
from rca.workers.detect_replay import recompute

LOCK_MESSAGE = "stop rca-detect first (docker compose stop rca-detect)"
LATER = at(100_000)
DAY = timedelta(days=1)


class RecordingPublisher:
    def __init__(self) -> None:
        self.events: list[BusMessage] = []

    def factory(self):
        @asynccontextmanager
        async def opened():
            yield self

        return opened()

    async def send(self, events: Sequence[BusMessage]) -> None:
        self.events.extend(events)

    def of(self, kind: type) -> list:
        return [e for e in self.events if isinstance(e, kind)]


async def connected(source, on_status):
    """A bus subscription that is up from the start and never drops."""
    on_status(True)
    async for event in source:
        yield event


class FailingDerived(InMemoryDerivedStore):
    def __init__(self, error: Exception) -> None:
        super().__init__()
        self.error = error
        self.attempts = 0

    async def upsert_stop(self, stop) -> None:
        self.attempts += 1
        raise self.error


async def no_sleep(_seconds: float) -> None:
    return None


async def broken_sleep(_seconds: float) -> None:
    raise RuntimeError("sleep blew up")


async def eventually(check: Callable[[], Awaitable[object] | object], timeout: float = 3.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        result = check()
        if asyncio.iscoroutine(result):
            result = await result
        if result:
            return
        assert asyncio.get_running_loop().time() < deadline, "condition not reached"
        await asyncio.sleep(0.01)


@asynccontextmanager
async def running(worker: DetectWorker):
    task = asyncio.create_task(worker.run())
    try:
        yield task
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError, DetectTaskDied):
            await task


@pytest.fixture
def publisher() -> RecordingPublisher:
    return RecordingPublisher()


@pytest.fixture
def make_worker(template, replay_settings, store, derived, publisher, bus):
    def make(**overrides) -> DetectWorker:
        kwargs = {
            "store": store,
            "derived": derived,
            "lock": InMemoryWriterLock(),
            "publisher_factory": publisher.factory,
            "bus_source": lambda on_status: connected(bus, on_status),
            "clock": SourceClock("replay"),
            "tick_s": 0.02,
            "heartbeat_s": 3600,
            "retention_s": 3600,
            "sleep": no_sleep,
            **overrides,
        }
        return DetectWorker(
            replay_settings,
            template,
            kwargs.pop("store"),
            kwargs.pop("derived"),
            kwargs.pop("lock"),
            kwargs.pop("publisher_factory"),
            kwargs.pop("bus_source"),
            kwargs.pop("clock"),
            **kwargs,
        )

    return make


async def fault_published(derived, publisher) -> bool:
    published = publisher.of(IncidentEvent)
    return (
        bool(await all_incidents(derived))
        and bool(published)
        and published[-1].item.ended_at == at(45)
    )


async def test_worker_writes_and_publishes_incident(make_worker, derived, publisher, bus):
    worker = make_worker()
    async with running(worker):
        for event in scripted_fault():
            await bus.push(event)
        await eventually(lambda: fault_published(derived, publisher))

    [incident] = await all_incidents(derived)
    assert incident.ended_at == at(45) and incident.stop_count == 1
    assert publisher.of(IncidentEvent)[-1] == IncidentEvent(
        asset_path="de.sz/cp/stacking/7", item=incident
    )
    [stop] = await derived.stops_for_incident(incident.id)
    assert stop.started_at == at(0) and stop.alarm_count == 1
    anomalies = await derived.anomalies(7, at(-200), at(200), 10)
    assert anomalies
    last_published = {e.item.id: e.item for e in publisher.of(AnomalyEvent)}
    assert {a.id: a for a in anomalies} == last_published
    assert worker.stats["written"] >= 3 and worker.stats["write_dropped"] == 0


async def test_derived_messages_on_the_bus_are_not_fed(make_worker, bus, publisher):
    worker = make_worker()
    async with running(worker):
        await bus.push(HeartbeatEvent(sent_at=T0))
        await bus.push(packml(6, 0))
        await eventually(lambda: worker.stats["received"] == 1)
    assert worker.stats["fed"] <= 1


async def test_catch_up_records_stop_that_happened_while_down(
    make_worker, store, derived, publisher
):
    await store.write(scripted_fault())
    worker = make_worker()

    async with running(worker):
        await eventually(lambda: worker.stats["caught_up"] > 0)
        [incident] = await all_incidents(derived)

    assert incident.id and incident.ended_at == at(45)
    assert [s.started_at for s in await derived.stops_for_incident(incident.id)] == [at(0)]
    assert publisher.of(IncidentEvent)[-1].item == incident


async def incidents_near(derived, moment: datetime) -> list:
    return await derived.incidents(7, None, moment - timedelta(hours=1), moment + DAY, 100)


class RangeRecordingStore(InMemoryStore):
    def __init__(self) -> None:
        super().__init__()
        self.ranges: list[tuple[datetime, datetime]] = []

    async def iter_events(self, stackers, start, end):
        self.ranges.append((start, end))
        async for event in super().iter_events(stackers, start, end):
            yield event


async def test_catch_up_on_old_replay_data_reads_the_store_once_up_to_now(
    make_worker, derived, template
):
    store = RangeRecordingStore()  # the fault is months before the wall clock
    await store.write(scripted_fault())

    worker = make_worker(store=store)
    async with running(worker):
        await eventually(lambda: worker.stats["live"], timeout=1.0)

    assert worker.stats["caught_up"] == len(scripted_fault())
    [(start, end)] = store.ranges
    assert start < at(0) < at(45) < end and end > datetime.now(UTC) - timedelta(minutes=1)


async def test_catch_up_reads_up_to_what_a_stacker_that_leads_the_gateway_may_have_stored(
    make_worker, derived, template
):
    store = RangeRecordingStore()
    wall = datetime.now(UTC)
    await store.write(
        [
            batch(point(STATE, 6, wall - timedelta(seconds=100))),
            batch(point(STATE, 2, wall + timedelta(seconds=100))),
            batch(point(STATE, 6, wall + timedelta(seconds=160))),
        ]
    )

    worker = make_worker(store=store)
    async with running(worker):
        await eventually(lambda: incidents_near(derived, wall))

    [(_, end)] = store.ranges
    assert end >= wall + MAX_SKEW
    [incident] = await incidents_near(derived, wall)
    assert incident.ended_at == wall + timedelta(seconds=160)


async def test_live_events_that_catch_up_already_replayed_are_not_counted_twice(
    make_worker, store, derived, bus
):
    await store.write(scripted_fault())
    for event in scripted_fault():
        await bus.push(event)
    worker = make_worker()

    async with running(worker):
        await eventually(lambda: worker.stats["fed"] == len(scripted_fault()))

    assert worker.stats["duplicates"] > 0
    [incident] = await all_incidents(derived)
    assert incident.stop_count == 1
    [stop] = await derived.stops_for_incident(incident.id)
    assert stop.alarm_count == 1


async def test_retention_waits_for_source_clock(store, derived):
    clock = SourceClock("replay")
    old, new = at(0) - timedelta(days=31), at(0)
    await store.write([batch(point("x", 1.0, old)), batch(point("x", 2.0, new))])
    start, end = old - timedelta(days=1), new + timedelta(days=1)

    assert await run_retention(store, derived, clock, 30) is False
    assert len(await store.points("de.sz/cp/stacking/7", ["x"], start, end)) == 2  # nothing deleted

    clock.observe(new)
    assert await run_retention(store, derived, clock, 30) is True
    left = await store.points("de.sz/cp/stacking/7", ["x"], start, end)
    assert [p.timestamp for p in left] == [new]


async def test_retention_purges_derived_rows_of_the_source_clock(template, store, derived):
    await store.write(scripted_fault())
    await run_catch_up(template, store, derived)
    clock = SourceClock("replay")
    clock.observe(at(0) + timedelta(days=31))

    assert await run_retention(store, derived, clock, 30) is True
    assert await row_counts(derived) == (0, 0, 0)


async def test_live_retention_uses_the_wall_clock(store, derived):
    assert await run_retention(store, derived, SourceClock("live"), 30) is True


async def test_recompute_refuses_when_locked(template, store, derived, replay_settings, capsys):
    lock = InMemoryWriterLock(held_elsewhere=True)
    with pytest.raises(WriterLockBusy, match="stop rca-detect first"):
        await recompute(replay_settings, template, store, derived, lock, 7, at(-200), at(300))

    code = await recompute_command(
        replay_settings, template, store, derived, lock, 7, at(-200), at(300)
    )

    assert code == 2
    assert capsys.readouterr().err == LOCK_MESSAGE + "\n"


async def test_recompute_command_prints_the_report(
    template, store, derived, replay_settings, capsys
):
    await store.write(scripted_fault())

    code = await recompute_command(
        replay_settings, template, store, derived, InMemoryWriterLock(), 7, at(-200), at(300)
    )

    assert code == 0
    out = capsys.readouterr().out
    assert "stops=1 short=0 incidents=1 anomalies=2 dismissals_kept=0 dismissals_dropped=0" in out


async def test_worker_refuses_to_start_when_locked(make_worker):
    worker = make_worker(lock=InMemoryWriterLock(held_elsewhere=True))
    with pytest.raises(WriterLockBusy):
        await worker.run()


async def test_worker_releases_the_lock_when_stopped(make_worker):
    lock = InMemoryWriterLock()
    worker = make_worker(lock=lock)
    async with running(worker):
        await eventually(lambda: lock.held)
    assert not lock.held


async def test_worker_exits_when_a_task_dies(make_worker, bus):
    worker = make_worker(derived=FailingDerived(ConnectionError("db down")), sleep=broken_sleep)
    for event in scripted_fault():
        await bus.push(event)
    with capture_logs() as logs, pytest.raises(DetectTaskDied):
        await asyncio.wait_for(worker.run(), 5)

    died = [e for e in logs if e["event"] == "detect_task_died"]
    assert [e["task"] for e in died] == ["detect-writer"]
    assert any(e["event"] == "detect_stopped" for e in logs)


async def test_worker_exits_when_the_ticker_hits_a_bug(make_worker, monkeypatch):
    worker = make_worker()

    def broken() -> DerivedChanges:
        raise ValueError("pipeline bug")

    monkeypatch.setattr(worker._pipeline, "tick", broken)
    with capture_logs() as logs, pytest.raises(DetectTaskDied):
        await asyncio.wait_for(worker.run(), 5)
    assert [e["task"] for e in logs if e["event"] == "detect_task_died"] == ["detect-ticker"]


async def test_worker_exits_when_the_lock_is_lost(make_worker):
    lock = InMemoryWriterLock()
    worker = make_worker(lock=lock, lock_check_s=0.01)
    task = asyncio.create_task(worker.run())
    await eventually(lambda: lock.held)
    lock.lose()

    with pytest.raises(DetectTaskDied, match="LockLost"):
        await asyncio.wait_for(task, 5)
    assert not lock.held


async def test_a_failing_write_is_retried_then_dropped_and_the_worker_lives(
    make_worker, store, bus
):
    derived = FailingDerived(ConnectionError("db down"))
    worker = make_worker(derived=derived)
    async with running(worker) as task:
        for event in scripted_fault():
            await bus.push(event)
        await eventually(lambda: worker.stats["write_dropped"] >= 1)
        assert not task.done()
    assert derived.attempts % 4 == 0  # the first try and three retries per stop


async def test_a_poison_event_is_counted_and_the_worker_lives(make_worker, bus, monkeypatch):
    worker = make_worker()
    real_feed = worker._pipeline.feed
    calls = []

    def feed(event):
        calls.append(event)
        if len(calls) == 1:
            raise ValueError("bad event")
        return real_feed(event)

    monkeypatch.setattr(worker._pipeline, "feed", feed)
    async with running(worker):
        await bus.push(packml(6, 0))
        await bus.push(packml(6, 1))
        await eventually(lambda: worker.stats["fed"] == 1)
    assert worker.stats["event_errors"] == 1


async def test_heartbeat_published(make_worker, publisher):
    worker = make_worker(heartbeat_s=0.01)
    async with running(worker):
        await eventually(lambda: len(publisher.of(HeartbeatEvent)) >= 2)


async def test_heartbeat_carries_the_live_state(make_worker, publisher, template):
    store = GatedStore(template)
    await store.write(scripted_fault())
    worker = make_worker(store=store, heartbeat_s=0.01)
    async with running(worker):
        await eventually(lambda: worker._catch_up_began)
        await eventually(lambda: len(publisher.of(HeartbeatEvent)) >= 2)
        assert {h.live for h in publisher.of(HeartbeatEvent)} == {False}
        store.gate.set()
        await eventually(lambda: worker.stats["live"])
        await eventually(lambda: publisher.of(HeartbeatEvent)[-1].live)


async def test_stats_are_logged_periodically(make_worker):
    worker = make_worker(stats_interval_s=0.02)
    with capture_logs() as logs:
        async with running(worker):
            await eventually(lambda: any(e["event"] == "detect_stats" for e in logs))
    stats = next(e for e in logs if e["event"] == "detect_stats")
    assert {"duplicates", "skipped", "written", "write_dropped", "buffer_dropped"} <= stats.keys()


async def test_events_buffered_during_catch_up_are_dropped_oldest_first(make_worker, store, bus):
    worker = make_worker(buffer_max=2)
    worker._live = False
    for seconds in range(5):
        await bus.push(packml(6, seconds))
    consume = asyncio.create_task(worker._consume_bus())
    await eventually(lambda: worker.stats["received"] == 5)
    consume.cancel()

    assert worker.stats["buffer_dropped"] == 3
    assert [e.items[0].timestamp for e in worker._buffer] == [at(3), at(4)]


async def test_a_poison_event_in_the_store_is_counted_and_catch_up_goes_on(
    make_worker, store, derived, monkeypatch
):
    await store.write(scripted_fault())
    worker = make_worker()
    fail_once(monkeypatch, worker._pipeline, "feed")

    async with running(worker):
        await eventually(lambda: worker.stats["caught_up"] == len(scripted_fault()))
        await eventually(lambda: all_incidents(derived))

    assert worker.stats["event_errors"] == 1


def gap_worker(make_worker, bus: GapBus, **overrides) -> DetectWorker:
    return make_worker(bus_source=bus.source, **overrides)


async def test_a_stop_in_a_bus_gap_is_recorded_after_the_reconnect(make_worker, store, derived):
    bus = GapBus()
    worker = gap_worker(make_worker, bus)
    live = [packml(6, -100)]
    in_the_gap = [packml(2, 0), packml(6, 45)]
    after = batch(point("x", 1.0, at(100)))
    async with running(worker):
        await eventually(lambda: bus.connected)
        await store.write(live)
        for event in live:
            await bus.push(event)
        await eventually(lambda: worker.stats["fed"] == 1)

        bus.disconnect()
        await store.write(in_the_gap)  # ingest stored it, but the bus lost it
        for event in in_the_gap:
            await bus.push(event)
        bus.connect()
        await store.write([after])
        await bus.push(after)
        await eventually(lambda: all_incidents(derived))

    [incident] = await all_incidents(derived)
    assert (incident.started_at, incident.ended_at) == (at(0), at(45))
    assert worker.stats["reconnects"] == 1 and worker.stats["gap_catch_ups"] == 1


async def test_a_heal_reads_points_stamped_after_the_wall_clock(make_worker, store, derived):
    wall = datetime.now(UTC)

    def state(value: int, seconds: float):
        return batch(point(STATE, value, wall + timedelta(seconds=seconds)))

    bus = GapBus()
    worker = gap_worker(make_worker, bus)
    async with running(worker):
        await eventually(lambda: bus.connected)
        await store.write([state(6, -100)])
        await bus.push(state(6, -100))
        await eventually(lambda: worker.stats["fed"] == 1)

        bus.disconnect()
        await store.write([state(2, 100), state(6, 160)])  # a stacker leading the gateway by 100 s
        bus.connect()
        after = state(6, 200)
        await store.write([after])
        await bus.push(after)
        await eventually(lambda: incidents_near(derived, wall))

    [incident] = await incidents_near(derived, wall)
    assert incident.ended_at == wall + timedelta(seconds=160)


async def test_a_heal_reads_an_alarm_stamped_a_quarter_of_an_hour_before_the_outage(
    make_worker, store, derived
):
    bus = GapBus()
    worker = gap_worker(make_worker, bus)
    live = [packml(6, -100), packml(2, 0), batch(point("x", 1.0, at(900)))]
    async with running(worker):
        await eventually(lambda: bus.connected)
        await store.write(live)
        for event in live:
            await bus.push(event)
        await eventually(lambda: worker.stats["fed"] == 3)

        bus.disconnect()
        await store.write([alarm(51176, at(-5)), packml(6, 960)])  # the alarm arrived 15 min late
        bus.connect()
        after = batch(point("x", 2.0, at(1000)))
        await store.write([after])
        await bus.push(after)
        await eventually(lambda: ended(derived))

    [incident] = await all_incidents(derived)
    assert incident.title == "alarm 51176"
    [stop] = await derived.stops_for_incident(incident.id)
    assert (stop.first_alarm, stop.alarm_count) == ("alarm 51176", 1)


async def ended(derived) -> bool:
    return any(i.ended_at is not None for i in await all_incidents(derived))


async def test_an_out_of_scope_stacker_that_leads_does_not_move_the_heal_start(
    make_worker, store, derived
):
    bus = GapBus()
    worker = gap_worker(make_worker, bus)
    async with running(worker):
        await eventually(lambda: bus.connected)
        await store.write([packml(6, -100)])
        for event in (packml(6, -100), packml(6, 120, stacker=8)):
            await bus.push(event)
        await eventually(lambda: worker.stats["received"] == 2)
        assert worker._last_event_time == at(-100)

        bus.disconnect()
        await store.write([packml(2, 0), packml(6, 45)])  # before the other stacker's 120
        bus.connect()
        after = batch(point("x", 1.0, at(200)))
        await store.write([after])
        await bus.push(after)
        await eventually(lambda: all_incidents(derived))

    [incident] = await all_incidents(derived)
    assert (incident.started_at, incident.ended_at) == (at(0), at(45))


async def test_the_ticker_waits_while_the_bus_is_down_or_a_heal_is_pending(make_worker, store):
    bus = GapBus()
    worker = gap_worker(make_worker, bus)
    ticks = []
    real_tick = worker._pipeline.tick
    worker._pipeline.tick = lambda: ticks.append(1) or real_tick()
    async with running(worker):
        await eventually(lambda: len(ticks) >= 2)

        bus.disconnect()
        await asyncio.sleep(0.1)  # a tick may be under way
        down = len(ticks)
        await asyncio.sleep(0.15)
        assert len(ticks) == down

        bus.connect()
        await asyncio.sleep(0.15)
        assert len(ticks) == down  # the gap is healed with the next message

        await bus.push(batch(point("x", 1.0, at(10))))
        await eventually(lambda: len(ticks) > down)


async def test_catch_up_waits_for_the_first_bus_connection(make_worker, store, derived):
    await store.write(scripted_fault())
    bus = GapBus(connected=False)
    worker = gap_worker(make_worker, bus)
    async with running(worker):
        await asyncio.sleep(0.15)
        assert worker.stats["caught_up"] == 0 and not await all_incidents(derived)

        bus.connect()
        await eventually(lambda: all_incidents(derived))
    assert worker.stats["reconnects"] == 0  # the first connection is not a gap


async def test_catch_up_goes_ahead_when_the_bus_never_connects(make_worker, store, derived):
    await store.write(scripted_fault())
    worker = gap_worker(make_worker, GapBus(connected=False), bus_wait_s=0.05)
    with capture_logs() as logs:
        async with running(worker):
            await eventually(lambda: all_incidents(derived))
    assert any(e["event"] == "detect_bus_not_connected" for e in logs)


async def test_a_connection_that_comes_late_is_a_gap_to_heal(make_worker, store, derived):
    await store.write([packml(6, -100)])
    bus = GapBus(connected=False)
    worker = gap_worker(make_worker, bus, bus_wait_s=0.05)
    async with running(worker):
        await eventually(lambda: worker._live)
        await store.write([packml(2, 0), packml(6, 45)])
        bus.connect()
        await bus.push(batch(point("x", 1.0, at(100))))
        await eventually(lambda: all_incidents(derived))
    assert worker.stats["reconnects"] == 1


class GatedStore(InMemoryStore):
    """A store whose event replay (the catch-up) does not start until the test opens the gate."""

    def __init__(self, template) -> None:
        super().__init__(template)
        self.gate = asyncio.Event()

    async def iter_events(self, *args):
        await self.gate.wait()
        async for event in super().iter_events(*args):
            yield event


class HeldOpenStore(InMemoryStore):
    """A store whose event replay hands out its events and then stays open until released, so the
    test can change the world while the catch-up is still running."""

    def __init__(self, template) -> None:
        super().__init__(template)
        self.replayed = asyncio.Event()
        self.release = asyncio.Event()

    async def iter_events(self, *args):
        async for event in super().iter_events(*args):
            yield event
        self.replayed.set()
        await self.release.wait()


async def test_a_reconnect_during_the_catch_up_heals_from_before_the_outage(
    make_worker, template, derived
):
    store = HeldOpenStore(template)
    await store.write([packml(6, -100)])
    bus = GapBus()
    worker = gap_worker(make_worker, bus, store=store)
    async with running(worker):
        await asyncio.wait_for(store.replayed.wait(), 3)  # the catch-up has read the store

        bus.disconnect()
        await store.write([packml(2, 0), packml(6, 45)])  # ingest stored it, the bus lost it
        bus.connect()
        late = packml(6, 500)  # the first live event: a PackML point, long after the outage
        await store.write([late])
        await bus.push(late)
        await eventually(lambda: worker.stats["received"] == 1)
        store.release.set()
        await eventually(lambda: worker._live)

        after = batch(point("x", 2.0, at(600)))
        await store.write([after])
        await bus.push(after)
        await eventually(lambda: all_incidents(derived))

    [incident] = await all_incidents(derived)
    assert (incident.started_at, incident.ended_at) == (at(0), at(45))
    assert worker.stats["reconnects"] == 1 and worker.stats["gap_catch_ups"] == 1


async def test_several_reconnects_keep_the_earliest_heal_start(make_worker, store):
    bus = GapBus()
    worker = gap_worker(make_worker, bus)
    async with running(worker):
        await eventually(lambda: worker._live)
        worker._last_event_time = at(100)
        worker._on_status(True)
        worker._last_event_time = at(300)
        worker._on_status(True)
        assert worker._heal_from == at(100)


class ScriptedStore(InMemoryStore):
    """Each event replay hands out its events, tells the test, then waits for that replay's gate
    (if the test made one), so the test can act between a replay's read and its end."""

    def __init__(self, template) -> None:
        super().__init__(template)
        self.gates: dict[int, asyncio.Event] = {}
        self.replayed: dict[int, asyncio.Event] = {}
        self.calls = 0

    def hold(self, call: int) -> None:
        self.gates[call] = asyncio.Event()
        self.replayed[call] = asyncio.Event()

    async def iter_events(self, *args):
        call, self.calls = self.calls, self.calls + 1
        async for event in super().iter_events(*args):
            yield event
        if call in self.gates:
            self.replayed[call].set()
            await self.gates[call].wait()


async def test_a_second_reconnect_during_the_heal_is_healed_before_the_buffer_is_drained(
    make_worker, template, derived
):
    store = ScriptedStore(template)
    await store.write([packml(6, -100)])
    store.hold(0)  # the catch-up
    store.hold(1)  # the first heal
    bus = GapBus()
    worker = gap_worker(make_worker, bus, store=store)
    async with running(worker):
        await asyncio.wait_for(store.replayed[0].wait(), 3)
        bus.disconnect()
        await store.write([packml(2, 0), packml(6, 45)])  # first outage
        bus.connect()
        store.gates[0].set()
        await asyncio.wait_for(store.replayed[1].wait(), 3)  # the first heal has read the store

        bus.disconnect()
        await store.write([packml(2, 1000), packml(6, 1045)])  # second outage
        bus.connect()
        late = packml(6, 1500)  # buffered: newer than both outages
        await store.write([late])
        await bus.push(late)
        await eventually(lambda: worker.stats["received"] == 1)
        store.gates[1].set()
        await eventually(lambda: worker._live)

    incidents = sorted(await all_incidents(derived), key=lambda i: i.started_at)
    assert [(i.started_at, i.ended_at) for i in incidents] == [
        (at(0), at(45)),
        (at(1000), at(1045)),
    ]
    assert worker.stats["reconnects"] == 2 and worker.stats["gap_catch_ups"] == 2


async def test_stats_say_whether_the_worker_is_live(make_worker, template):
    store = GatedStore(template)
    await store.write(scripted_fault())
    worker = make_worker(store=store)
    async with running(worker):
        await eventually(lambda: worker._catch_up_began)
        assert worker.stats["live"] is False
        store.gate.set()
        await eventually(lambda: worker.stats["live"])


async def test_lock_loss_during_a_long_catch_up_is_fatal(make_worker, template):
    store = GatedStore(template)
    await store.write(scripted_fault())
    lock = InMemoryWriterLock()
    worker = make_worker(store=store, lock=lock, lock_check_s=0.01)
    task = asyncio.create_task(worker.run())
    await eventually(lambda: lock.held)
    lock.lose()
    with pytest.raises(DetectTaskDied, match="LockLost"):
        await asyncio.wait_for(task, 5)


async def test_heartbeat_is_published_during_a_long_catch_up(make_worker, publisher, template):
    store = GatedStore(template)
    await store.write(scripted_fault())
    worker = make_worker(store=store, heartbeat_s=0.01)
    async with running(worker):
        await eventually(lambda: len(publisher.of(HeartbeatEvent)) >= 2)
        assert worker.stats["caught_up"] == 0


async def test_serve_logs_a_busy_lock_and_returns_a_failure_code(make_worker):
    worker = make_worker(lock=InMemoryWriterLock(held_elsewhere=True))
    with capture_logs() as logs:
        assert await serve(worker) == 1
    [busy] = [e for e in logs if e["event"] == "detect_lock_busy"]
    assert busy["message"] == LOCK_MESSAGE


async def test_the_write_queue_is_capped_and_the_drops_are_counted(make_worker, bus):
    gate = asyncio.Event()

    class Stuck(InMemoryDerivedStore):
        async def upsert_stop(self, stop) -> None:
            await gate.wait()

    worker = make_worker(derived=Stuck(), queue_max=1, write_timeout_s=60)
    async with running(worker):
        for event in scripted_fault():
            await bus.push(event)
        await eventually(lambda: worker.stats["fed"] == len(scripted_fault()))
        assert worker.stats["write_dropped"] > 0
        gate.set()


def arrival_order_events() -> list[BusEvent]:
    """What the bus delivers (arrival order), and what the store then holds in time order:
    the scripted fault, a 60-s stop, an 8-s stop with stacker 8's PLC clock 49 s ahead delivering
    its point first, three re-reports of an alarm that is stamped 5 s before the 60-s stop and
    arrives 17 min after it ended, a 60-s stop whose PackML state comes before its mode in one
    message, and an alarm stamped 30 s before that stop that arrives 5 min after it ended."""
    return [
        *scripted_fault(),
        packml(2, 1000),
        packml(6, 1060),
        packml(6, 2049, stacker=8),
        packml(2, 2001),
        packml(6, 2009),
        *(alarm(11, at(995), text="late alarm A", event_id=f"report-{n}") for n in range(3)),
        batch(point(STATE, 2, at(3100)), point("machine_packml_mode", 3, at(3100))),
        packml(6, 3160),
        batch(point("x", 1.0, at(3400))),
        alarm(12, at(3070), text="late alarm B"),
    ]


async def test_live_and_recompute_produce_the_same_rows(
    template, replay_settings, make_worker, bus, store
):
    events = arrival_order_events()
    await store.write(events)
    reference = InMemoryDerivedStore()
    await recompute(
        replay_settings, template, store, reference, InMemoryWriterLock(), 7, at(-200), at(4000)
    )
    live = InMemoryDerivedStore()
    worker = make_worker(store=InMemoryStore(template), derived=live)

    async def settled() -> bool:
        incidents = await all_incidents(live)
        titles = {i.title for i in incidents}
        return (
            len(incidents) == 3
            and all(i.status == "resolved" for i in incidents)
            and {"late alarm A", "late alarm B"} <= titles
        )

    async with running(worker):
        for event in events:
            await bus.push(event)
        await eventually(lambda: worker.stats["fed"] == len(events))
        await eventually(settled)

    expected = await snapshot(reference)
    assert len(expected["incidents"]) == 3 and expected["anomalies"]
    stops = {s["started_at"]: s for s in expected["stops"]}
    assert (stops[at(2001)]["short"], stops[at(2001)]["incident_id"]) == (True, None)
    assert stops[at(3100)]["packml_mode"] == 3
    assert (stops[at(1000)]["first_alarm"], stops[at(1000)]["alarm_count"]) == ("late alarm A", 1)
    assert stops[at(3100)]["first_alarm"] == "late alarm B"
    assert await snapshot(live) == expected

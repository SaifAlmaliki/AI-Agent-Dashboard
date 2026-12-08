import asyncio
from collections.abc import Awaitable, Callable, Sequence
from contextlib import asynccontextmanager, suppress
from datetime import timedelta

import pytest
from structlog.testing import capture_logs
from tests.fixtures.derived_rows import (
    all_incidents,
    fail_once,
    row_counts,
    run_catch_up,
)
from tests.fixtures.stacker_events import T0, at, batch, packml, point, scripted_fault

from rca.core.clock import SourceClock
from rca.core.lock import InMemoryWriterLock
from rca.core.models import (
    AnomalyEvent,
    BusMessage,
    HeartbeatEvent,
    IncidentEvent,
)
from rca.detect.pipeline import DerivedChanges
from rca.ingest.derived_memory import InMemoryDerivedStore
from rca.workers.detect import (
    DetectTaskDied,
    DetectWorker,
    WriterLockBusy,
    recompute_command,
    run_retention,
)
from rca.workers.detect_replay import recompute

LOCK_MESSAGE = "stop rca-detect first (docker compose stop rca-detect)"
LATER = at(100_000)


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
            "bus_source": lambda: bus,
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

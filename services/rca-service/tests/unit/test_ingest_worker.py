import asyncio
from collections.abc import Sequence
from contextlib import asynccontextmanager
from pathlib import Path

import aiomqtt
import pytest
from structlog.testing import capture_logs

from rca.connectors.maa import MaaParser
from rca.core.models import BusEvent
from rca.core.template import Scope, load_template
from rca.ingest.memory import InMemoryStore
from rca.workers.ingest_mqtt import IngestTaskDied, IngestWorker

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = load_template(ROOT / "config" / "stacker.yaml")
LINES = (ROOT / "tests" / "fixtures" / "maa_stacker7.jsonl").read_bytes().splitlines()
STACKER = "de.sz/cp/stacking/7"


def make_parser() -> MaaParser:
    return MaaParser(
        TEMPLATE,
        overview_scope=Scope.parse("stacking:*"),
        rca_scope=Scope.parse("stacking:7"),
        source="mqtt",
    )


async def source_of(payloads):
    for payload in payloads:
        yield payload


async def no_sleep(_seconds: float) -> None:
    return None


class FakePublisher:
    def __init__(self) -> None:
        self.events: list[BusEvent] = []
        self.opens = 0
        self.closes = 0
        self.fail_publishes = 0
        self.fail_opens = 0
        self.publish_error: Exception = aiomqtt.MqttError("bus down")
        self.open_error: Exception = aiomqtt.MqttError("cannot connect")
        self.block = False

    def factory(self):
        @asynccontextmanager
        async def opened():
            self.opens += 1
            if self.fail_opens:
                self.fail_opens -= 1
                raise self.open_error
            try:
                yield self
            finally:
                self.closes += 1

        return opened()

    async def send(self, events: Sequence[BusEvent]) -> None:
        if self.block:
            await asyncio.Event().wait()
        if self.fail_publishes:
            self.fail_publishes -= 1
            raise self.publish_error
        self.events.extend(events)


class FlakyStore(InMemoryStore):
    def __init__(self, failures: int) -> None:
        super().__init__(TEMPLATE)
        self.failures = failures
        self.attempts = 0

    async def write(self, events):
        self.attempts += 1
        if self.failures:
            self.failures -= 1
            raise ConnectionError("db down")
        await super().write(events)


def make_worker(source, store, publisher, **kwargs) -> IngestWorker:
    kwargs.setdefault("sleep", no_sleep)
    kwargs.setdefault("bus_reopen_s", 0)
    return IngestWorker(source, make_parser(), store, publisher.factory, **kwargs)


def expected_events() -> list[BusEvent]:
    parser = make_parser()
    return [event for line in LINES for event in parser.parse(line).events]


async def test_worker_writes_and_publishes():
    store, publisher = InMemoryStore(TEMPLATE), FakePublisher()
    worker = make_worker(source_of(LINES), store, publisher)
    await worker.run()

    tags = {info.tag for info in await store.list_tags(STACKER)}
    assert "machine_packml_state" in tags
    expected = expected_events()
    assert expected
    assert publisher.events == expected
    assert worker.stats["received"] == 12
    assert worker.stats["parsed_events"] == len(expected)
    assert worker.stats["written"] == len(expected)
    assert worker.stats["write_dropped"] == 0
    assert worker.stats["bus_errors"] == 0
    assert worker.stats["skipped"]["mes_answer"] == 1


async def test_worker_survives_bad_payloads():
    payloads = [b"{", LINES[7], LINES[3], b"", b'{"meta": 1}', LINES[8]]
    store, publisher = InMemoryStore(TEMPLATE), FakePublisher()
    worker = make_worker(source_of(payloads), store, publisher)
    await worker.run()

    assert worker.stats["received"] == 6
    assert worker.stats["skipped"]["not_json"] == 2
    assert worker.stats["skipped"]["mes_answer"] == 1
    assert worker.stats["skipped"]["no_meta"] == 1
    assert worker.stats["parsed_events"] == 2
    assert worker.stats["written"] == 2
    assert len(await store.list_tags(STACKER)) > 0


async def test_worker_retries_then_drops_batch():
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)

    store, publisher = FlakyStore(failures=4), FakePublisher()
    worker = make_worker(source_of(LINES), store, publisher, batch_size=3, sleep=sleep)
    await worker.run()

    total = len(expected_events())
    assert worker.stats["write_dropped"] == 3
    assert worker.stats["written"] == total - 3
    assert sleeps == [0.5, 1, 2]
    assert store.attempts == 4 + (total - 3 + 2) // 3
    assert len(publisher.events) == total


async def test_worker_write_succeeds_on_a_late_retry():
    store, publisher = FlakyStore(failures=3), FakePublisher()
    worker = make_worker(source_of(LINES), store, publisher)
    await worker.run()
    assert worker.stats["write_dropped"] == 0
    assert worker.stats["written"] == len(expected_events())


async def test_bus_failures_are_counted_and_do_not_stop_the_store():
    store, publisher = InMemoryStore(TEMPLATE), FakePublisher()
    publisher.fail_publishes = 2
    worker = make_worker(source_of(LINES), store, publisher, batch_size=1)
    await worker.run()

    total = len(expected_events())
    assert worker.stats["written"] == total
    assert worker.stats["bus_errors"] == 2
    assert publisher.opens == 3
    assert publisher.closes == 3
    assert len(publisher.events) == total - 2


async def test_unexpected_bus_errors_are_logged_and_the_bus_task_survives():
    store, publisher = InMemoryStore(TEMPLATE), FakePublisher()
    publisher.fail_publishes = 2
    publisher.publish_error = RuntimeError("serializer blew up")
    publisher.fail_opens = 1
    publisher.open_error = ValueError("bad bus config")
    worker = make_worker(source_of(LINES), store, publisher, batch_size=1)
    with capture_logs() as logs:
        await worker.run()

    total = len(expected_events())
    assert worker.stats["written"] == total
    assert worker.stats["bus_errors"] == 3
    assert len(publisher.events) == total - 3
    events = [entry["event"] for entry in logs]
    assert "bus_open_failed_unexpected" in events
    assert events.count("bus_publish_failed_unexpected") == 2
    assert "ingest_task_died" not in events


async def test_bus_reopen_is_rate_limited():
    store, publisher = InMemoryStore(TEMPLATE), FakePublisher()
    publisher.fail_opens = 100
    worker = make_worker(source_of(LINES), store, publisher, batch_size=1, bus_reopen_s=3600)
    await worker.run()

    assert publisher.opens == 1
    assert worker.stats["bus_errors"] >= 1
    assert worker.stats["written"] == len(expected_events())


async def test_store_writes_do_not_wait_for_a_stuck_bus():
    store, publisher = InMemoryStore(TEMPLATE), FakePublisher()
    publisher.block = True
    worker = make_worker(source_of(LINES), store, publisher, batch_size=1, drain_timeout_s=0.2)
    await asyncio.wait_for(worker.run(), timeout=5)
    assert worker.stats["written"] == len(expected_events())
    assert publisher.events == []


async def test_idle_buffer_is_flushed_after_flush_s():
    store, publisher = InMemoryStore(TEMPLATE), FakePublisher()
    gate = asyncio.Event()

    async def source():
        yield LINES[3]
        await gate.wait()

    worker = make_worker(source(), store, publisher, flush_s=0.05)
    task = asyncio.create_task(worker.run())
    try:
        for _ in range(100):
            if worker.stats["written"]:
                break
            await asyncio.sleep(0.02)
        assert worker.stats["written"] == 1
    finally:
        gate.set()
        await task


async def test_cancellation_flushes_the_buffer():
    store, publisher = InMemoryStore(TEMPLATE), FakePublisher()
    started = asyncio.Event()

    async def source():
        yield LINES[3]
        started.set()
        await asyncio.Event().wait()

    worker = make_worker(source(), store, publisher, flush_s=3600)
    task = asyncio.create_task(worker.run())
    await started.wait()
    assert worker.stats["written"] == 0
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert worker.stats["written"] == 1
    assert len(await store.list_tags(STACKER)) > 0
    assert len(publisher.events) == 1


async def test_stats_are_logged_periodically():
    store, publisher = InMemoryStore(TEMPLATE), FakePublisher()
    gate = asyncio.Event()

    async def source():
        yield LINES[3]
        await gate.wait()

    worker = make_worker(source(), store, publisher, stats_interval_s=0.05)
    with capture_logs() as logs:
        task = asyncio.create_task(worker.run())
        await asyncio.sleep(0.3)
        gate.set()
        await task
    stats_logs = [entry for entry in logs if entry["event"] == "ingest_stats"]
    assert stats_logs
    assert stats_logs[-1]["log_level"] == "info"
    assert stats_logs[-1]["received"] == 1


class HangingStore(FlakyStore):
    """The first `hangs` writes never answer, like a dead database connection."""

    def __init__(self, hangs: int) -> None:
        super().__init__(failures=0)
        self.hangs = hangs

    async def write(self, events):
        if self.hangs:
            self.hangs -= 1
            self.attempts += 1
            await asyncio.Event().wait()
        await super().write(events)


async def test_a_hung_write_times_out_and_is_retried():
    store, publisher = HangingStore(hangs=2), FakePublisher()
    worker = make_worker(source_of(LINES), store, publisher, write_timeout_s=0.05)
    await asyncio.wait_for(worker.run(), 5)
    assert worker.stats["write_dropped"] == 0
    assert worker.stats["written"] == len(expected_events())


async def test_a_write_that_always_hangs_is_dropped_after_the_retries():
    store, publisher = HangingStore(hangs=100), FakePublisher()
    worker = make_worker(source_of(LINES), store, publisher, write_timeout_s=0.02)
    await asyncio.wait_for(worker.run(), 5)
    assert worker.stats["written"] == 0
    assert worker.stats["write_dropped"] == len(expected_events())
    assert store.attempts == 4  # the first try and three retries, then the batch is dropped


async def test_a_dead_critical_task_stops_the_run_so_docker_restarts_the_container():
    async def endless():
        for payload in LINES:
            yield payload
        await asyncio.Event().wait()

    async def broken_sleep(_seconds: float) -> None:
        raise RuntimeError("sleep blew up")

    store, publisher = FlakyStore(failures=100), FakePublisher()
    worker = make_worker(endless(), store, publisher, sleep=broken_sleep)
    with capture_logs() as logs, pytest.raises(IngestTaskDied):
        await asyncio.wait_for(worker.run(), 5)
    died = [entry for entry in logs if entry["event"] == "ingest_task_died"]
    assert [entry["task"] for entry in died] == ["ingest-writer"]
    assert any(entry["event"] == "ingest_stopped" for entry in logs)


async def test_a_clean_end_of_the_source_is_not_a_failure():
    store, publisher = InMemoryStore(TEMPLATE), FakePublisher()
    worker = make_worker(source_of(LINES), store, publisher)
    await worker.run()

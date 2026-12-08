import asyncio
from collections.abc import AsyncIterable, Mapping
from pathlib import Path
from typing import Any, Protocol

import structlog

from rca.connectors.maa import MaaParser, ParseResult
from rca.connectors.mqtt import MqttSource
from rca.core.db import create_engine
from rca.core.models import BusEvent
from rca.core.settings import Settings
from rca.core.template import Scope, load_template
from rca.ingest.bus import BusPublisher
from rca.ingest.store import TimeSeriesStore
from rca.ingest.timescale import TimescaleStore
from rca.workers.runtime import (
    BUS_REOPEN_S,
    BusSink,
    PublisherFactory,
    Sleep,
    Supervisor,
    log_stats_every,
    run_main,
    run_until_signalled,
    write_with_retry,
)

MAX_QUEUED_BATCHES = 1000
STATS_INTERVAL_S = 60.0
DRAIN_TIMEOUT_S = 10.0
WRITE_TIMEOUT_S = 10.0

log = structlog.get_logger()
_END = object()


class IngestTaskDied(RuntimeError):
    """A critical ingest task stopped with an error; the process exits so Docker restarts it."""


class Parser(Protocol):
    """Turns one item of the source stream into bus events, counting what it skips."""

    @property
    def stats(self) -> Mapping[str, int]: ...

    def parse(self, item: Any) -> ParseResult: ...


class IngestWorker:
    def __init__(
        self,
        source: AsyncIterable[Any],
        parser: Parser,
        store: TimeSeriesStore,
        publisher_factory: PublisherFactory,
        *,
        batch_size: int = 500,
        flush_s: float = 1.0,
        sleep: Sleep = asyncio.sleep,
        bus_reopen_s: float = BUS_REOPEN_S,
        stats_interval_s: float = STATS_INTERVAL_S,
        drain_timeout_s: float = DRAIN_TIMEOUT_S,
        write_timeout_s: float = WRITE_TIMEOUT_S,
    ) -> None:
        self._source = source
        self._parser = parser
        self._store = store
        self._batch_size = batch_size
        self._flush_s = flush_s
        self._sleep = sleep
        self._stats_interval_s = stats_interval_s
        self._drain_timeout_s = drain_timeout_s
        self._write_timeout_s = write_timeout_s
        self._supervisor = Supervisor("ingest", IngestTaskDied)
        self._sink = BusSink(publisher_factory, reopen_s=bus_reopen_s)
        self._buffer: list[BusEvent] = []
        self._buffer_since = 0.0
        self._buffer_started = asyncio.Event()
        self._write_queue: asyncio.Queue[Any] = asyncio.Queue()
        self._bus_queue: asyncio.Queue[Any] = asyncio.Queue()
        self._received = 0
        self._parsed_events = 0
        self._written = 0
        self._write_dropped = 0
        self._queue_errors = 0

    @property
    def stats(self) -> dict[str, Any]:
        return {
            "received": self._received,
            "parsed_events": self._parsed_events,
            "skipped": dict(self._parser.stats),
            "written": self._written,
            "write_dropped": self._write_dropped,
            "bus_errors": self._queue_errors + self._sink.errors,
        }

    async def run(self) -> None:
        """A dead writer or bus task would leave the worker reading messages that are never
        stored, so the supervisor stops the run and the process exits; Docker restarts it."""
        async with self._supervisor:
            tasks = [
                self._supervisor.spawn(self._write_loop(), "ingest-writer"),
                self._supervisor.spawn(self._bus_loop(), "ingest-bus"),
            ]
            helpers = [
                asyncio.create_task(self._flush_timer()),
                asyncio.create_task(
                    log_stats_every(self._stats_interval_s, "ingest_stats", lambda: self.stats)
                ),
            ]
            try:
                async for item in self._source:
                    self._handle(item)
            finally:
                self._supervisor.draining = True
                for helper in helpers:
                    helper.cancel()
                self._flush()
                self._write_queue.put_nowait(_END)
                self._bus_queue.put_nowait(_END)
                _, pending = await asyncio.wait(tasks, timeout=self._drain_timeout_s)
                for task in pending:
                    task.cancel()
                await asyncio.gather(*tasks, *helpers, return_exceptions=True)
                log.info("ingest_stopped", **self.stats)

    def _handle(self, item: Any) -> None:
        self._received += 1
        events = self._parser.parse(item).events
        if not events:
            return
        self._parsed_events += len(events)
        if not self._buffer:
            self._buffer_since = asyncio.get_running_loop().time()
            self._buffer_started.set()
        self._buffer.extend(events)
        if len(self._buffer) >= self._batch_size:
            self._flush()

    def _flush(self) -> None:
        batch, self._buffer = self._buffer, []
        self._buffer_started.clear()
        if not batch:
            return
        if self._write_queue.qsize() >= MAX_QUEUED_BATCHES:
            self._write_dropped += len(batch)
            log.error("write_queue_full", dropped=len(batch))
        else:
            self._write_queue.put_nowait(batch)
        if self._bus_queue.qsize() >= MAX_QUEUED_BATCHES:
            self._queue_errors += 1
        else:
            self._bus_queue.put_nowait(batch)

    async def _flush_timer(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            await self._buffer_started.wait()
            delay = self._buffer_since + self._flush_s - loop.time()
            if delay > 0:
                await asyncio.sleep(delay)
            if self._buffer and loop.time() >= self._buffer_since + self._flush_s:
                self._flush()

    async def _write_loop(self) -> None:
        while (batch := await self._write_queue.get()) is not _END:
            written = await write_with_retry(
                lambda batch=batch: self._store.write(batch),
                sleep=self._sleep,
                timeout_s=self._write_timeout_s,
                events=len(batch),
            )
            if written:
                self._written += len(batch)
            else:
                self._write_dropped += len(batch)

    async def _bus_loop(self) -> None:
        try:
            while (batch := await self._bus_queue.get()) is not _END:
                await self._sink.send(batch)
        finally:
            await self._sink.close()


def _build_parser(settings: Settings, template) -> MaaParser:
    return MaaParser(
        template,
        overview_scope=Scope.parse(settings.TWIN_OVERVIEW_SCOPE),
        rca_scope=Scope.parse(settings.TWIN_RCA_SCOPE),
        source="replay" if settings.TWIN_SOURCE_MODE == "replay" else "mqtt",
    )


async def _run(settings: Settings) -> None:
    template = load_template(Path(settings.TEMPLATE_PATH))
    BusPublisher(settings)  # fail fast on a bus that points at the plant broker
    engine = create_engine(settings.RCA_DATABASE_URL)
    worker = IngestWorker(
        MqttSource(settings).messages(),
        _build_parser(settings, template),
        TimescaleStore(engine, template),
        lambda: BusPublisher(settings),
    )
    log.info(
        "ingest_started",
        mode=settings.TWIN_SOURCE_MODE,
        host=settings.MQTT_HOST,
        topics=settings.mqtt_topics,
    )
    try:
        await run_until_signalled(worker.run())
    finally:
        await engine.dispose()


def main() -> None:
    run_main(_run)


if __name__ == "__main__":
    main()

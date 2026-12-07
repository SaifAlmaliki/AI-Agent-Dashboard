import asyncio
import signal
import sys
import warnings
from collections.abc import AsyncIterable, Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any, Protocol

import aiomqtt
import structlog

from rca.connectors.maa import MaaParser, ParseResult
from rca.connectors.mqtt import MqttSource
from rca.core.db import create_engine
from rca.core.logging import configure_logging
from rca.core.models import BusEvent
from rca.core.settings import Settings, get_settings
from rca.core.template import Scope, load_template
from rca.ingest.bus import BusPublisher
from rca.ingest.store import TimeSeriesStore
from rca.ingest.timescale import TimescaleStore

WRITE_RETRY_DELAYS_S = (0.5, 1.0, 2.0)
MAX_QUEUED_BATCHES = 1000
STATS_INTERVAL_S = 60.0
BUS_REOPEN_S = 5.0
DRAIN_TIMEOUT_S = 10.0
WRITE_TIMEOUT_S = 10.0

log = structlog.get_logger()
_END = object()


class Publisher(Protocol):
    def send(self, events: Sequence[BusEvent]) -> Awaitable[None]: ...


PublisherFactory = Callable[[], AbstractAsyncContextManager[Publisher]]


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
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        bus_reopen_s: float = BUS_REOPEN_S,
        stats_interval_s: float = STATS_INTERVAL_S,
        drain_timeout_s: float = DRAIN_TIMEOUT_S,
        write_timeout_s: float = WRITE_TIMEOUT_S,
    ) -> None:
        self._source = source
        self._parser = parser
        self._store = store
        self._publisher_factory = publisher_factory
        self._batch_size = batch_size
        self._flush_s = flush_s
        self._sleep = sleep
        self._bus_reopen_s = bus_reopen_s
        self._stats_interval_s = stats_interval_s
        self._drain_timeout_s = drain_timeout_s
        self._write_timeout_s = write_timeout_s
        self._main: asyncio.Task[Any] | None = None
        self._draining = False
        self._fatal: BaseException | None = None
        self._buffer: list[BusEvent] = []
        self._buffer_since = 0.0
        self._buffer_started = asyncio.Event()
        self._write_queue: asyncio.Queue[Any] = asyncio.Queue()
        self._bus_queue: asyncio.Queue[Any] = asyncio.Queue()
        self._received = 0
        self._parsed_events = 0
        self._written = 0
        self._write_dropped = 0
        self._bus_errors = 0

    @property
    def stats(self) -> dict[str, Any]:
        return {
            "received": self._received,
            "parsed_events": self._parsed_events,
            "skipped": dict(self._parser.stats),
            "written": self._written,
            "write_dropped": self._write_dropped,
            "bus_errors": self._bus_errors,
        }

    async def run(self) -> None:
        self._main = asyncio.current_task()
        tasks = [
            asyncio.create_task(self._write_loop(), name="ingest-writer"),
            asyncio.create_task(self._bus_loop(), name="ingest-bus"),
        ]
        for task in tasks:
            task.add_done_callback(self._task_done)
        helpers = [
            asyncio.create_task(self._flush_timer()),
            asyncio.create_task(self._log_stats()),
        ]
        try:
            async for item in self._source:
                self._handle(item)
        except asyncio.CancelledError:
            if self._fatal is None:
                raise
            self._main.uncancel()
        finally:
            self._draining = True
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
        if self._fatal is not None:
            raise IngestTaskDied(repr(self._fatal)) from self._fatal

    def _task_done(self, task: asyncio.Task) -> None:
        """Log first, then stop the main loop: a dead writer or bus task would otherwise leave the
        worker reading messages that are never stored. The process exits and Docker restarts it."""
        if task.cancelled():
            return
        exc = task.exception()
        if exc is None:
            return
        log.error("ingest_task_died", task=task.get_name(), error=repr(exc), exc_info=exc)
        if self._draining or self._fatal is not None:
            return
        self._fatal = exc
        if self._main is not None:
            self._main.cancel()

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
            self._bus_errors += 1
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
            await self._write(batch)

    async def _write(self, batch: list[BusEvent]) -> None:
        delays = iter(WRITE_RETRY_DELAYS_S)
        while True:
            try:
                async with asyncio.timeout(self._write_timeout_s):
                    await self._store.write(batch)
            except Exception as exc:
                delay = next(delays, None)
                if delay is None:
                    self._write_dropped += len(batch)
                    log.error("write_dropped", events=len(batch), error=repr(exc))
                    return
                log.warning("write_retry", error=repr(exc), retry_in_s=delay)
                await self._sleep(delay)
            else:
                self._written += len(batch)
                return

    async def _bus_loop(self) -> None:
        loop = asyncio.get_running_loop()
        opened: AbstractAsyncContextManager[Publisher] | None = None
        publisher: Publisher | None = None
        last_attempt: float | None = None
        try:
            while (batch := await self._bus_queue.get()) is not _END:
                if publisher is None:
                    now = loop.time()
                    if last_attempt is not None and now - last_attempt < self._bus_reopen_s:
                        self._bus_errors += 1
                        continue
                    last_attempt = now
                    try:
                        opened = self._publisher_factory()
                        publisher = await opened.__aenter__()
                    except (aiomqtt.MqttError, OSError) as exc:
                        opened = None
                        self._bus_errors += 1
                        log.warning("bus_open_failed", error=str(exc))
                        continue
                    except Exception:
                        opened = None
                        self._bus_errors += 1
                        log.exception("bus_open_failed_unexpected")
                        continue
                try:
                    await publisher.send(batch)
                except (aiomqtt.MqttError, OSError) as exc:
                    self._bus_errors += 1
                    log.warning("bus_publish_failed", error=str(exc), events=len(batch))
                    await self._close(opened)
                    opened = publisher = None
                except Exception:
                    self._bus_errors += 1
                    log.exception("bus_publish_failed_unexpected", events=len(batch))
                    await self._close(opened)
                    opened = publisher = None
        finally:
            await self._close(opened)

    @staticmethod
    async def _close(opened: AbstractAsyncContextManager[Publisher] | None) -> None:
        if opened is None:
            return
        try:
            await opened.__aexit__(None, None, None)
        except Exception as exc:
            log.warning("bus_close_failed", error=str(exc))

    async def _log_stats(self) -> None:
        while True:
            await asyncio.sleep(self._stats_interval_s)
            log.info("ingest_stats", **self.stats)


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
    task = asyncio.create_task(worker.run())
    if sys.platform != "win32":
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, task.cancel)
    log.info(
        "ingest_started",
        mode=settings.TWIN_SOURCE_MODE,
        host=settings.MQTT_HOST,
        topics=settings.mqtt_topics,
    )
    try:
        await task
    except asyncio.CancelledError:
        pass
    finally:
        await engine.dispose()


def main() -> None:
    if sys.platform == "win32":
        # aiomqtt needs add_reader/add_writer, which the Windows proactor loop lacks
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    try:
        asyncio.run(_run(settings))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

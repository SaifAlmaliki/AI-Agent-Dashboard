"""What the long-running workers (ingest, collector, detect) have in common: write retries, fatal
task supervision, a lazily opened bus publisher, the periodic stats log and the entrypoint."""

import asyncio
import signal
import sys
import warnings
from collections.abc import Awaitable, Callable, Coroutine, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any, NoReturn, Protocol

import aiomqtt
import structlog

from rca.core.logging import configure_logging
from rca.core.models import BusMessage
from rca.core.settings import Settings, get_settings

WRITE_RETRY_DELAYS_S = (0.5, 1.0, 2.0)
BUS_REOPEN_S = 5.0
MAX_QUEUED_BATCHES = 1000
DRAIN_TIMEOUT_S = 10.0
WRITE_TIMEOUT_S = 10.0
QUEUE_END = object()  # put on a work queue to tell its consumer to finish

log = structlog.get_logger()
Sleep = Callable[[float], Awaitable[None]]


async def write_with_retry(
    write: Callable[[], Awaitable[Any]],
    *,
    sleep: Sleep = asyncio.sleep,
    timeout_s: float | None = None,
    **context: Any,
) -> bool:
    """Runs `write`, retrying after 0.5, 1 and 2 s. True when it went through; False once the
    retries are used up (logged as `write_dropped` with `context`), so the caller can count it."""
    delays = iter(WRITE_RETRY_DELAYS_S)
    while True:
        try:
            async with asyncio.timeout(timeout_s):
                await write()
        except Exception as exc:
            delay = next(delays, None)
            if delay is None:
                log.error("write_dropped", error=repr(exc), **context)
                return False
            log.warning("write_retry", error=repr(exc), retry_in_s=delay, **context)
            await sleep(delay)
        else:
            return True


class Supervisor:
    """Turns the death of any watched task into the death of the worker.

    A worker's run loop is `async with supervisor:`; tasks started with `spawn` are watched. When
    one dies with an error it is logged as `<prefix>_task_died` and the run loop is cancelled, then
    leaving the `async with` raises `error`, so the process exits and Docker restarts it. Set
    `draining` first when the loop is shutting its tasks down on purpose.
    """

    def __init__(self, prefix: str, error: type[RuntimeError]) -> None:
        self._prefix = prefix
        self._error = error
        self._main: asyncio.Task[Any] | None = None
        self._fatal: BaseException | None = None
        self.draining = False

    async def __aenter__(self) -> "Supervisor":
        self._main = asyncio.current_task()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        if self._fatal is None or (exc is not None and exc_type is not asyncio.CancelledError):
            return False
        if exc_type is asyncio.CancelledError and self._main is not None:
            self._main.uncancel()
        raise self._error(repr(self._fatal)) from self._fatal

    def spawn(self, coro: Coroutine[Any, Any, Any], name: str) -> asyncio.Task[Any]:
        task = asyncio.create_task(coro, name=name)
        task.add_done_callback(self._task_done)
        return task

    def _task_done(self, task: asyncio.Task[Any]) -> None:
        if task.cancelled():
            return
        exc = task.exception()
        if exc is None:
            return
        log.error(f"{self._prefix}_task_died", task=task.get_name(), error=repr(exc), exc_info=exc)
        if self.draining or self._fatal is not None:
            return
        self._fatal = exc
        if self._main is not None:
            self._main.cancel()


async def shut_down(
    supervisor: Supervisor,
    *,
    helpers: Sequence[asyncio.Task[Any]],
    drain: Sequence[asyncio.Task[Any]],
    finish: Callable[[], None],
    drain_timeout_s: float = DRAIN_TIMEOUT_S,
) -> None:
    """The orderly end of a worker's run loop: tasks that die from now on are not fatal, `helpers`
    are cancelled, `finish` hands what is buffered to the queues (ending them with `QUEUE_END`),
    and the `drain` tasks get `drain_timeout_s` to work the queues off before they are cancelled
    too. Returns when every task is done."""
    supervisor.draining = True
    for task in helpers:
        task.cancel()
    finish()
    _, pending = await asyncio.wait(drain, timeout=drain_timeout_s)
    for task in pending:
        task.cancel()
    await asyncio.gather(*drain, *helpers, return_exceptions=True)


class Publisher(Protocol):
    def send(self, events: Sequence[BusMessage]) -> Awaitable[None]: ...


PublisherFactory = Callable[[], AbstractAsyncContextManager[Publisher]]


class BusSink:
    """Publishes to the bus without ever failing the caller; tasks may share one sink. The
    connection is opened on first use and reopened (at most every `reopen_s`) after an error;
    each failed open or send is counted in `errors`, never retried."""

    def __init__(self, factory: PublisherFactory, *, reopen_s: float = BUS_REOPEN_S) -> None:
        self._factory = factory
        self._reopen_s = reopen_s
        self._opened: AbstractAsyncContextManager[Publisher] | None = None
        self._publisher: Publisher | None = None
        self._last_attempt: float | None = None
        self._busy = asyncio.Lock()
        self.errors = 0

    async def send(self, batch: Sequence[BusMessage]) -> None:
        async with self._busy:
            if self._publisher is None and not await self._open():
                return
            assert self._publisher is not None
            try:
                await self._publisher.send(batch)
            except (aiomqtt.MqttError, OSError) as exc:
                self.errors += 1
                log.warning("bus_publish_failed", error=str(exc), events=len(batch))
                await self._close()
            except Exception:
                self.errors += 1
                log.exception("bus_publish_failed_unexpected", events=len(batch))
                await self._close()

    async def close(self) -> None:
        async with self._busy:
            await self._close()

    async def _close(self) -> None:
        opened, self._opened, self._publisher = self._opened, None, None
        if opened is None:
            return
        try:
            await opened.__aexit__(None, None, None)
        except Exception as exc:
            log.warning("bus_close_failed", error=str(exc))

    async def _open(self) -> bool:
        now = asyncio.get_running_loop().time()
        if self._last_attempt is not None and now - self._last_attempt < self._reopen_s:
            self.errors += 1
            return False
        self._last_attempt = now
        try:
            opened = self._factory()
            self._publisher = await opened.__aenter__()
        except (aiomqtt.MqttError, OSError) as exc:
            self.errors += 1
            log.warning("bus_open_failed", error=str(exc))
            return False
        except Exception:
            self.errors += 1
            log.exception("bus_open_failed_unexpected")
            return False
        self._opened = opened
        return True


async def log_stats_every(
    interval_s: float, event: str, stats: Callable[[], Mapping[str, Any]]
) -> None:
    while True:
        await asyncio.sleep(interval_s)
        log.info(event, **stats())


async def run_until_signalled(coro: Coroutine[Any, Any, Any]) -> None:
    """Runs `coro` as a task that SIGTERM/SIGINT cancel (POSIX; on Windows Ctrl+C raises
    KeyboardInterrupt out of `asyncio.run`). A cancelled run ends quietly."""
    task = asyncio.create_task(coro)
    if sys.platform != "win32":
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, task.cancel)
    try:
        await task
    except asyncio.CancelledError:
        pass


def run_main(run: Callable[[Settings], Coroutine[Any, Any, int | None]]) -> NoReturn:
    """Entrypoint: selector loop on Windows (aiomqtt needs add_reader/add_writer, which the
    proactor loop lacks), settings, logging, then `run(settings)`; its result is the exit code."""
    if sys.platform == "win32":
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    try:
        code = asyncio.run(run(settings)) or 0
    except KeyboardInterrupt:
        code = 0
    sys.exit(code)

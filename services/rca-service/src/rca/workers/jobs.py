"""rca-jobs: the worker behind background tasks. One instance at a time (an advisory lock); every
`JOBS_POLL_SECONDS` it ends dead runs, queues due work and dispatches queued tasks."""

import asyncio
from typing import Protocol

import structlog

from rca.core.db import create_engine
from rca.core.lock import JOBS_LOCK_KEY, Lock, WriterLock
from rca.core.settings import Settings
from rca.domains.jobs.dispatcher import dispatcher_for
from rca.domains.jobs.service import JobsService
from rca.workers.runtime import Sleep, run_main, run_until_signalled

# A tick may take this many poll intervals; one that hangs (a database that stopped answering) is
# cut off, logged, and the next interval tries again
TICK_TIMEOUT_POLLS = 4

log = structlog.get_logger()


class Ticking(Protocol):
    async def tick(self) -> None: ...


class JobsWorker:
    def __init__(
        self, jobs: Ticking, lock: Lock, poll_s: float, *, sleep: Sleep = asyncio.sleep
    ) -> None:
        self._jobs = jobs
        self._lock = lock
        self._poll_s = poll_s
        self._sleep = sleep
        self.tick_timeout_s = poll_s * TICK_TIMEOUT_POLLS

    async def run(self) -> None:
        """Waits for the lock (another rca-jobs holds it, or the database does not answer yet),
        then ticks until cancelled. A tick that fails or hangs is logged and tried again at the
        next interval; a lost lock ends the worker, so the container restarts and waits again."""
        await self._wait_for_lock()
        log.info("jobs_started", poll_s=self._poll_s)
        try:
            while True:
                await self._lock.check()
                try:
                    async with asyncio.timeout(self.tick_timeout_s):
                        await self._jobs.tick()
                except Exception as exc:
                    log.error("jobs_tick_failed", error=repr(exc))
                await self._sleep(self._poll_s)
        finally:
            await self._lock.release()

    async def _wait_for_lock(self) -> None:
        busy_said = False
        while True:
            try:
                if await self._lock.acquire():
                    return
            except Exception as exc:
                log.error("jobs_lock_failed", error=repr(exc))
            else:
                if not busy_said:
                    busy_said = True
                    log.info("jobs_lock_busy", message="another rca-jobs holds the lock; waiting")
            await self._sleep(self._poll_s)


async def _run(settings: Settings) -> int:
    engine = create_engine(settings.RCA_DATABASE_URL)
    worker = JobsWorker(
        JobsService(engine, dispatcher_for(settings), settings),
        WriterLock(engine, JOBS_LOCK_KEY),
        settings.JOBS_POLL_SECONDS,
    )
    try:
        await run_until_signalled(worker.run())
    finally:
        await engine.dispose()
    return 0


def main() -> None:
    run_main(_run)


if __name__ == "__main__":
    main()

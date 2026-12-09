"""The single-writer lock: only one process at a time may derive and write stops, incidents and
anomalies (rca-detect, or a `recompute` run while rca-detect is stopped)."""

from typing import Protocol

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

DETECT_LOCK_KEY = 0x52434144
JOBS_LOCK_KEY = 0x4A4F4253
# Held per transaction while rca-jobs / rca-api pick and mark queued tasks
JOBS_DISPATCH_KEY = 0x4A4F4244
LOCK_BUSY_MESSAGE = "stop rca-detect first (docker compose stop rca-detect)"

log = structlog.get_logger()


class LockLost(RuntimeError):
    """The connection that held the advisory lock is gone, so another writer may have taken over."""


class WriterLockBusy(RuntimeError):
    """Another process holds the writer lock."""


class Lock(Protocol):
    async def acquire(self) -> bool: ...

    async def check(self) -> None: ...

    async def release(self) -> None: ...


class WriterLock:
    """A session-level Postgres advisory lock on a dedicated connection. The server drops the lock
    when that connection ends, so `check()` failing means the lock is gone."""

    def __init__(self, engine: AsyncEngine, key: int = DETECT_LOCK_KEY) -> None:
        self._engine = engine
        self._key = key
        self._conn: AsyncConnection | None = None

    async def acquire(self) -> bool:
        conn = await self._engine.connect()
        try:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            held = (
                await conn.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": self._key})
            ).scalar()
        except BaseException:
            await conn.close()
            raise
        if not held:
            await conn.close()
            return False
        self._conn = conn
        return True

    async def check(self) -> None:
        if self._conn is None:
            raise LockLost("the writer lock is not held")
        try:
            await self._conn.execute(text("SELECT 1"))
        except Exception as exc:
            raise LockLost(f"the writer lock connection failed: {exc!r}") from exc

    async def release(self) -> None:
        conn, self._conn = self._conn, None
        if conn is None:
            return
        try:
            await conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": self._key})
        except Exception as exc:
            log.warning("lock_release_failed", error=repr(exc))  # a dead connection has lost it
        finally:
            await conn.close()


class InMemoryWriterLock:
    """For tests: `held_elsewhere` makes `acquire()` fail; `lose()` makes `check()` raise."""

    def __init__(self, held_elsewhere: bool = False) -> None:
        self._held_elsewhere = held_elsewhere
        self.held = False
        self._lost = False

    async def acquire(self) -> bool:
        self.held = not self._held_elsewhere
        return self.held

    async def check(self) -> None:
        if not self.held or self._lost:
            raise LockLost("the writer lock is not held")

    async def release(self) -> None:
        self.held = False

    def lose(self) -> None:
        self._lost = True

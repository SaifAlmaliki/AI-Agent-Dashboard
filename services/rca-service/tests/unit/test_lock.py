import pytest

from rca.core.lock import (
    DETECT_LOCK_KEY,
    JOBS_DISPATCH_KEY,
    JOBS_LOCK_KEY,
    InMemoryWriterLock,
    LockLost,
    WriterLock,
)


def test_every_advisory_lock_key_is_distinct():
    keys = [DETECT_LOCK_KEY, JOBS_LOCK_KEY, JOBS_DISPATCH_KEY]
    assert len(set(keys)) == len(keys)


class FakeResult:
    def __init__(self, value) -> None:
        self._value = value

    def scalar(self):
        return self._value


class FakeConnection:
    def __init__(self, free: bool = True) -> None:
        self.free = free
        self.statements: list[tuple[str, dict | None]] = []
        self.options: dict = {}
        self.closed = False
        self.broken: Exception | None = None

    async def execution_options(self, **options):
        self.options.update(options)
        return self

    async def execute(self, statement, params=None):
        if self.broken is not None:
            raise self.broken
        self.statements.append((str(statement), params))
        return FakeResult(self.free)

    async def close(self) -> None:
        self.closed = True


class FakeEngine:
    def __init__(self, conn: FakeConnection) -> None:
        self.conn = conn

    async def connect(self) -> FakeConnection:
        return self.conn


def test_the_lock_key_is_fixed():
    assert DETECT_LOCK_KEY == 0x52434144


async def test_acquire_takes_the_advisory_lock_on_a_dedicated_autocommit_connection():
    conn = FakeConnection()
    lock = WriterLock(FakeEngine(conn))

    assert await lock.acquire() is True

    assert conn.options == {"isolation_level": "AUTOCOMMIT"}
    assert conn.statements == [("SELECT pg_try_advisory_lock(:key)", {"key": DETECT_LOCK_KEY})]
    assert not conn.closed


async def test_a_given_key_is_locked_and_released_instead_of_the_detect_key():
    conn = FakeConnection()
    lock = WriterLock(FakeEngine(conn), key=42)

    await lock.acquire()
    await lock.release()

    assert [params for _, params in conn.statements] == [{"key": 42}, {"key": 42}]


async def test_acquire_gives_the_connection_back_when_the_lock_is_taken():
    conn = FakeConnection(free=False)
    lock = WriterLock(FakeEngine(conn))

    assert await lock.acquire() is False

    assert conn.closed
    with pytest.raises(LockLost):
        await lock.check()


async def test_check_runs_on_the_lock_connection_and_reports_its_loss():
    conn = FakeConnection()
    lock = WriterLock(FakeEngine(conn))
    await lock.acquire()

    await lock.check()
    assert conn.statements[-1][0] == "SELECT 1"

    conn.broken = ConnectionError("terminated")
    with pytest.raises(LockLost, match="terminated"):
        await lock.check()


async def test_check_before_acquire_is_a_loss():
    with pytest.raises(LockLost):
        await WriterLock(FakeEngine(FakeConnection())).check()


async def test_release_unlocks_and_closes_even_when_the_connection_is_dead():
    conn = FakeConnection()
    lock = WriterLock(FakeEngine(conn))
    await lock.acquire()

    await lock.release()
    assert conn.statements[-1] == (
        "SELECT pg_advisory_unlock(:key)",
        {"key": DETECT_LOCK_KEY},
    )
    assert conn.closed
    await lock.release()  # a second release is a no-op

    dead = FakeConnection()
    again = WriterLock(FakeEngine(dead))
    await again.acquire()
    dead.broken = ConnectionError("gone")
    await again.release()
    assert dead.closed


async def test_in_memory_lock():
    lock = InMemoryWriterLock()
    assert await lock.acquire() is True
    await lock.check()
    lock.lose()
    with pytest.raises(LockLost):
        await lock.check()
    await lock.release()
    assert lock.held is False


async def test_in_memory_lock_held_elsewhere():
    lock = InMemoryWriterLock(held_elsewhere=True)
    assert await lock.acquire() is False
    with pytest.raises(LockLost):
        await lock.check()

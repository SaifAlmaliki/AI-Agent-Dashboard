import asyncio

from rca.core import db
from rca.ingest import derived_timescale, timescale
from rca.ingest.timescale import TimescaleStore


class _Conn:
    def __init__(self, behaviour):
        self._behaviour = behaviour
        self.statements: list[str] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return None

    async def execute(self, statement):
        self.statements.append(str(statement))
        await self._behaviour()


class _Engine:
    def __init__(self, behaviour):
        self.conn = _Conn(behaviour)

    def connect(self):
        return self.conn


async def ok():
    return None


async def refuse():
    raise ConnectionRefusedError("db down")


async def hang():
    await asyncio.sleep(60)


async def test_ping_runs_select_1():
    engine = _Engine(ok)
    assert await TimescaleStore(engine).ping() is True
    assert engine.conn.statements == ["SELECT 1"]


async def test_ping_is_false_on_error():
    assert await TimescaleStore(_Engine(refuse)).ping() is False


async def test_ping_is_false_after_the_timeout(monkeypatch):
    monkeypatch.setattr(db, "PING_TIMEOUT_S", 0.05)
    assert await TimescaleStore(_Engine(hang)).ping() is False


def test_the_stores_share_the_one_ping():
    assert timescale.ping_engine is db.ping_engine
    assert derived_timescale.ping_engine is db.ping_engine

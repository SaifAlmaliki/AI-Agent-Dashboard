from tests.conftest import FakeEngine


async def test_health(client):
    r = await client.get("/v1/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


async def test_ready_uses_the_store_ping_when_stores_are_injected(running_client, store):
    async def down() -> bool:
        return False

    store.ping = down
    async with running_client() as (c, app):
        assert app.state.runtime.engine is None
        r = await c.get("/v1/ready")
    assert r.status_code == 503 and r.json()["db"] is False


async def test_ready_checks_the_engine_when_one_is_given(running_client):
    engine = FakeEngine()
    async with running_client(engine=engine) as (c, app):
        ok = await c.get("/v1/ready")
        engine.error = ConnectionRefusedError("db down")
        down = await c.get("/v1/ready")
    assert engine.statements == ["SELECT 1"]
    assert ok.json()["db"] is True
    assert down.status_code == 503 and down.json()["db"] is False

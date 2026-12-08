import httpx
from tests.conftest import FakeEngine

from rca.api.app import create_app
from rca.core.settings import Settings


async def test_twin_disabled_skips_plant_routes_and_bus(test_settings: Settings):
    settings = test_settings.model_copy(update={"TWIN_ENABLED": False})
    engine = FakeEngine()
    app = create_app(settings, engine=engine)
    assert set(app.openapi()["paths"]) == {"/v1/health", "/v1/ready"}

    async with app.router.lifespan_context(app):
        runtime = app.state.runtime
        assert runtime.store is None and runtime.derived is None
        assert runtime.tracker is None and runtime.consumer is None
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.get("/v1/health")).status_code == 200
            ready = await client.get("/v1/ready")
            assert (await client.get("/v1/assets")).status_code == 404
    assert ready.status_code == 200 and ready.json() == {"db": True, "bus": True}


async def test_twin_disabled_still_owns_an_engine_it_creates(test_settings: Settings):
    settings = test_settings.model_copy(update={"TWIN_ENABLED": False})
    app = create_app(settings)
    assert app.state.runtime.engine is not None
    async with app.router.lifespan_context(app):
        pass

import httpx
import pytest
from tests.conftest import FakeEngine

from rca.api.app import create_app
from rca.core.settings import Settings


@pytest.fixture
def disabled(test_settings: Settings) -> Settings:
    return test_settings.model_copy(update={"TWIN_ENABLED": False})


async def test_twin_disabled_skips_plant_routes_and_bus(disabled: Settings):
    app = create_app(disabled, engine=FakeEngine())
    assert set(app.openapi()["paths"]) == {
        "/v1/health",
        "/v1/ready",
        "/v1/auth/sign-in",
        "/v1/auth/sign-out",
        "/v1/auth/session",
        "/v1/auth/stream-token",
        "/v1/auth/change-password",
        "/v1/auth/setup-status",
        "/v1/users",
        "/v1/users/generated-password",
        "/v1/users/{id}",
        "/v1/users/{id}/reset-password",
        "/v1/users/{id}/disable",
        "/v1/users/{id}/enable",
        "/v1/dashboards",
        "/v1/dashboards/{id}/appearance",
        "/v1/agents",
        "/v1/agents/{id}",
        "/v1/agents/{id}/browser",
        "/v1/agents/{id}/browser/lease",
        "/v1/agents/{id}/browser/lease/abort",
        "/v1/agents/{id}/browser/lease/release",
        "/v1/agents/{id}/browser/current-url",
        "/v1/agents/{id}/browser/hosts",
        "/v1/agents/{id}/messages",
        "/v1/agents/{id}/model-context",
        "/v1/agents/{id}/approvals/{cardId}/claim",
        "/v1/agents/{id}/approvals/{cardId}/result",
        "/v1/usage",
        "/v1/usage/report",
        "/v1/agents/{id}/tasks",
        "/v1/tasks/{id}/claim",
        "/v1/tasks/{id}/finish",
        "/v1/widgets",
        "/v1/widgets/{id}",
        "/v1/widgets/{id}/duplicate",
        "/v1/agents/{id}/widget-proposals",
        "/v1/widgets/{id}/select",
        "/v1/widgets/{id}/data",
        "/v1/widgets/{id}/schedule",
        "/v1/widgets/{id}/refresh",
        "/v1/dashboards/{id}/layout",
        "/v1/agents/{id}/schedule-proposals",
        "/v1/agents/{id}/schedules",
        "/v1/agents/{id}/scheduling",
        "/v1/schedules/{id}",
        "/v1/schedules/{id}/confirm",
        "/v1/schedules/{id}/run",
    }

    async with app.router.lifespan_context(app):
        runtime = app.state.runtime
        assert runtime.store is None and runtime.derived is None
        assert runtime.tracker is None and runtime.consumer is None
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.get("/v1/health")).status_code == 200
            ready = await client.get("/v1/ready")
            assert (await client.get("/v1/assets")).status_code == 404
    assert ready.status_code == 200 and ready.json() == {"db": True, "bus": None}


async def test_twin_disabled_ready_is_503_only_when_the_database_is_down(disabled: Settings):
    engine = FakeEngine(ConnectionRefusedError("db down"))
    app = create_app(disabled, engine=engine)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        down = await client.get("/v1/ready")
    assert down.status_code == 503 and down.json() == {"db": False, "bus": None}


async def test_twin_disabled_disposes_the_engine_it_created(disabled: Settings, monkeypatch):
    app = create_app(disabled)
    engine = app.state.runtime.engine
    disposed = []

    async def dispose(*_args, **_kwargs):
        disposed.append(True)

    monkeypatch.setattr(type(engine), "dispose", dispose)
    async with app.router.lifespan_context(app):
        assert disposed == []
    assert disposed == [True]


async def test_an_injected_engine_is_left_to_its_owner(disabled: Settings):
    engine = FakeEngine()
    engine.dispose = pytest.fail  # the app must not call it
    app = create_app(disabled, engine=engine)
    async with app.router.lifespan_context(app):
        pass


def test_plant_objects_are_refused_when_the_twin_is_disabled(disabled: Settings):
    app = create_app(disabled, engine=FakeEngine())
    with pytest.raises(RuntimeError, match="TWIN_ENABLED"):
        _ = app.state.runtime.plant


def test_plant_objects_are_available_when_the_twin_is_enabled(build_app, store, derived):
    app = build_app()
    plant = app.state.runtime.plant
    assert plant.store is store and plant.derived is derived
    assert plant.tracker is app.state.runtime.tracker
    assert plant.consumer is app.state.runtime.consumer

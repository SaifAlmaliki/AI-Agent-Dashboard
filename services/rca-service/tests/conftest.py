import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
import structlog
from fastapi import FastAPI
from tests.helpers import StaticPrincipals

from rca.api.app import create_app
from rca.core.auth import Principal, sign_token
from rca.core.clock import SourceClock
from rca.core.permissions import ROLES
from rca.core.settings import Settings
from rca.core.template import StackerTemplate, load_template
from rca.detect.state import StateTracker
from rca.ingest.derived_memory import InMemoryDerivedStore
from rca.ingest.memory import InMemoryStore
from rca.workers.runtime import use_windows_selector_loop

use_windows_selector_loop()  # aiomqtt needs the selector loop on Windows, with its send fix

ROOT = Path(__file__).resolve().parents[1]
_END = object()


@pytest.fixture(autouse=True)
def _no_ambient_bus_override(monkeypatch):
    monkeypatch.delenv("TWIN_ALLOW_NONLOCAL_BUS", raising=False)


@pytest.fixture(autouse=True)
def _reset_structlog():
    # configure_logging() binds sys.stdout; don't leave a closed pytest capture behind
    yield
    structlog.reset_defaults()


@pytest.fixture(scope="session")
def template() -> StackerTemplate:
    return load_template(ROOT / "config" / "stacker.yaml")


@pytest.fixture
def clock() -> SourceClock:
    return SourceClock("replay")


@pytest.fixture
def tracker(template: StackerTemplate, clock: SourceClock) -> StateTracker:
    return StateTracker(template, freshness_s=300, clock=clock)


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        RCA_DATABASE_URL="postgresql+asyncpg://u:p@localhost/twin",
        RCA_SHARED_SECRET="x" * 32,
    )


@pytest.fixture
def replay_settings(test_settings: Settings) -> Settings:
    return test_settings.model_copy(update={"TWIN_SOURCE_MODE": "replay"})


def make_token(
    settings: Settings, role: str = "operator", now: float | None = None, secret: str | None = None
) -> str:
    principal = Principal(sub="user-1", name="Ada Operator", role=role)
    secret = secret or settings.RCA_SHARED_SECRET.get_secret_value()
    return sign_token(principal, secret, now=now)


@pytest.fixture
def token(test_settings: Settings) -> str:
    return make_token(test_settings)


@pytest.fixture
def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def session_principal(role: str = "operator", **overrides) -> Principal:
    fields = {
        "sub": f"user-{role}",
        "name": f"Test {role}",
        "role": role,
        "kind": "session",
        "email": f"{role}@example.com",
        **overrides,
    }
    return Principal(**fields)


def session_token(role: str = "operator") -> str:
    return f"session-token-{role}"


@pytest.fixture
def session_auth() -> Callable[..., dict[str, str]]:
    """`session_auth("admin")` → headers for the fake session token of that role."""

    def headers(role: str = "operator") -> dict[str, str]:
        return {"Authorization": f"Bearer {session_token(role)}"}

    return headers


class FakeBus:
    """Stands in for the bus subscription: tests `push()` events, `fail()` or `end()` it."""

    def __init__(self) -> None:
        self.queue: asyncio.Queue = asyncio.Queue()

    def __aiter__(self) -> "FakeBus":
        return self

    async def __anext__(self):
        item = await self.queue.get()
        if item is _END:
            raise StopAsyncIteration
        if isinstance(item, Exception):
            raise item
        return item

    async def push(self, event) -> None:
        await self.queue.put(event)

    async def fail(self, exc: Exception) -> None:
        await self.queue.put(exc)

    async def end(self) -> None:
        await self.queue.put(_END)


@pytest.fixture
def bus() -> FakeBus:
    return FakeBus()


class FakeEngine:
    """Enough of an `AsyncEngine` for `/v1/ready`: `connect()` runs `SELECT 1` or raises."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.statements: list[str] = []

    def connect(self) -> "FakeEngine":
        if self.error is not None:
            raise self.error
        return self

    async def __aenter__(self) -> "FakeEngine":
        return self

    async def __aexit__(self, *_exc) -> None:
        return None

    async def execute(self, statement) -> None:
        self.statements.append(str(statement))


@pytest.fixture
def store(template: StackerTemplate) -> InMemoryStore:
    return InMemoryStore(template)


@pytest.fixture
def derived() -> InMemoryDerivedStore:
    return InMemoryDerivedStore()


@pytest.fixture
def build_app(
    test_settings: Settings,
    template: StackerTemplate,
    store: InMemoryStore,
    derived: InMemoryDerivedStore,
    bus,
):
    def build(settings: Settings | None = None, **overrides) -> FastAPI:
        kwargs = {
            "store": store,
            "derived": derived,
            "bus_source": bus,
            "template": template,
            "principals": StaticPrincipals(
                {session_token(role): session_principal(role) for role in ROLES}
            ),
            **overrides,
        }
        return create_app(settings or test_settings, **kwargs)

    return build


@pytest.fixture
def running_client(build_app) -> Callable:
    """`async with running_client(settings) as (client, app)`: lifespan on (warm + bus tasks)."""

    @asynccontextmanager
    async def run(settings: Settings | None = None, **overrides):
        app = build_app(settings, **overrides)
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
                yield c, app

    return run


@pytest.fixture
async def client(build_app):
    """Lifespan off: the bus consumer is not running, so `/v1/ready` reports the bus as down."""
    transport = httpx.ASGITransport(app=build_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c

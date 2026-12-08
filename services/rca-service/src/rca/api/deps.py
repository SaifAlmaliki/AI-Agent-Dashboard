from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.requests import HTTPConnection

from rca.core.auth import AuthError, Principal, verify_token
from rca.core.clock import SourceClock
from rca.core.db import ping_engine
from rca.core.settings import Settings
from rca.core.template import Scope, StackerTemplate
from rca.detect.state import StateTracker
from rca.ingest.derived import DerivedStore
from rca.ingest.hub import StreamHub
from rca.ingest.store import MICROSECOND, TimeSeriesStore
from rca.workers.bus_consumer import BusConsumer

_bearer = HTTPBearer(auto_error=False, description="HS256 JWT signed by the Next.js app")


@dataclass(frozen=True)
class Plant:
    """What the plant routers use; `Runtime.plant` is the only way to get one."""

    store: TimeSeriesStore
    derived: DerivedStore
    tracker: StateTracker
    consumer: BusConsumer


@dataclass
class Runtime:
    """`engine` is None only when the stores were injected without one (unit tests). The plant
    members are None when `TWIN_ENABLED` is false: plant code reads them through `plant`."""

    settings: Settings
    template: StackerTemplate
    engine: AsyncEngine | None
    store: TimeSeriesStore | None
    clock: SourceClock
    tracker: StateTracker | None
    hub: StreamHub
    consumer: BusConsumer | None
    overview_scope: Scope
    rca_scope: Scope
    derived: DerivedStore | None

    async def db_ready(self) -> bool:
        if self.engine is not None:
            return await ping_engine(self.engine)
        return await self.plant.store.ping()

    @property
    def plant(self) -> Plant:
        members = (self.store, self.derived, self.tracker, self.consumer)
        if any(member is None for member in members):
            raise RuntimeError("the knowledge twin is disabled (TWIN_ENABLED=false)")
        return Plant(*members)

    def stackers_in(self, scope: Scope) -> list[int]:
        return [n for n in range(1, self.template.stacker_count + 1) if scope.matches(n)]

    def stacker_path(self, number: int) -> str:
        return self.template.stacker_path(number)

    def window_end(self) -> datetime:
        """One microsecond past source-clock 'now', so an event stamped exactly 'now'
        (replay mode) is inside the half-open `[start, end)` store window."""
        return self.clock.now() + MICROSECOND

    def window(self, hours: int) -> tuple[datetime, datetime]:
        end = self.window_end()
        return end - timedelta(hours=hours), end


def get_runtime(conn: HTTPConnection) -> Runtime:
    return conn.app.state.runtime


RuntimeDep = Annotated[Runtime, Depends(get_runtime)]


def require_principal(
    runtime: RuntimeDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal:
    if credentials is None:
        raise _unauthorized("missing bearer token")
    try:
        secret = runtime.settings.RCA_SHARED_SECRET.get_secret_value()
        return verify_token(credentials.credentials, secret)
    except AuthError as exc:
        raise _unauthorized(str(exc)) from exc


PrincipalDep = Annotated[Principal, Depends(require_principal)]


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"}
    )

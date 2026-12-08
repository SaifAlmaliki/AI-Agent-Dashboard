from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, Protocol

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.requests import HTTPConnection

from rca.core.auth import AUDIENCE, AuthError, Principal, unverified_audience, verify_token
from rca.core.clock import SourceClock
from rca.core.db import ping_engine
from rca.core.errors import Forbidden, PasswordChangeRequired, Unauthorized
from rca.core.permissions import Permission
from rca.core.security import RUN_AUDIENCE, RunClaims, verify_run_token
from rca.core.settings import Settings
from rca.core.template import Scope, StackerTemplate
from rca.detect.state import StateTracker
from rca.ingest.derived import DerivedStore
from rca.ingest.hub import StreamHub
from rca.ingest.store import MICROSECOND, TimeSeriesStore
from rca.workers.bus_consumer import BusConsumer

_bearer = HTTPBearer(auto_error=False, description="HS256 JWT signed by the Next.js app")

SIGN_IN_AGAIN = "Please sign in again."
NO_ACCESS = "You don't have access to this."
# What the legacy stream JWT may do: the plant routes it was made for (removed in Task 17)
LEGACY_STREAM_PERMISSIONS = frozenset(
    {Permission.PLANT_READ, Permission.INCIDENTS_READ, Permission.INCIDENTS_DISMISS}
)


class PrincipalSource(Protocol):
    """Finds who a bearer belongs to; the auth service implements it (Task 4)."""

    async def for_session(self, token: str) -> Principal | None: ...

    async def for_run(self, claims: RunClaims) -> Principal | None: ...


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
    principals: PrincipalSource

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


class NoPrincipals:
    """The default source: no session or run is ever known (until the auth service is wired)."""

    async def for_session(self, token: str) -> Principal | None:
        return None

    async def for_run(self, claims: RunClaims) -> Principal | None:
        return None


def _legacy_principal(token: str, secret: str) -> Principal:
    principal = verify_token(token, secret)
    if principal.role == "member":  # until Task 5 removes the role
        principal = principal.model_copy(update={"role": "operator"})
    return principal


async def require_principal(
    runtime: RuntimeDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal:
    if credentials is None:
        raise Unauthorized(SIGN_IN_AGAIN)
    token = credentials.credentials
    secret = runtime.settings.RCA_SHARED_SECRET.get_secret_value()
    audience = unverified_audience(token) if token.count(".") == 2 else None
    try:
        if audience == RUN_AUDIENCE:
            principal = await runtime.principals.for_run(verify_run_token(token, secret))
        elif audience == AUDIENCE:
            principal = _legacy_principal(token, secret)
        else:
            principal = await runtime.principals.for_session(token)
    except AuthError:
        principal = None
    if principal is None:
        raise Unauthorized(SIGN_IN_AGAIN)
    return principal


PrincipalDep = Annotated[Principal, Depends(require_principal)]


def require(
    permission: Permission | None = None,
    *,
    allow_run: bool = False,
    allow_password_change: bool = False,
):
    """A dependency that returns the `Principal` if it may use this endpoint. Every endpoint
    declares its need here; `permission=None` means any signed-in user."""

    def dependency(principal: PrincipalDep) -> Principal:
        if principal.kind == "run" and not allow_run:
            raise Forbidden("Not available to background runs.", code="run_not_allowed")
        if principal.must_change_password and not allow_password_change:
            raise PasswordChangeRequired("Change your password first.")
        if permission is not None and permission not in principal.permissions:
            raise Forbidden(NO_ACCESS)
        if principal.kind == "stream" and permission not in LEGACY_STREAM_PERMISSIONS:
            raise Forbidden(NO_ACCESS)
        return principal

    dependency.required_permission = permission
    dependency.allow_run = allow_run
    dependency.allow_password_change = allow_password_change
    dependency.require_marker = True
    return dependency

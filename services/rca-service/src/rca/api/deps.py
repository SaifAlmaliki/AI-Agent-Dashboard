from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Annotated, ClassVar, Protocol

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.requests import HTTPConnection

from rca.core.auth import AUDIENCE, AuthError, Principal, unverified_audience, verify_token
from rca.core.clock import SourceClock
from rca.core.db import ping_engine
from rca.core.errors import (
    NO_ACCESS,
    Forbidden,
    PasswordChangeRequired,
    Unauthorized,
    Unavailable,
)
from rca.core.permissions import Permission
from rca.core.security import RUN_AUDIENCE, RunClaims, verify_run_token
from rca.core.settings import Settings
from rca.core.template import Scope, StackerTemplate
from rca.detect.state import StateTracker
from rca.ingest.derived import DerivedStore
from rca.ingest.hub import StreamHub
from rca.ingest.store import MICROSECOND, TimeSeriesStore
from rca.workers.bus_consumer import BusConsumer

if TYPE_CHECKING:  # the jobs service reaches the tasks service, which imports this module
    from rca.domains.jobs.service import JobsService

_bearer = HTTPBearer(auto_error=False, description="HS256 JWT signed by the Next.js app")

SIGN_IN_AGAIN = "Please sign in again."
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
    # None without an engine (unit tests with injected stores)
    jobs: "JobsService | None" = None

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


def get_engine(runtime: RuntimeDep) -> AsyncEngine:
    """The one engine, for the app domains' services."""
    if runtime.engine is None:
        raise Unavailable("The database isn't available.")
    return runtime.engine


EngineDep = Annotated[AsyncEngine, Depends(get_engine)]


async def require_principal(
    runtime: RuntimeDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal:
    if credentials is None:
        raise Unauthorized(SIGN_IN_AGAIN)
    token = credentials.credentials
    secret = runtime.settings.RCA_SHARED_SECRET.get_secret_value()
    audience = unverified_audience(token) if token.count(".") == 2 else None
    # The kind is stamped here from how the bearer was verified, never taken from the source
    try:
        if audience == RUN_AUDIENCE:
            claims = verify_run_token(token, secret)
            principal = await runtime.principals.for_run(claims)
            stamp = {"kind": "run", "task_id": claims.task_id, "agent_id": claims.agent_id}
        elif audience == AUDIENCE:
            principal, stamp = verify_token(token, secret), {}
        else:
            principal = await runtime.principals.for_session(token)
            stamp = {"kind": "session", "task_id": None, "agent_id": None}
    except AuthError:
        principal = None
    if principal is None:
        raise Unauthorized(SIGN_IN_AGAIN)
    return principal.model_copy(update=stamp)


PrincipalDep = Annotated[Principal, Depends(require_principal)]


@dataclass(frozen=True, eq=False)
class Requirement:
    """What an endpoint needs of its caller, as a dependency that returns the `Principal`.
    `required_permission=None` means any signed-in user. Tests read the fields to check that
    every route declares one (`require_marker`)."""

    required_permission: Permission | None = None
    allow_run: bool = False
    allow_password_change: bool = False
    require_marker: ClassVar[bool] = True

    def __call__(self, principal: PrincipalDep) -> Principal:
        if principal.kind == "run" and not self.allow_run:
            raise Forbidden("Not available to background runs.", code="run_not_allowed")
        if principal.must_change_password and not self.allow_password_change:
            raise PasswordChangeRequired("Change your password first.")
        permission = self.required_permission
        if permission is not None and permission not in principal.permissions:
            raise Forbidden(NO_ACCESS)
        if principal.kind == "stream" and permission not in LEGACY_STREAM_PERMISSIONS:
            raise Forbidden(NO_ACCESS)
        return principal


def require(
    permission: Permission | None = None,
    *,
    allow_run: bool = False,
    allow_password_change: bool = False,
) -> Requirement:
    """Every endpoint declares its need here: `Depends(require(Permission.AGENTS_USE))`."""
    return Requirement(permission, allow_run, allow_password_change)

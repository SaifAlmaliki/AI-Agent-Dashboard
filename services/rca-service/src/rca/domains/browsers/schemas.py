"""An agent's cloud browser: the login context it keeps and the one session that may use it."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from rca.core.app_model import AppModel
from rca.db.app_tables import SESSION_KINDS

SessionKind = Literal[*SESSION_KINDS]
# The browser provider's ids and urls; the caps only refuse a huge body before any work
Id = Annotated[str, Field(min_length=1, max_length=200)]
Url = Annotated[str, Field(min_length=1, max_length=20_000)]
Host = Annotated[str, Field(min_length=1, max_length=253)]
# Browserbase sessions end by themselves after at most this long
SESSION_SECONDS_MAX = 3600


class BrowserStateOut(AppModel):
    """What the agent's browser is doing. An agent that never used a browser has `context_id`
    None and nothing else set; `open` is a session that is running (not still starting) on a
    lease that has not run out."""

    context_id: str | None
    signed_in_hosts: list[str]
    session_id: str | None
    session_kind: SessionKind | None
    live_view_url: str | None
    current_url: str | None
    lease_expires_at: datetime | None
    last_session_ended_at: datetime | None
    open: bool


class CreateBrowserIn(AppModel):
    context_id: Id


class BrowserCreated(AppModel):
    """`created` is False when another run created the row first; its context is the one in use."""

    created: bool
    state: BrowserStateOut


class LeaseIn(AppModel):
    """`held` is the session id the caller saw (None for none): the lease is taken only if the
    row still holds it."""

    kind: SessionKind
    held: Id | None


class ConfirmLeaseIn(AppModel):
    session_id: Id
    live_view_url: Url
    timeout_seconds: int = Field(ge=1, le=SESSION_SECONDS_MAX)


class SessionIn(AppModel):
    session_id: Id


class CurrentUrlIn(AppModel):
    session_id: Id
    url: Url


class HostIn(AppModel):
    host: Host


class BrowserRemoved(AppModel):
    """The context the caller must delete at the browser provider; None when there was no row."""

    context_id: str | None

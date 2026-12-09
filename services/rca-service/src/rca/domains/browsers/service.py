"""An agent's cloud browser: who may touch which agent's, and what a taken lease means."""

from sqlalchemy import Row
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from rca.core.auth import Principal
from rca.core.errors import Conflict, NotFound
from rca.domains.agents.service import MISSING_AGENT, owned_agent, scoped_agent_id
from rca.domains.browsers import repository
from rca.domains.browsers.schemas import (
    BrowserCreated,
    BrowserRemoved,
    BrowserStateOut,
    ConfirmLeaseIn,
    CurrentUrlIn,
    LeaseIn,
)

BROWSER_BUSY = "This agent's browser is being used by another task. Try again when it finishes."
BROWSER_IN_USE = "The browser is in use. Try again when it finishes."


def _state(row: Row) -> BrowserStateOut:
    return BrowserStateOut.model_validate(row)


async def get_state(engine: AsyncEngine, principal: Principal, agent_id: str) -> BrowserStateOut:
    found = scoped_agent_id(principal, agent_id)
    async with engine.connect() as conn:
        row = await repository.find_state(conn, principal.sub, found)
    if row is None:
        raise NotFound(MISSING_AGENT)
    return _state(row)


async def create_row(
    engine: AsyncEngine, principal: Principal, agent_id: str, context_id: str
) -> BrowserCreated:
    async with engine.begin() as conn:
        found = (await owned_agent(conn, principal, agent_id)).id
        try:
            created = await repository.insert_browser(conn, principal.sub, found, context_id)
        except IntegrityError:
            # the agent was deleted after the check: the foreign key refuses the row
            raise NotFound(MISSING_AGENT) from None
        row = await repository.find_state(conn, principal.sub, found)
    return BrowserCreated(created=created, state=_state(row))


async def take_lease(
    engine: AsyncEngine, principal: Principal, agent_id: str, body: LeaseIn
) -> None:
    async with engine.begin() as conn:
        found = (await owned_agent(conn, principal, agent_id)).id
        if not await repository.lease(conn, principal.sub, found, body.kind, body.held):
            raise Conflict(BROWSER_BUSY, code="browser_busy")


async def confirm_lease(
    engine: AsyncEngine, principal: Principal, agent_id: str, body: ConfirmLeaseIn
) -> None:
    async with engine.begin() as conn:
        found = (await owned_agent(conn, principal, agent_id)).id
        confirmed = await repository.confirm_lease(
            conn,
            principal.sub,
            found,
            session_id=body.session_id,
            live_view_url=body.live_view_url,
            timeout_seconds=body.timeout_seconds,
        )
        if not confirmed:
            raise Conflict(BROWSER_BUSY, code="lease_lost")


async def abort_lease(engine: AsyncEngine, principal: Principal, agent_id: str) -> None:
    async with engine.begin() as conn:
        found = (await owned_agent(conn, principal, agent_id)).id
        await repository.abort_lease(conn, principal.sub, found)


async def release_lease(
    engine: AsyncEngine, principal: Principal, agent_id: str, session_id: str
) -> None:
    async with engine.begin() as conn:
        found = (await owned_agent(conn, principal, agent_id)).id
        await repository.release_lease(conn, principal.sub, found, session_id)


async def save_current_url(
    engine: AsyncEngine, principal: Principal, agent_id: str, body: CurrentUrlIn
) -> None:
    async with engine.begin() as conn:
        found = (await owned_agent(conn, principal, agent_id)).id
        await repository.set_current_url(conn, principal.sub, found, body.session_id, body.url)


async def add_signed_in_host(
    engine: AsyncEngine, principal: Principal, agent_id: str, host: str
) -> None:
    async with engine.begin() as conn:
        found = (await owned_agent(conn, principal, agent_id)).id
        await repository.add_signed_in_host(conn, principal.sub, found, host)


async def sign_out(engine: AsyncEngine, principal: Principal, agent_id: str) -> BrowserRemoved:
    """Forgets every login: the row goes, and the caller deletes the context at the provider.
    Refused while a session holds the browser."""
    async with engine.begin() as conn:
        found = (await owned_agent(conn, principal, agent_id)).id
        context_id = await repository.delete_idle_browser(conn, principal.sub, found)
        if context_id is None:
            state = await repository.find_state(conn, principal.sub, found)
            if state is not None and state.context_id is not None:
                raise Conflict(BROWSER_IN_USE, code="browser_in_use")
    return BrowserRemoved(context_id=context_id)

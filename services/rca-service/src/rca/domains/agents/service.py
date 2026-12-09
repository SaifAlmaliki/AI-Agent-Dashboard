"""A user's agents: validating the form, and the delete that hands back what Node cleans up."""

from uuid import UUID

from sqlalchemy import Row
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from rca.core.auth import Principal
from rca.core.errors import NotFound, Validation
from rca.core.ids import parse_uuid
from rca.domains.agents import repository
from rca.domains.agents.schemas import (
    AGENT_INSTRUCTIONS_MAX,
    AGENT_NAME_MAX,
    AgentBrowser,
    AgentDeleted,
    AgentOut,
    CreateAgentIn,
    UpdateAgentIn,
)

NAME_REQUIRED = "Please give your agent a name."
NAME_TOO_LONG = f"Name must be {AGENT_NAME_MAX} characters or fewer."
INSTRUCTIONS_TOO_LONG = f"Instructions must be {AGENT_INSTRUCTIONS_MAX} characters or fewer."
MISSING_AGENT = "This agent no longer exists."


def _name(raw: str) -> str:
    name = raw.strip()
    if not name:
        raise Validation(NAME_REQUIRED, code="name_required")
    if len(name) > AGENT_NAME_MAX:
        raise Validation(NAME_TOO_LONG, code="name_too_long")
    return name


def _instructions(raw: str) -> str | None:
    """Trimmed; blank is no instructions."""
    text = raw.strip()
    if len(text) > AGENT_INSTRUCTIONS_MAX:
        raise Validation(INSTRUCTIONS_TOO_LONG, code="instructions_too_long")
    return text or None


def _out(row: Row) -> AgentOut:
    return AgentOut.model_validate(row)


async def list_agents(engine: AsyncEngine, user_id: str) -> list[AgentOut]:
    async with engine.connect() as conn:
        return [_out(row) for row in await repository.list_agents(conn, user_id)]


def scoped_agent_id(principal: Principal, agent_id: str) -> UUID:
    """The agent a path names. A background run sees only the agent it runs for; a malformed id
    and any other agent are as good as missing."""
    found = parse_uuid(agent_id)
    if found is None or (principal.kind == "run" and principal.agent_id != str(found)):
        raise NotFound(MISSING_AGENT)
    return found


async def owned_agent(conn: AsyncConnection, principal: Principal, agent_id: str) -> Row:
    """The caller's agent for `agent_id`; the domains that hang rows on an agent start here."""
    row = await repository.find_agent(conn, principal.sub, scoped_agent_id(principal, agent_id))
    if row is None:
        raise NotFound(MISSING_AGENT)
    return row


async def get_agent(engine: AsyncEngine, principal: Principal, agent_id: str) -> AgentOut:
    async with engine.connect() as conn:
        return _out(await owned_agent(conn, principal, agent_id))


async def create_agent(engine: AsyncEngine, user_id: str, body: CreateAgentIn) -> AgentOut:
    name = _name(body.name)
    instructions = _instructions(body.instructions or "")
    async with engine.begin() as conn:
        row = await repository.insert_agent(
            conn,
            user_id,
            name=name,
            avatar=body.avatar,
            color=body.color,
            instructions=instructions,
        )
    return _out(row)


async def update_agent(
    engine: AsyncEngine, user_id: str, agent_id: str, body: UpdateAgentIn
) -> AgentOut:
    found = parse_uuid(agent_id)
    if found is None:
        raise NotFound(MISSING_AGENT)
    changes: dict[str, str | None] = {}
    if body.name is not None:
        changes["name"] = _name(body.name)
    if body.avatar is not None:
        changes["avatar"] = body.avatar
    if body.instructions is not None:
        changes["instructions"] = _instructions(body.instructions)
    async with engine.begin() as conn:
        if changes:
            row = await repository.update_agent(conn, user_id, found, changes)
        else:
            row = await repository.find_agent(conn, user_id, found)
    if row is None:
        raise NotFound(MISSING_AGENT)
    return _out(row)


async def delete_agent(engine: AsyncEngine, user_id: str, agent_id: str) -> AgentDeleted:
    found = parse_uuid(agent_id)
    if found is None:
        raise NotFound(MISSING_AGENT)
    async with engine.begin() as conn:
        row = await repository.delete_agent(conn, user_id, found)
    if row is None:
        raise NotFound(MISSING_AGENT)
    if row.context_id is None:
        return AgentDeleted(browser=None)
    return AgentDeleted(browser=AgentBrowser(context_id=row.context_id, session_id=row.session_id))

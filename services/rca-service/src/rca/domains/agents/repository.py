"""All SQL of the agents domain. Every query takes the owner's id."""

from uuid import UUID

from sqlalchemy import Row, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncConnection

from rca.db.app_tables import agent_browsers, agents

_COLUMNS = (
    agents.c.id,
    agents.c.user_id,
    agents.c.name,
    agents.c.avatar,
    agents.c.color,
    agents.c.instructions,
    agents.c.created_at,
    agents.c.updated_at,
)


async def list_agents(conn: AsyncConnection, user_id: str) -> list[Row]:
    """Newest first, so a new agent is visible right away."""
    result = await conn.execute(
        select(*_COLUMNS)
        .where(agents.c.user_id == user_id)
        .order_by(agents.c.created_at.desc(), agents.c.id.desc())
    )
    return list(result.all())


async def find_agent(conn: AsyncConnection, user_id: str, agent_id: UUID) -> Row | None:
    result = await conn.execute(
        select(*_COLUMNS).where(agents.c.id == agent_id, agents.c.user_id == user_id)
    )
    return result.first()


async def hold_agent(conn: AsyncConnection, agent_id: UUID) -> bool:
    """Keeps the agent from being deleted until the transaction ends (`FOR KEY SHARE`: renaming
    it is still fine), for work that locks its widgets and then adds a row that names it. Taken
    before those locks, so a delete (which locks the agent, then its widgets) can't deadlock
    with it. False when the agent is gone."""
    result = await conn.execute(
        select(agents.c.id).where(agents.c.id == agent_id).with_for_update(key_share=True)
    )
    return result.first() is not None


async def insert_agent(
    conn: AsyncConnection,
    user_id: str,
    *,
    name: str,
    avatar: str,
    color: str,
    instructions: str | None,
) -> Row:
    result = await conn.execute(
        agents.insert()
        .values(user_id=user_id, name=name, avatar=avatar, color=color, instructions=instructions)
        .returning(*_COLUMNS)
    )
    return result.one()


async def update_agent(
    conn: AsyncConnection, user_id: str, agent_id: UUID, changes: dict[str, str | None]
) -> Row | None:
    """Sets the given columns (`instructions` may be None, which clears it); None when the user
    has no such agent."""
    result = await conn.execute(
        update(agents)
        .where(agents.c.id == agent_id, agents.c.user_id == user_id)
        .values(**changes, updated_at=func.now())
        .returning(*_COLUMNS)
    )
    return result.first()


async def delete_agent(conn: AsyncConnection, user_id: str, agent_id: UUID) -> Row | None:
    """Deletes the agent (its chat, widgets, schedules, tasks, approvals and browser row go with
    it) and returns the browser it had, read in the same statement. None when the user has no
    such agent; a row with `context_id` None when it had no browser."""
    browser = (
        select(agent_browsers.c.context_id, agent_browsers.c.session_id)
        .where(agent_browsers.c.agent_id == agent_id, agent_browsers.c.user_id == user_id)
        .cte("b")
    )
    result = await conn.execute(
        delete(agents)
        .where(agents.c.id == agent_id, agents.c.user_id == user_id)
        .add_cte(browser)
        .returning(
            select(browser.c.context_id).scalar_subquery().label("context_id"),
            select(browser.c.session_id).scalar_subquery().label("session_id"),
        )
    )
    return result.first()

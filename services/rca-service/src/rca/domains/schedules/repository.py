"""All SQL of the schedules domain: the user's scheduled tasks (`agent_schedules`). Every query
takes the owner's id.

Lock order of everything here that writes (confirm, edit, delete, a run's claim): the agent
(`FOR KEY SHARE`, `agents.hold_agent`), then the linked widget (`FOR KEY SHARE`,
`widgets.hold_widget`; a run's claim has no widget), then the schedule rows, and only then what
the delete cascades into or the run inserts (the tasks). The widget comes before any task, as in
`tasks.repository.claim_widget_update`, and so does a run's finish
(`tasks.service._hold_what_the_finish_queues`): agent, widget, then its task row."""

from uuid import UUID

from sqlalchemy import Row, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from rca.db.app_tables import agent_schedules, users
from rca.domains.agents import repository as agents
from rca.domains.widgets.repository import PROPOSAL_AGE

CONFIRMED = ("active", "finished")

_COLUMNS = tuple(agent_schedules.c)


def _owned(user_id: str, schedule_id: UUID):
    return (agent_schedules.c.id == schedule_id, agent_schedules.c.user_id == user_id)


async def find_schedule(conn: AsyncConnection, user_id: str, schedule_id: UUID) -> Row | None:
    """The user's schedule in any status."""
    result = await conn.execute(select(*_COLUMNS).where(*_owned(user_id, schedule_id)))
    return result.first()


async def find_confirmed(conn: AsyncConnection, user_id: str, schedule_id: UUID) -> Row | None:
    """The user's schedule when it has been confirmed (active, paused or finished)."""
    result = await conn.execute(
        select(*_COLUMNS).where(
            *_owned(user_id, schedule_id), agent_schedules.c.status.in_(CONFIRMED)
        )
    )
    return result.first()


async def lock_confirmed(conn: AsyncConnection, user_id: str, schedule_id: UUID) -> Row | None:
    """The same, locked until the transaction ends, for a change that reads it first."""
    result = await conn.execute(
        select(*_COLUMNS)
        .where(*_owned(user_id, schedule_id), agent_schedules.c.status.in_(CONFIRMED))
        .with_for_update()
    )
    return result.first()


async def due_candidates(conn: AsyncConnection) -> list[Row]:
    """Every owner's active schedules that are not paused, with only what working out when each
    is due needs (`id`, `agent_id`, `rule`, `timezone`, `due_since`); the service decides which
    of them are due. Leaves out disabled owners."""
    result = await conn.execute(
        select(
            agent_schedules.c.id,
            agent_schedules.c.agent_id,
            agent_schedules.c.rule,
            agent_schedules.c.timezone,
            agent_schedules.c.due_since,
        )
        .join(users, users.c.id == agent_schedules.c.user_id)
        .where(
            agent_schedules.c.status == "active",
            agent_schedules.c.enabled.is_(True),
            users.c.disabled_at.is_(None),
        )
        .order_by(agent_schedules.c.due_since, agent_schedules.c.id)
    )
    return list(result.all())


async def lock_due_schedule(conn: AsyncConnection, schedule: Row) -> Row | None:
    """The schedule as the sweep listed it, locked until the transaction ends, or None when it
    has changed since: gone, paused, finished, or counting from another moment (edited, resumed
    or run: its `due_since` is no longer the one its due time was worked out from). The agent is
    held first (the lock order above), so a delete of the agent waits for the claim."""
    if not await agents.hold_agent(conn, schedule.agent_id):
        return None
    result = await conn.execute(
        select(*_COLUMNS)
        .where(
            agent_schedules.c.id == schedule.id,
            agent_schedules.c.status == "active",
            agent_schedules.c.enabled.is_(True),
            agent_schedules.c.due_since.is_not_distinct_from(schedule.due_since),
        )
        .with_for_update()
    )
    return result.first()


async def list_schedules(
    conn: AsyncConnection, user_id: str, agent_id: UUID, statuses: tuple[str, ...]
) -> list[Row]:
    """The agent's schedules in these statuses, newest first."""
    result = await conn.execute(
        select(*_COLUMNS)
        .where(
            agent_schedules.c.user_id == user_id,
            agent_schedules.c.agent_id == agent_id,
            agent_schedules.c.status.in_(statuses),
        )
        .order_by(agent_schedules.c.created_at.desc(), agent_schedules.c.id.desc())
    )
    return list(result.all())


async def count_active(conn: AsyncConnection, user_id: str, agent_id: UUID) -> int:
    result = await conn.execute(
        select(func.count())
        .select_from(agent_schedules)
        .where(
            agent_schedules.c.user_id == user_id,
            agent_schedules.c.agent_id == agent_id,
            agent_schedules.c.status == "active",
        )
    )
    return result.scalar_one()


async def lock_active(conn: AsyncConnection, user_id: str, agent_id: UUID) -> None:
    """Locks the agent's active schedules until the transaction ends, in id order, so that taking
    a proposal and then counting them (`count_active`, a statement of its own: it sees what a
    transaction that held the locks just committed) can't be raced."""
    await conn.execute(
        select(agent_schedules.c.id)
        .where(
            agent_schedules.c.user_id == user_id,
            agent_schedules.c.agent_id == agent_id,
            agent_schedules.c.status == "active",
        )
        .order_by(agent_schedules.c.id)
        .with_for_update()
    )


async def insert_proposal(conn: AsyncConnection, values: dict) -> UUID:
    result = await conn.execute(
        insert(agent_schedules).values(**values).returning(agent_schedules.c.id)
    )
    return result.scalar_one()


async def delete_stale_proposals(conn: AsyncConnection, user_id: str, agent_id: UUID) -> None:
    """The agent's cards nobody answered for a week: they say so once these are gone."""
    await conn.execute(
        delete(agent_schedules).where(
            agent_schedules.c.user_id == user_id,
            agent_schedules.c.agent_id == agent_id,
            agent_schedules.c.status == "proposed",
            agent_schedules.c.created_at < func.now() - PROPOSAL_AGE,
        )
    )


async def claim_proposal(
    conn: AsyncConnection, user_id: str, schedule_id: UUID, changes: dict
) -> Row | None:
    """Takes a proposal that is still waiting (`proposed`) in one statement, so of two confirms
    exactly one gets the row; None when it was already taken (or is not the user's)."""
    result = await conn.execute(
        update(agent_schedules)
        .where(*_owned(user_id, schedule_id), agent_schedules.c.status == "proposed")
        .values(**changes)
        .returning(*_COLUMNS)
    )
    return result.first()


async def decline_proposal(conn: AsyncConnection, user_id: str, schedule_id: UUID) -> bool:
    """False when it was no longer waiting."""
    result = await conn.execute(
        update(agent_schedules)
        .where(*_owned(user_id, schedule_id), agent_schedules.c.status == "proposed")
        .values(status="declined")
        .returning(agent_schedules.c.id)
    )
    return result.first() is not None


async def update_confirmed(
    conn: AsyncConnection, user_id: str, schedule_id: UUID, changes: dict
) -> Row | None:
    """Changes a confirmed schedule in one statement; None when the user has no such schedule."""
    result = await conn.execute(
        update(agent_schedules)
        .where(*_owned(user_id, schedule_id), agent_schedules.c.status.in_(CONFIRMED))
        .values(**changes)
        .returning(*_COLUMNS)
    )
    return result.first()


async def delete_confirmed(conn: AsyncConnection, user_id: str, schedule_id: UUID) -> bool:
    """Its past runs stay in the history (their `schedule_id` is cleared). False when the user
    has no such schedule."""
    result = await conn.execute(
        delete(agent_schedules)
        .where(*_owned(user_id, schedule_id), agent_schedules.c.status.in_(CONFIRMED))
        .returning(agent_schedules.c.id)
    )
    return result.first() is not None


async def delete_replaced(
    conn: AsyncConnection, user_id: str, agent_id: UUID, schedule_id: UUID
) -> None:
    """Removes the active schedule of the agent that a confirmed proposal replaces."""
    await conn.execute(
        delete(agent_schedules).where(
            *_owned(user_id, schedule_id),
            agent_schedules.c.agent_id == agent_id,
            agent_schedules.c.status == "active",
        )
    )

"""All SQL of the messages domain: the chat history, approval answers, and the widget and
schedule rows the cards in it point at. Every query takes the owner's id."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Row, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from rca.db.app_tables import agent_approvals, agent_messages, agent_schedules, widgets

MODEL_WINDOW = 50


async def insert_messages(
    conn: AsyncConnection, user_id: str, agent_id: UUID, rows: Sequence[dict]
) -> None:
    """One statement, so the rows get consecutive `seq` numbers in the order given."""
    await conn.execute(
        agent_messages.insert().values(
            [{**row, "user_id": user_id, "agent_id": agent_id} for row in rows]
        )
    )


async def latest_messages(
    conn: AsyncConnection, user_id: str, agent_id: UUID, before: int | None, limit: int
) -> list[Row]:
    """Newest first: the latest `limit` rows, or the ones just before the `seq` cursor."""
    query = (
        select(agent_messages)
        .where(agent_messages.c.agent_id == agent_id, agent_messages.c.user_id == user_id)
        .order_by(agent_messages.c.seq.desc())
        .limit(limit)
    )
    if before is not None:
        query = query.where(agent_messages.c.seq < before)
    return list((await conn.execute(query)).all())


async def model_messages(conn: AsyncConnection, user_id: str, agent_id: UUID) -> list[Row]:
    """What the model may see: the latest rows that didn't fail, newest first."""
    result = await conn.execute(
        select(agent_messages)
        .where(
            agent_messages.c.agent_id == agent_id,
            agent_messages.c.user_id == user_id,
            agent_messages.c.failed.is_(False),
        )
        .order_by(agent_messages.c.seq.desc())
        .limit(MODEL_WINDOW)
    )
    return list(result.all())


async def window_touched_private_data(conn: AsyncConnection, user_id: str, agent_id: UUID) -> bool:
    """Whether any of the latest rows, failed ones too, read private data."""
    window = (
        select(agent_messages.c.touched_private_data)
        .where(agent_messages.c.agent_id == agent_id, agent_messages.c.user_id == user_id)
        .order_by(agent_messages.c.seq.desc())
        .limit(MODEL_WINDOW)
        .subquery()
    )
    result = await conn.execute(
        select(func.coalesce(func.bool_or(window.c.touched_private_data), False))
    )
    return bool(result.scalar_one())


async def delete_messages(conn: AsyncConnection, user_id: str, agent_id: UUID) -> int:
    """Approval records stay: they keep each card's sealed token single-use."""
    result = await conn.execute(
        delete(agent_messages)
        .where(agent_messages.c.agent_id == agent_id, agent_messages.c.user_id == user_id)
        .returning(agent_messages.c.id)
    )
    return len(result.all())


async def claim_approval(
    conn: AsyncConnection, user_id: str, agent_id: UUID, card_id: UUID, decision: str
) -> bool:
    """Takes the one answer a card gets. False means it was already answered."""
    result = await conn.execute(
        insert(agent_approvals)
        .values(id=card_id, agent_id=agent_id, user_id=user_id, decision=decision)
        .on_conflict_do_nothing()
        .returning(agent_approvals.c.id)
    )
    return result.first() is not None


async def set_approval_result(
    conn: AsyncConnection, user_id: str, agent_id: UUID, card_id: UUID, ok: bool, message: str
) -> bool:
    result = await conn.execute(
        update(agent_approvals)
        .where(
            agent_approvals.c.id == card_id,
            agent_approvals.c.agent_id == agent_id,
            agent_approvals.c.user_id == user_id,
        )
        .values(ok=ok, message=message)
        .returning(agent_approvals.c.id)
    )
    return result.first() is not None


async def approval_answers(conn: AsyncConnection, user_id: str, ids: Sequence[UUID]) -> list[Row]:
    result = await conn.execute(
        select(
            agent_approvals.c.id,
            agent_approvals.c.decision,
            agent_approvals.c.ok,
            agent_approvals.c.message,
        ).where(agent_approvals.c.id.in_(ids), agent_approvals.c.user_id == user_id)
    )
    return list(result.all())


async def widget_proposal_states(
    conn: AsyncConnection, user_id: str, ids: Sequence[UUID]
) -> list[Row]:
    result = await conn.execute(
        select(widgets.c.id, widgets.c.status, widgets.c.chosen_design).where(
            widgets.c.id.in_(ids), widgets.c.user_id == user_id
        )
    )
    return list(result.all())


async def schedule_states(conn: AsyncConnection, user_id: str, ids: Sequence[UUID]) -> list[Row]:
    result = await conn.execute(
        select(agent_schedules.c.id, agent_schedules.c.status).where(
            agent_schedules.c.id.in_(ids), agent_schedules.c.user_id == user_id
        )
    )
    return list(result.all())

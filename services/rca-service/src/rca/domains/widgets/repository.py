"""All SQL of the widgets domain. Every query takes the owner's id."""

from collections.abc import Collection
from datetime import timedelta
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Row,
    cast,
    delete,
    exists,
    false,
    func,
    literal,
    null,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncConnection

from rca.db.app_tables import agent_tasks, users, widgets
from rca.domains.agents import repository as agents

ACTIVE_TASKS = ("queued", "running")
# Designs nobody picked: their cards say so once these are gone
PROPOSAL_AGE = timedelta(days=7)
# What the overdue sweep reads of a widget: its schedule and when it last ran, and what a queued
# update names (see `tasks.repository.claim_widget_update`)
_DUE_COLUMNS = (
    widgets.c.id,
    widgets.c.user_id,
    widgets.c.agent_id,
    widgets.c.title,
    widgets.c.refresh_brief,
    widgets.c.schedule,
    widgets.c.timezone,
    widgets.c.last_run_at,
    widgets.c.created_at,
)
# `job_schedule_ids` belongs to the retired CloudHike schedules and is never read
_COLUMNS = tuple(column for column in widgets.c if column.name != "job_schedule_ids")
_COPIED = (
    "user_id",
    "agent_id",
    "dashboard_id",
    "title",
    "subtitle",
    "data",
    "proposed_designs",
    "chosen_design",
    "design",
    "appearance",
    "schedule",
    "schedule_enabled",
    "refresh_brief",
    "timezone",
    "private_brief",
    "private_data",
    "data_updated_at",
    "last_run_at",
)


async def list_widgets(
    conn: AsyncConnection, user_id: str, agent_id: UUID | None, dashboard_id: UUID | None
) -> list[Row]:
    """The user's active widgets, newest first, from one agent and/or on one dashboard."""
    query = select(*_COLUMNS).where(widgets.c.user_id == user_id, widgets.c.status == "active")
    if agent_id is not None:
        query = query.where(widgets.c.agent_id == agent_id)
    if dashboard_id is not None:
        query = query.where(widgets.c.dashboard_id == dashboard_id)
    result = await conn.execute(query.order_by(widgets.c.created_at.desc(), widgets.c.id.desc()))
    return list(result.all())


async def refreshing_ids(conn: AsyncConnection, widget_ids: Collection[UUID]) -> set[UUID]:
    """Which of the widgets have an update queued or running."""
    if not widget_ids:
        return set()
    result = await conn.execute(
        select(agent_tasks.c.widget_id)
        .where(agent_tasks.c.widget_id.in_(widget_ids), agent_tasks.c.status.in_(ACTIVE_TASKS))
        .distinct()
    )
    return {row.widget_id for row in result}


async def find_widget(conn: AsyncConnection, user_id: str, widget_id: UUID) -> Row | None:
    """The user's widget in any status."""
    result = await conn.execute(
        select(*_COLUMNS).where(widgets.c.id == widget_id, widgets.c.user_id == user_id)
    )
    return result.first()


def _values(changes: dict) -> dict:
    """The values to write: a JSON column given None is SQL NULL, never the JSON value null."""
    return {
        key: null() if value is None and isinstance(widgets.c[key].type, JSONB) else value
        for key, value in changes.items()
    }


async def update_widget(
    conn: AsyncConnection, user_id: str, widget_id: UUID, changes: dict
) -> Row | None:
    """Changes an active widget in one statement; None when the user has no such widget. A JSON
    column given None is SQL NULL (an `appearance` of None is the design as picked)."""
    result = await conn.execute(
        update(widgets)
        .where(
            widgets.c.id == widget_id, widgets.c.user_id == user_id, widgets.c.status == "active"
        )
        .values(**_values(changes))
        .returning(*_COLUMNS)
    )
    return result.first()


async def lock_widget(conn: AsyncConnection, user_id: str, widget_id: UUID) -> Row | None:
    """The user's active widget, locked until the transaction ends, for a change that reads it
    first (a data append, a schedule move, an edit)."""
    result = await conn.execute(
        select(*_COLUMNS)
        .where(
            widgets.c.id == widget_id, widgets.c.user_id == user_id, widgets.c.status == "active"
        )
        .with_for_update()
    )
    return result.first()


async def hold_widget(conn: AsyncConnection, user_id: str, widget_id: UUID, agent_id: UUID) -> bool:
    """Keeps the user's active widget of this agent from being deleted until the transaction ends
    (`FOR KEY SHARE`: changing it is still fine), for a row that is about to name it. Taken after
    the agent and before any schedule or task row. False when there is no such widget."""
    result = await conn.execute(
        select(widgets.c.id)
        .where(
            widgets.c.id == widget_id,
            widgets.c.user_id == user_id,
            widgets.c.agent_id == agent_id,
            widgets.c.status == "active",
        )
        .with_for_update(key_share=True)
    )
    return result.first() is not None


async def claim_proposal(
    conn: AsyncConnection, user_id: str, widget_id: UUID, changes: dict
) -> Row | None:
    """Takes a proposal that is still waiting (`proposed`) in one statement, so of two picks
    exactly one gets the row; None when it was already taken (or is not the user's)."""
    result = await conn.execute(
        update(widgets)
        .where(
            widgets.c.id == widget_id, widgets.c.user_id == user_id, widgets.c.status == "proposed"
        )
        .values(**_values(changes))
        .returning(*_COLUMNS)
    )
    return result.first()


async def insert_proposal(conn: AsyncConnection, values: dict) -> UUID:
    result = await conn.execute(insert(widgets).values(**_values(values)).returning(widgets.c.id))
    return result.scalar_one()


async def delete_stale_proposals(conn: AsyncConnection, user_id: str, agent_id: UUID) -> None:
    await conn.execute(
        delete(widgets).where(
            widgets.c.user_id == user_id,
            widgets.c.agent_id == agent_id,
            widgets.c.status == "proposed",
            widgets.c.created_at < func.now() - PROPOSAL_AGE,
        )
    )


async def delete_widget(conn: AsyncConnection, user_id: str, widget_id: UUID) -> bool:
    """False when the user has no such widget."""
    result = await conn.execute(
        delete(widgets)
        .where(widgets.c.id == widget_id, widgets.c.user_id == user_id)
        .returning(widgets.c.id)
    )
    return result.first() is not None


async def _lock_active(
    conn: AsyncConnection, user_id: str, agent: ColumnElement | UUID
) -> list[Row]:
    result = await conn.execute(
        select(widgets.c.id, widgets.c.agent_id)
        .where(
            widgets.c.agent_id == agent, widgets.c.user_id == user_id, widgets.c.status == "active"
        )
        .order_by(widgets.c.id)
        .with_for_update()
    )
    return list(result)


async def lock_agent_widgets(conn: AsyncConnection, user_id: str, widget_id: UUID) -> Row | None:
    """Locks every active widget of the agent the user's active widget belongs to, until the
    transaction ends, so counting them (`count_active`, a statement of its own: it sees what a
    transaction that held the locks just committed) and adding another can't be raced. Returns
    that widget's `id` and `agent_id`, or None when the user has no such active widget. Locked in
    id order, so two of these never deadlock."""
    agent_of = (
        select(widgets.c.agent_id)
        .where(
            widgets.c.id == widget_id, widgets.c.user_id == user_id, widgets.c.status == "active"
        )
        .scalar_subquery()
    )
    return next(
        (row for row in await _lock_active(conn, user_id, agent_of) if row.id == widget_id), None
    )


async def lock_agent_active(conn: AsyncConnection, user_id: str, agent_id: UUID) -> None:
    """The same locks for an agent's widgets when a proposal is about to join them."""
    await _lock_active(conn, user_id, agent_id)


async def count_active(conn: AsyncConnection, user_id: str, agent_id: UUID) -> int:
    result = await conn.execute(
        select(func.count())
        .select_from(widgets)
        .where(
            widgets.c.user_id == user_id,
            widgets.c.agent_id == agent_id,
            widgets.c.status == "active",
        )
    )
    return result.scalar_one()


async def copy_widget(
    conn: AsyncConnection,
    user_id: str,
    widget_id: UUID,
    *,
    layout: dict | None,
    size: str | None,
) -> Row | None:
    """A copy of the user's active widget on the same dashboard, with its data, design, restyling
    and update task, copied by the database so nothing is read back and rewritten. It starts
    unlocked. `layout` and `size` are its place, or the original's size and no place; None when
    the user has no such widget (or it has no design yet)."""
    source = widgets.alias("source")
    place = cast(null(), JSONB) if layout is None else cast(literal(layout, JSONB), JSONB)
    chosen = [source.c[name] for name in _COPIED]
    chosen += [
        literal("active"),
        source.c.size if size is None else literal(size),
        place,
        false(),
    ]
    names = [*_COPIED, "status", "size", "layout", "locked"]
    result = await conn.execute(
        insert(widgets)
        .from_select(
            names,
            select(*chosen).where(
                source.c.id == widget_id,
                source.c.user_id == user_id,
                source.c.status == "active",
                func.jsonb_typeof(source.c.design) == "object",
            ),
        )
        .returning(*_COLUMNS)
    )
    return result.first()


async def set_layout(
    conn: AsyncConnection,
    user_id: str,
    dashboard_id: UUID,
    widget_id: UUID,
    box: dict,
    size: str,
) -> None:
    """Places one of the user's active widgets on that dashboard; any other id changes nothing."""
    await conn.execute(
        update(widgets)
        .where(
            widgets.c.id == widget_id,
            widgets.c.user_id == user_id,
            widgets.c.dashboard_id == dashboard_id,
            widgets.c.status == "active",
        )
        .values(layout=box, size=size)
    )


async def overdue_candidates(conn: AsyncConnection) -> list[Row]:
    """Every owner's active widgets that update on a schedule, are not paused and have no update
    queued or running (only what working out when each is due needs, not its data); the service
    decides which of them are due. Leaves out disabled owners."""
    updating = exists().where(
        agent_tasks.c.widget_id == widgets.c.id, agent_tasks.c.status.in_(ACTIVE_TASKS)
    )
    result = await conn.execute(
        select(*_DUE_COLUMNS)
        .join(users, users.c.id == widgets.c.user_id)
        .where(
            widgets.c.status == "active",
            widgets.c.refresh_brief.is_not(None),
            widgets.c.refresh_brief != "",
            func.jsonb_typeof(widgets.c.schedule) == "object",
            widgets.c.schedule_enabled.is_(True),
            users.c.disabled_at.is_(None),
            ~updating,
        )
        .order_by(widgets.c.created_at, widgets.c.id)
    )
    return list(result.all())


async def lock_due_widget(conn: AsyncConnection, widget: Row) -> Row | None:
    """The widget as the sweep listed it, locked until the transaction ends, or None when it has
    changed since: gone, no longer active, without a brief, paused, or run (its `last_run_at` is no
    longer the one its due time was worked out from). The agent is held first (the lock order of
    `tasks.repository.claim_widget_update`)."""
    if not await agents.hold_agent(conn, widget.agent_id):
        return None
    result = await conn.execute(
        select(*_DUE_COLUMNS)
        .where(
            widgets.c.id == widget.id,
            widgets.c.status == "active",
            widgets.c.refresh_brief.is_not(None),
            widgets.c.refresh_brief != "",
            widgets.c.schedule_enabled.is_(True),
            widgets.c.last_run_at.is_not_distinct_from(widget.last_run_at),
        )
        .with_for_update()
    )
    return result.first()

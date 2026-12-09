"""All SQL of the widgets domain. Every query takes the owner's id."""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import Row, cast, delete, false, func, literal, null, select, update
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncConnection

from rca.db.app_tables import agent_tasks, widgets

ACTIVE_TASKS = ("queued", "running")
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


async def update_widget(
    conn: AsyncConnection, user_id: str, widget_id: UUID, changes: dict
) -> Row | None:
    """Changes an active widget in one statement (`size`, `appearance`, `locked`); None when the
    user has no such widget. An `appearance` of None is SQL NULL, the design as picked."""
    values = {
        key: null() if key == "appearance" and value is None else value
        for key, value in changes.items()
    }
    result = await conn.execute(
        update(widgets)
        .where(
            widgets.c.id == widget_id, widgets.c.user_id == user_id, widgets.c.status == "active"
        )
        .values(**values)
        .returning(*_COLUMNS)
    )
    return result.first()


async def delete_widget(conn: AsyncConnection, user_id: str, widget_id: UUID) -> bool:
    """False when the user has no such widget."""
    result = await conn.execute(
        delete(widgets)
        .where(widgets.c.id == widget_id, widgets.c.user_id == user_id)
        .returning(widgets.c.id)
    )
    return result.first() is not None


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
    result = await conn.execute(
        select(widgets.c.id, widgets.c.agent_id)
        .where(
            widgets.c.agent_id == agent_of,
            widgets.c.user_id == user_id,
            widgets.c.status == "active",
        )
        .order_by(widgets.c.id)
        .with_for_update()
    )
    return next((row for row in result if row.id == widget_id), None)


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

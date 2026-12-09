"""All SQL of the tasks domain: the queue of background runs (`agent_tasks`) with its claims, and
the widget and schedule rows a run reads. The queries a user asks take the owner's id; the ones the
dispatcher and the sweeper ask (`queued_ready`, `dead_running_tasks`, ...) look at every owner."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from sqlalchemy import Row, and_, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncConnection

from rca.core.lock import JOBS_DISPATCH_KEY
from rca.db.app_tables import agent_schedules, agent_tasks, users, widgets
from rca.domains.agents import repository as agents
from rca.domains.widgets import repository as widgets_repository

ACTIVE = ("queued", "running")
# A task still queued this long after it was handed to the dispatcher was not taken: send it again
REDISPATCH_AFTER = timedelta(seconds=60)
MAX_DISPATCH_ATTEMPTS = 3

_TASK_COLUMNS = tuple(agent_tasks.c)
_SUMMARY_COLUMNS = (
    agent_tasks.c.id,
    agent_tasks.c.title,
    agent_tasks.c.status,
    agent_tasks.c.result,
    agent_tasks.c.error,
    agent_tasks.c.created_at,
)
# What the panel's run history shows of a task
_RUN_COLUMNS = (
    agent_tasks.c.id,
    agent_tasks.c.source,
    agent_tasks.c.status,
    agent_tasks.c.created_at,
    agent_tasks.c.finished_at,
    agent_tasks.c.used_browser,
    agent_tasks.c.actions_taken,
)
_WIDGET_RUN_COLUMNS = (
    widgets.c.id,
    widgets.c.agent_id,
    widgets.c.title,
    widgets.c.design,
    widgets.c.data,
    widgets.c.refresh_brief,
    widgets.c.private_data,
    widgets.c.private_brief,
)
_SCHEDULE_RUN_COLUMNS = (
    agent_schedules.c.id,
    agent_schedules.c.agent_id,
    agent_schedules.c.title,
    agent_schedules.c.brief,
    agent_schedules.c.use_browser,
    agent_schedules.c.timezone,
    agent_schedules.c.private_brief,
    agent_schedules.c.permissions,
    agent_schedules.c.widget_id,
)


@dataclass(frozen=True)
class Outcome:
    """How a task ended: a `result`, or an `error`."""

    result: str | None = None
    error: str | None = None
    used_browser: bool = False
    actions_taken: Sequence[dict] = ()

    @property
    def status(self) -> str:
        return "failed" if self.error is not None else "succeeded"


@dataclass(frozen=True)
class TaskForRunRow:
    """A task with the rows its run reads; `widget` and `schedule` are None when it has none (or
    the one it had was deleted)."""

    task: Row
    agent: Row
    widget: Row | None
    schedule: Row | None


async def database_now(conn: AsyncConnection) -> datetime:
    """The database clock, which stamps every `dispatched_at` and `finished_at`."""
    return (await conn.execute(select(func.now()))).scalar_one()


async def lock_agent_tasks(conn: AsyncConnection, agent_id: UUID) -> None:
    """Serialises the starts of one agent's tasks until the transaction ends, so counting the
    active ones and adding another can't be raced."""
    await conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:agent))"), {"agent": str(agent_id)}
    )


async def lock_dispatch(conn: AsyncConnection) -> None:
    await conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": JOBS_DISPATCH_KEY})


async def count_active_chat_tasks(conn: AsyncConnection, agent_id: UUID) -> int:
    result = await conn.execute(
        select(func.count())
        .select_from(agent_tasks)
        .where(
            agent_tasks.c.agent_id == agent_id,
            agent_tasks.c.source == "chat",
            agent_tasks.c.status.in_(ACTIVE),
        )
    )
    return result.scalar_one()


async def insert_task(conn: AsyncConnection, values: dict) -> Row:
    result = await conn.execute(agent_tasks.insert().values(**values).returning(*_SUMMARY_COLUMNS))
    return result.one()


async def find_task(conn: AsyncConnection, user_id: str, task_id: UUID) -> Row | None:
    result = await conn.execute(
        select(*_TASK_COLUMNS).where(agent_tasks.c.id == task_id, agent_tasks.c.user_id == user_id)
    )
    return result.first()


async def list_chat_tasks(
    conn: AsyncConnection, user_id: str, agent_id: UUID, limit: int
) -> list[Row]:
    """The agent's latest chat tasks, newest first."""
    result = await conn.execute(
        select(*_SUMMARY_COLUMNS)
        .where(
            agent_tasks.c.user_id == user_id,
            agent_tasks.c.agent_id == agent_id,
            agent_tasks.c.source == "chat",
        )
        .order_by(agent_tasks.c.created_at.desc(), agent_tasks.c.id.desc())
        .limit(limit)
    )
    return list(result.all())


async def latest_run_per(
    conn: AsyncConnection, user_id: str, agent_id: UUID, source: Literal["widget", "schedule"]
) -> dict[UUID, Row]:
    """The agent's latest widget updates by widget (`source="widget"`) or latest scheduled runs by
    schedule (`source="schedule"`)."""
    owner = agent_tasks.c.widget_id if source == "widget" else agent_tasks.c.schedule_id
    result = await conn.execute(
        select(owner.label("owner_id"), *_RUN_COLUMNS)
        .where(
            agent_tasks.c.user_id == user_id,
            agent_tasks.c.agent_id == agent_id,
            agent_tasks.c.source == source,
            owner.is_not(None),
        )
        .ext(distinct_on(owner))
        .order_by(owner, agent_tasks.c.created_at.desc(), agent_tasks.c.id.desc())
    )
    return {row.owner_id: row for row in result}


async def recent_runs(conn: AsyncConnection, user_id: str, agent_id: UUID, limit: int) -> list[Row]:
    """The agent's latest widget updates and scheduled runs, newest first."""
    result = await conn.execute(
        select(*_RUN_COLUMNS, agent_tasks.c.title, agent_tasks.c.result, agent_tasks.c.error)
        .where(
            agent_tasks.c.user_id == user_id,
            agent_tasks.c.agent_id == agent_id,
            agent_tasks.c.source.in_(("widget", "schedule")),
        )
        .order_by(agent_tasks.c.created_at.desc(), agent_tasks.c.id.desc())
        .limit(limit)
    )
    return list(result.all())


async def claim_task(
    conn: AsyncConnection, task_id: UUID, user_id: str | None = None
) -> Row | None:
    """queued -> running in one statement, so of two claims exactly one gets the row. With
    `user_id` only that owner's task is claimed."""
    claim = update(agent_tasks).where(agent_tasks.c.id == task_id, agent_tasks.c.status == "queued")
    if user_id is not None:
        claim = claim.where(agent_tasks.c.user_id == user_id)
    result = await conn.execute(claim.values(status="running").returning(*_TASK_COLUMNS))
    return result.first()


async def finish_task(
    conn: AsyncConnection, task_id: UUID, outcome: Outcome, user_id: str | None = None
) -> Row | None:
    """Ends a task that is still queued or running; None when it already ended (or is not the
    owner's), so only the first outcome counts."""
    finish = update(agent_tasks).where(
        agent_tasks.c.id == task_id, agent_tasks.c.status.in_(ACTIVE)
    )
    if user_id is not None:
        finish = finish.where(agent_tasks.c.user_id == user_id)
    result = await conn.execute(
        finish.values(
            status=outcome.status,
            result=outcome.result,
            error=outcome.error,
            finished_at=func.now(),
            used_browser=outcome.used_browser,
            actions_taken=list(outcome.actions_taken),
        ).returning(*_TASK_COLUMNS)
    )
    return result.first()


async def set_widget_sync_error(
    conn: AsyncConnection, user_id: str, widget_id: UUID, message: str
) -> None:
    await conn.execute(
        update(widgets)
        .where(widgets.c.id == widget_id, widgets.c.user_id == user_id)
        .values(sync_error=message)
    )


async def linked_widget(conn: AsyncConnection, user_id: str, schedule_id: UUID) -> Row | None:
    """The widget a schedule feeds, when it is active and its own updates are not paused."""
    result = await conn.execute(
        select(
            widgets.c.id,
            widgets.c.user_id,
            widgets.c.agent_id,
            widgets.c.title,
            widgets.c.refresh_brief,
        )
        .join(agent_schedules, agent_schedules.c.widget_id == widgets.c.id)
        .where(
            agent_schedules.c.id == schedule_id,
            agent_schedules.c.user_id == user_id,
            widgets.c.user_id == user_id,
            widgets.c.status == "active",
            widgets.c.schedule_enabled.is_(True),
        )
    )
    return result.first()


async def active_run(conn: AsyncConnection, task_id: UUID) -> Row | None:
    """Who owns a task that is still queued or running, what started it and what it feeds:
    `user_id`, `agent_id`, `source`, `widget_id`, `schedule_id` (an unlocked read: the finish uses
    it to take its locks before it touches the task row)."""
    result = await conn.execute(
        select(
            agent_tasks.c.user_id,
            agent_tasks.c.agent_id,
            agent_tasks.c.source,
            agent_tasks.c.widget_id,
            agent_tasks.c.schedule_id,
        ).where(agent_tasks.c.id == task_id, agent_tasks.c.status.in_(ACTIVE))
    )
    return result.first()


async def claim_widget_update(conn: AsyncConnection, widget: Row) -> Row | None:
    """Takes the widget's one update slot: None when the widget is gone or not active, has no
    update task, or one is already queued or running (the partial unique index). `widget` needs
    `id`, `user_id` and `agent_id`.

    The one lock order of every path that queues a widget's update (Update now, the overdue
    sweep, a schedule's finish): the agent (`FOR KEY SHARE`), then the widget row (`FOR UPDATE`),
    and only then the task. A finish that queues an update or marks a widget as failed takes the
    first two before it touches its own task row (`service._hold_what_the_finish_queues`).
    Inserting the task first and touching the widget after deadlocks with a claimer that already
    holds the widget and waits for the task's unique-index entry. The task is made from the locked
    row, so it names what the widget says now."""
    if not await agents.hold_agent(conn, widget.agent_id):
        return None
    current = await widgets_repository.lock_widget(conn, widget.user_id, widget.id)
    if current is None or not current.refresh_brief:
        return None
    result = await conn.execute(
        insert(agent_tasks)
        .values(
            agent_id=current.agent_id,
            user_id=current.user_id,
            title=f"Update: {current.title}",
            prompt=current.refresh_brief,
            source="widget",
            widget_id=widget.id,
        )
        .on_conflict_do_nothing()
        .returning(*_TASK_COLUMNS)
    )
    task = result.first()
    if task is not None:
        await conn.execute(
            update(widgets).where(widgets.c.id == widget.id).values(last_run_at=func.now())
        )
    return task


async def claim_schedule_run(conn: AsyncConnection, schedule: Row) -> Row | None:
    """Takes the schedule's one run slot: None when a run is already queued or running.
    `schedule` needs `id`, `user_id`, `agent_id`, `title` and `brief`."""
    result = await conn.execute(
        insert(agent_tasks)
        .values(
            agent_id=schedule.agent_id,
            user_id=schedule.user_id,
            title=schedule.title,
            prompt=schedule.brief,
            source="schedule",
            schedule_id=schedule.id,
        )
        .on_conflict_do_nothing()
        .returning(*_TASK_COLUMNS)
    )
    task = result.first()
    if task is not None:
        await conn.execute(
            update(agent_schedules)
            .where(agent_schedules.c.id == schedule.id)
            .values(due_since=func.now())
        )
    return task


async def task_for_run(conn: AsyncConnection, task_id: UUID) -> TaskForRunRow | None:
    """The task and what its run reads, all of the task's owner."""
    task = (await conn.execute(select(*_TASK_COLUMNS).where(agent_tasks.c.id == task_id))).first()
    if task is None:
        return None
    agent = await agents.find_agent(conn, task.user_id, task.agent_id)
    if agent is None:
        return None
    widget = schedule = None
    if task.widget_id is not None:
        widget = (
            await conn.execute(
                select(*_WIDGET_RUN_COLUMNS).where(
                    widgets.c.id == task.widget_id, widgets.c.user_id == task.user_id
                )
            )
        ).first()
    if task.schedule_id is not None:
        schedule = (
            await conn.execute(
                select(*_SCHEDULE_RUN_COLUMNS).where(
                    agent_schedules.c.id == task.schedule_id,
                    agent_schedules.c.user_id == task.user_id,
                )
            )
        ).first()
    return TaskForRunRow(task=task, agent=agent, widget=widget, schedule=schedule)


async def dead_running_tasks(conn: AsyncConnection, cutoff: datetime) -> list[Row]:
    """Running tasks whose last dispatch (or creation, if they never had one) is before `cutoff`:
    nothing is left that would report back from them."""
    result = await conn.execute(
        select(agent_tasks.c.id, agent_tasks.c.source)
        .where(
            agent_tasks.c.status == "running",
            func.coalesce(agent_tasks.c.dispatched_at, agent_tasks.c.created_at) < cutoff,
        )
        .order_by(agent_tasks.c.created_at, agent_tasks.c.id)
    )
    return list(result.all())


async def count_occupied_slots(conn: AsyncConnection, now: datetime) -> int:
    """The runs that hold a concurrency slot: the running ones, and the queued ones sent less than
    `REDISPATCH_AFTER` ago (the web app has not claimed them yet, but has them)."""
    result = await conn.execute(
        select(func.count())
        .select_from(agent_tasks)
        .where(
            or_(
                agent_tasks.c.status == "running",
                and_(
                    agent_tasks.c.status == "queued",
                    agent_tasks.c.dispatched_at >= now - REDISPATCH_AFTER,
                ),
            )
        )
    )
    return result.scalar_one()


async def queued_for_disabled_owners(conn: AsyncConnection) -> list[Row]:
    result = await conn.execute(
        select(agent_tasks.c.id)
        .join(users, users.c.id == agent_tasks.c.user_id)
        .where(agent_tasks.c.status == "queued", users.c.disabled_at.is_not(None))
        .order_by(agent_tasks.c.created_at, agent_tasks.c.id)
    )
    return list(result.all())


async def exhausted_queued(conn: AsyncConnection, now: datetime) -> list[Row]:
    """Queued tasks that were sent the most times and, `REDISPATCH_AFTER` after the last one,
    still are not taken."""
    result = await conn.execute(
        select(agent_tasks.c.id)
        .where(
            agent_tasks.c.status == "queued",
            agent_tasks.c.dispatch_attempts >= MAX_DISPATCH_ATTEMPTS,
            agent_tasks.c.dispatched_at < now - REDISPATCH_AFTER,
        )
        .order_by(agent_tasks.c.created_at, agent_tasks.c.id)
    )
    return list(result.all())


async def queued_ready(conn: AsyncConnection, now: datetime, limit: int) -> list[Row]:
    """Oldest first: queued tasks of active users that were never sent, or were sent
    `REDISPATCH_AFTER` ago and have attempts left."""
    result = await conn.execute(
        select(agent_tasks.c.id)
        .join(users, users.c.id == agent_tasks.c.user_id)
        .where(
            agent_tasks.c.status == "queued",
            users.c.disabled_at.is_(None),
            agent_tasks.c.dispatch_attempts < MAX_DISPATCH_ATTEMPTS,
            or_(
                agent_tasks.c.dispatched_at.is_(None),
                agent_tasks.c.dispatched_at < now - REDISPATCH_AFTER,
            ),
        )
        .order_by(agent_tasks.c.created_at, agent_tasks.c.id)
        .limit(limit)
    )
    return list(result.all())


async def mark_dispatched(
    conn: AsyncConnection, task_id: UUID, now: datetime | None = None
) -> Row | None:
    """Notes one more attempt to send a task that is still queued, at `now` (the database
    clock by default); returns what the run token needs."""
    result = await conn.execute(
        update(agent_tasks)
        .where(and_(agent_tasks.c.id == task_id, agent_tasks.c.status == "queued"))
        .values(
            dispatched_at=func.now() if now is None else now,
            dispatch_attempts=agent_tasks.c.dispatch_attempts + 1,
        )
        .returning(
            agent_tasks.c.id,
            agent_tasks.c.user_id,
            agent_tasks.c.agent_id,
            agent_tasks.c.dispatch_attempts,
        )
    )
    return result.first()

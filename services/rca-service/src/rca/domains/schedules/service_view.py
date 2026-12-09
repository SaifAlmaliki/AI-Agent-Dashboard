"""What the panel's Scheduling section shows: the widgets' update schedules, the scheduled tasks
and the history of both. A pure read: what is due is started by the worker, never by looking."""

from collections.abc import Mapping
from datetime import datetime
from uuid import UUID

from sqlalchemy import Row
from sqlalchemy.ext.asyncio import AsyncEngine

from rca.core.auth import Principal
from rca.domains.agents.service import owned_agent
from rca.domains.schedules import repository, service
from rca.domains.schedules.schemas import (
    LastRun,
    ScheduleOut,
    ScheduleRunView,
    SchedulingView,
    TaskScheduleView,
    WidgetScheduleView,
)
from rca.domains.tasks import repository as tasks
from rca.domains.widgets import service as widgets

ACTIVE_TASKS = ("queued", "running")


def task_duration(start: datetime, end: datetime) -> str:
    """How long a run took, as the panel shows it: `45s`, `3m 07s`."""
    seconds = max(0, int((end - start).total_seconds() + 0.5))
    return f"{seconds}s" if seconds < 60 else f"{seconds // 60}m {seconds % 60:02d}s"


def _last_run(task: Row | None) -> LastRun | None:
    if task is None:
        return None
    return LastRun(status=task.status, at=task.finished_at or task.created_at)


def _running(task: Row | None) -> bool:
    return task is not None and task.status in ACTIVE_TASKS


def _task_view(
    schedule: ScheduleOut, titles: Mapping[UUID, str], latest: Row | None, now: datetime
) -> TaskScheduleView:
    return TaskScheduleView(
        id=schedule.id,
        title=schedule.title,
        brief=schedule.brief,
        rule=schedule.rule,
        timezone=schedule.timezone,
        enabled=schedule.enabled,
        finished=schedule.status == "finished",
        use_browser=schedule.use_browser,
        permissions=schedule.permissions,
        widget_id=schedule.widget_id,
        widget_title=None if schedule.widget_id is None else titles.get(schedule.widget_id),
        next_run_at=service.next_run(schedule, now),
        last_run=_last_run(latest),
        running=_running(latest),
    )


def _run_view(row: Row) -> ScheduleRunView:
    return ScheduleRunView(
        id=row.id,
        title=row.title,
        kind="widget" if row.source == "widget" else "task",
        status=row.status,
        result=row.result,
        error=row.error,
        created_at=row.created_at,
        duration=None
        if row.finished_at is None
        else task_duration(row.created_at, row.finished_at),
        used_browser=row.used_browser,
        actions_taken=row.actions_taken,
    )


async def scheduling_view(
    engine: AsyncEngine, principal: Principal, agent_id: str, run_limit: int
) -> SchedulingView:
    """The agent's schedules and the latest `run_limit` runs (`has_more_runs` says there are
    more). Foreign and malformed agent ids find nothing, like everywhere."""
    async with engine.connect() as conn:
        agent = await owned_agent(conn, principal, agent_id)
        rows = await repository.list_schedules(conn, principal.sub, agent.id, repository.CONFIRMED)
        by_widget = await tasks.latest_run_per(conn, principal.sub, agent.id, "widget")
        by_schedule = await tasks.latest_run_per(conn, principal.sub, agent.id, "schedule")
        runs = await tasks.recent_runs(conn, principal.sub, agent.id, run_limit + 1)
    now = service.utc_now()  # the one "now" of this answer, for the widgets and the tasks
    records = await widgets.list_widgets(engine, principal.sub, str(agent.id), None, now)
    titles = {record.id: record.title for record in records}
    return SchedulingView(
        widgets=[
            WidgetScheduleView(
                id=record.id,
                title=record.title,
                rule=record.schedule,
                timezone=record.timezone,
                enabled=record.schedule_enabled,
                next_run_at=record.next_run_at,
                last_run=_last_run(by_widget.get(record.id)),
                running=_running(by_widget.get(record.id)),
            )
            for record in records
            if record.schedule is not None
        ],
        tasks=[
            _task_view(schedule, titles, by_schedule.get(schedule.id), now)
            for schedule in service.read_schedules(rows)
        ],
        runs=[_run_view(row) for row in runs[:run_limit]],
        has_more_runs=len(runs) > run_limit,
    )

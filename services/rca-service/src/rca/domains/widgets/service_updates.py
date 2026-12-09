"""Keeping a widget current: the data an update run (or the chat) writes, the user's changes to when
it updates, and "Update now"."""

from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncEngine

from rca.api.deps import Runtime, get_engine
from rca.core.auth import Principal
from rca.core.errors import NotFound, Validation
from rca.domains.schedules.rule import normalize_rule
from rca.domains.tasks import repository as tasks
from rca.domains.tasks.service import kick_jobs
from rca.domains.widgets import repository
from rca.domains.widgets.schemas import PatchScheduleIn, ScheduleChanged, WriteDataIn
from rca.domains.widgets.schemas_data import stored_json
from rca.domains.widgets.service import (
    MISSING_WIDGET,
    parse_widget_id,
    read_rule,
    record_or_missing,
    schedule_problem,
)

# A chart keeps this many of its latest points when new ones are appended
MAX_SERIES_POINTS = 60

NO_SCHEDULE = "This widget has no update task to schedule."
NO_UPDATE_TASK = "This widget has no update task."


def _appended(current: object, data: dict) -> dict:
    """`data` with its series' points added to the chart's history: the ones already there whose
    labels aren't in the new points, then the new ones, the latest `MAX_SERIES_POINTS`."""
    series = data.get("series")
    before = current.get("series") if isinstance(current, dict) else None
    if not isinstance(series, dict) or not isinstance(before, dict):
        return data
    if not isinstance(before.get("points"), list):
        return data
    labels = [point["label"] for point in series["points"]]
    kept = [
        point
        for point in before["points"]
        if not (isinstance(point, dict) and point.get("label") in labels)
    ]
    points = [*kept, *series["points"]][-MAX_SERIES_POINTS:]
    return {**data, "series": {**series, "points": points}}


async def write_data(
    engine: AsyncEngine, principal: Principal, widget_id: str, body: WriteDataIn
) -> None:
    """Puts new data on an active widget (the design stays as picked) and clears its sync error.
    The widget is locked while the history is read and written, so two appends made at once both
    land. A background run may write only to a widget of its own agent."""
    found = parse_widget_id(widget_id)
    async with engine.begin() as conn:
        row = await repository.lock_widget(conn, principal.sub, found)
        if row is None or (principal.kind == "run" and principal.agent_id != str(row.agent_id)):
            raise NotFound(MISSING_WIDGET)
        data = stored_json(body.data)
        if body.append_series:
            data = _appended(row.data, data)
        await repository.update_widget(
            conn,
            principal.sub,
            found,
            {
                "data": data,
                "private_data": body.is_private,
                "data_updated_at": func.now(),
                "sync_error": None,
            },
        )


async def change_schedule(
    engine: AsyncEngine, user_id: str, widget_id: str, body: PatchScheduleIn
) -> ScheduleChanged:
    """Changes when a widget updates, or pauses or resumes its updates. The next update counts
    from now, so resuming doesn't fire one at once."""
    found = parse_widget_id(widget_id)
    async with engine.begin() as conn:
        row = await repository.lock_widget(conn, user_id, found)
        if row is None:
            raise NotFound(MISSING_WIDGET)
        current = read_rule(row.schedule)
        if not row.refresh_brief or current is None:
            raise Validation(NO_SCHEDULE, code="no_update_task")
        rule = current if body.rule is None else normalize_rule(body.rule)
        timezone = row.timezone if body.timezone is None else body.timezone
        if problem := schedule_problem(rule, timezone, str(found)):
            raise Validation(problem, code="bad_schedule")
        enabled = row.schedule_enabled if body.enabled is None else body.enabled
        moved = rule != current or timezone != row.timezone
        changes = {
            "schedule": rule.model_dump(mode="json", by_alias=True),
            "timezone": timezone,
            "schedule_enabled": enabled,
        }
        if moved or (enabled and not row.schedule_enabled):
            changes["last_run_at"] = func.now()
        changed = await repository.update_widget(conn, user_id, found, changes)
        if changed is None:
            raise NotFound(MISSING_WIDGET)
        refreshing = await repository.refreshing_ids(conn, [found])
        return ScheduleChanged(
            widget=record_or_missing(changed, found in refreshing),
            moved=moved,
            enabled_changed=enabled != row.schedule_enabled,
        )


async def refresh_widget(runtime: Runtime, user_id: str, widget_id: str) -> bool:
    """The Update now button: queues an update for rca-jobs to hand to the web app. False when
    one is already queued or running (a widget has one at a time)."""
    found = parse_widget_id(widget_id)
    async with get_engine(runtime).begin() as conn:
        row = await repository.find_widget(conn, user_id, found)
        if row is None or row.status != "active":
            raise NotFound(MISSING_WIDGET)
        if not row.refresh_brief:
            raise Validation(NO_UPDATE_TASK, code="no_update_task")
        queued = await tasks.claim_widget_update(conn, row) is not None
    if queued:
        kick_jobs(runtime)
    return queued

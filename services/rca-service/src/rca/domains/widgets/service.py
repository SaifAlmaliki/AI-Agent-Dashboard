"""A user's widgets: reading them, the user's own changes (size, restyling, lock, place), copying
and deleting, and the sweep that queues the updates that came due. Proposals and picks are in
`service_proposals`, the agent's data, schedule changes and "Update now" in `service_updates`."""

from datetime import UTC, datetime
from uuid import UUID

import structlog
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import Row
from sqlalchemy.ext.asyncio import AsyncEngine

from rca.core.auth import Principal
from rca.core.errors import LimitReached, NotFound
from rca.core.ids import parse_uuid
from rca.core.sweep import Reported, claim_each
from rca.domains.agents import repository as agents
from rca.domains.dashboards import repository as dashboards
from rca.domains.dashboards.service import MISSING_DASHBOARD
from rca.domains.schedules.rule import next_run_after, rule_problem
from rca.domains.schedules.schemas import ScheduleRule
from rca.domains.tasks import repository as tasks
from rca.domains.widgets import repository
from rca.domains.widgets.layout import WidgetBox, clamp_box, read_box, size_for_box
from rca.domains.widgets.schemas import (
    LayoutItem,
    PatchWidgetIn,
    WidgetDetail,
    WidgetRecord,
)
from rca.domains.widgets.schemas_data import WidgetAppearance, WidgetData, WidgetDesign

MAX_WIDGETS_PER_AGENT = 24

MISSING_WIDGET = "This widget no longer exists."
LIMIT_REACHED = "This agent already has as many widgets as it can keep. Delete one first."
NEEDS_REPEAT = "A widget's updates need to repeat."

log = structlog.get_logger()
_UNREADABLE = Reported()
_rule = TypeAdapter(ScheduleRule)


def utc_now() -> datetime:
    """The "now" of a widget's next run; tests replace it so they never depend on the wall clock."""
    return datetime.now(UTC)


def read_rule(raw: object) -> ScheduleRule | None:
    """What a `schedule` column holds, read leniently: a value that isn't a rule is no schedule."""
    if raw is None:
        return None
    try:
        return _rule.validate_python(raw)
    except ValidationError:
        return None


def schedule_problem(rule: ScheduleRule, timezone: str, seed: str) -> str | None:
    """What is wrong with a widget's update schedule, in words for the user. A one-time update
    would leave a card that silently stops."""
    if rule.kind == "once":
        return NEEDS_REPEAT
    return rule_problem(rule, timezone, seed, utc_now())


def _next_run(row: Row, rule: ScheduleRule | None, now: datetime) -> datetime | None:
    """When the widget next updates: it needs an update task and a schedule that isn't paused."""
    if rule is None or not row.schedule_enabled:
        return None
    try:
        return next_run_after(rule, row.timezone, str(row.id), now)
    except ValueError:  # a timezone the server doesn't know
        return None


def _record(row: Row, refreshing: bool, now: datetime) -> WidgetRecord:
    rule = read_rule(row.schedule) if row.refresh_brief else None
    return WidgetRecord(
        id=row.id,
        agent_id=row.agent_id,
        title=row.title,
        subtitle=row.subtitle,
        design=WidgetDesign.model_validate(row.design),
        data=WidgetData.model_validate(row.data),
        size=row.size,
        layout=read_box(row.layout),
        appearance=WidgetAppearance.read(row.appearance),
        locked=row.locked,
        schedule=rule,
        schedule_enabled=row.schedule_enabled,
        timezone=row.timezone,
        data_updated_at=row.data_updated_at,
        sync_error=row.sync_error,
        refreshing=refreshing,
        next_run_at=_next_run(row, rule, now),
    )


def _detail(row: Row) -> WidgetDetail:
    return WidgetDetail(
        id=row.id,
        agent_id=row.agent_id,
        dashboard_id=row.dashboard_id,
        status=row.status,
        edits_widget_id=row.edits_widget_id,
        edit_fields=row.edit_fields,
        title=row.title,
        subtitle=row.subtitle,
        data=WidgetData.model_validate(row.data),
        proposed_designs=[WidgetDesign.model_validate(d) for d in row.proposed_designs],
        chosen_design=row.chosen_design,
        design=None if row.design is None else WidgetDesign.model_validate(row.design),
        size=row.size,
        layout=read_box(row.layout),
        appearance=WidgetAppearance.read(row.appearance),
        locked=row.locked,
        schedule=read_rule(row.schedule),
        schedule_enabled=row.schedule_enabled,
        refresh_brief=row.refresh_brief,
        timezone=row.timezone,
        private_brief=row.private_brief,
        private_data=row.private_data,
        data_updated_at=row.data_updated_at,
        last_run_at=row.last_run_at,
        sync_error=row.sync_error,
        created_at=row.created_at,
    )


def _log_unreadable(row: Row, exc: ValidationError) -> None:
    log.error("widget_unreadable", widget_id=str(row.id), error=str(exc))


def _unreadable(row: Row, exc: ValidationError) -> NotFound:
    """A stored row that can't be read is as good as missing: logged, and answered like a widget
    that is gone."""
    _log_unreadable(row, exc)
    return NotFound(MISSING_WIDGET)


def record_or_missing(row: Row, refreshing: bool) -> WidgetRecord:
    try:
        return _record(row, refreshing, utc_now())
    except ValidationError as exc:
        raise _unreadable(row, exc) from exc


def parse_widget_id(value: str) -> UUID:
    found = parse_uuid(value)
    if found is None:
        raise NotFound(MISSING_WIDGET)
    return found


async def list_widgets(
    engine: AsyncEngine,
    user_id: str,
    agent_id: str | None,
    dashboard_id: str | None,
    now: datetime | None = None,
) -> list[WidgetRecord]:
    """The user's active widgets, newest first, from one agent and/or on one dashboard (all of
    them with neither). An id that can't be one finds nothing. A widget whose stored data can't
    be read is left out and logged, so one bad row doesn't hide the rest. `now` is the moment the
    next runs are counted from (the caller's, when it builds a view of its own around them)."""
    agent = None if agent_id is None else parse_uuid(agent_id)
    dashboard = None if dashboard_id is None else parse_uuid(dashboard_id)
    if (agent_id is not None and agent is None) or (dashboard_id is not None and dashboard is None):
        return []
    async with engine.connect() as conn:
        rows = await repository.list_widgets(conn, user_id, agent, dashboard)
        refreshing = await repository.refreshing_ids(conn, [row.id for row in rows])
    now = utc_now() if now is None else now
    records = []
    for row in rows:
        try:
            records.append(_record(row, row.id in refreshing, now))
        except ValidationError as exc:
            _log_unreadable(row, exc)
    return records


async def get_widget(engine: AsyncEngine, principal: Principal, widget_id: str) -> WidgetDetail:
    """The owner's widget, or a background run's widget of its own agent."""
    found = parse_widget_id(widget_id)
    async with engine.connect() as conn:
        row = await repository.find_widget(conn, principal.sub, found)
    if row is None or (principal.kind == "run" and principal.agent_id != str(row.agent_id)):
        raise NotFound(MISSING_WIDGET)
    try:
        return _detail(row)
    except ValidationError as exc:
        raise _unreadable(row, exc) from exc


async def update_widget(
    engine: AsyncEngine, user_id: str, widget_id: str, body: PatchWidgetIn
) -> WidgetRecord:
    """Saves the size, the restyling (null: back to the design as picked) and the lock in one
    statement. The appearance is stored with every default filled in, as the zod-parsed object
    always was."""
    found = parse_widget_id(widget_id)
    changes: dict = {}
    if body.size is not None:
        changes["size"] = body.size
    if "appearance" in body.model_fields_set:
        appearance = body.appearance
        changes["appearance"] = (
            None if appearance is None else appearance.model_dump(mode="json", by_alias=True)
        )
    if body.locked is not None:
        changes["locked"] = body.locked
    async with engine.begin() as conn:
        row = await repository.update_widget(conn, user_id, found, changes)
        if row is None:
            raise NotFound(MISSING_WIDGET)
        refreshing = await repository.refreshing_ids(conn, [row.id])
        # built before the commit: a row that can't be read rolls the change back
        return record_or_missing(row, row.id in refreshing)


async def delete_widget(engine: AsyncEngine, user_id: str, widget_id: str) -> None:
    found = parse_widget_id(widget_id)
    async with engine.begin() as conn:
        if not await repository.delete_widget(conn, user_id, found):
            raise NotFound(MISSING_WIDGET)


async def duplicate_widget(
    engine: AsyncEngine, user_id: str, widget_id: str, box: WidgetBox | None
) -> WidgetRecord:
    """Copies a widget onto the same dashboard, into `box` or the original's size. The copy counts
    toward the agent's cap: the agent's widgets are locked while they are counted, so two copies
    made at once can't both take the last place."""
    found = parse_widget_id(widget_id)
    async with engine.begin() as conn:
        # the agent before its widgets, the order an agent delete takes them in
        original = await repository.find_widget(conn, user_id, found)
        if original is None or not await agents.hold_agent(conn, original.agent_id):
            raise NotFound(MISSING_WIDGET)
        source = await repository.lock_agent_widgets(conn, user_id, found)
        if source is None:
            raise NotFound(MISSING_WIDGET)
        if await repository.count_active(conn, user_id, source.agent_id) >= MAX_WIDGETS_PER_AGENT:
            raise LimitReached(LIMIT_REACHED)
        row = await repository.copy_widget(
            conn,
            user_id,
            found,
            layout=None if box is None else box.model_dump(),
            size=None if box is None else size_for_box(box.w, box.h),
        )
        if row is None:
            raise NotFound(MISSING_WIDGET)
        return record_or_missing(row, False)


async def save_layout(
    engine: AsyncEngine, user_id: str, dashboard_id: str, items: list[LayoutItem]
) -> None:
    """Saves where widgets sit after a drag, a resize or a change of size, all or none. Each box
    also sets the size the widget's forms draw at. Only the user's active widgets on this
    dashboard change; any other id is ignored."""
    found = parse_uuid(dashboard_id)
    if found is None:
        raise NotFound(MISSING_DASHBOARD)
    async with engine.begin() as conn:
        if not await dashboards.dashboard_exists(conn, user_id, found):
            raise NotFound(MISSING_DASHBOARD)
        # In id order, the order `lock_agent_widgets` locks in, so the two can't deadlock. The sort
        # is stable: an id sent twice keeps its last box.
        for item in sorted(items, key=lambda item: item.id):
            box = clamp_box(item.box)
            await repository.set_layout(
                conn, user_id, found, item.id, box.model_dump(), size_for_box(box.w, box.h)
            )


async def claim_overdue_widgets(engine: AsyncEngine, now: datetime) -> int:
    """Queues an update for every widget whose next run (counted from its last one, or from its
    creation) has passed `now`, and returns how many were queued. A widget with an update already
    queued or running is skipped, and so is one that can't be read: a rule or timezone the engine
    can't work with is logged once and left, and never stops the others. Each is claimed in a
    transaction of its own."""
    async with engine.connect() as conn:
        candidates = await repository.overdue_candidates(conn)

    async def claim(row: Row) -> bool:
        rule = read_rule(row.schedule)
        if rule is None:  # the listing only has objects, so this is a rule the engine can't read
            raise ValueError("The stored schedule can't be read")
        due = next_run_after(rule, row.timezone, str(row.id), row.last_run_at or row.created_at)
        # Due exactly at `now` is not yet here, while the schedules' sweep says it is
        # (`due > now` is not due): deliberate parity with what the old TS did for each, and
        # harmless with a 15-second poll. Don't change only one of the two.
        if due is None or now <= due:
            return False
        async with engine.begin() as conn:
            # what was listed may have been paused, run or deleted since: the locked row decides
            current = await repository.lock_due_widget(conn, row)
            return (
                current is not None and await tasks.claim_widget_update(conn, current) is not None
            )

    return await claim_each(candidates, claim, event="widget_overdue_failed", reported=_UNREADABLE)

"""The user's scheduled tasks: the proposals on chat cards, what confirming one does, and changing,
pausing and deleting a confirmed one. When a schedule comes due is `rule.py`; the panel's view is
`service_view.py`.

Whatever writes here takes its locks in the order set out in `repository.py`: agent, linked
widget, schedule rows, then the tasks a delete clears."""

from datetime import UTC, datetime
from uuid import UUID

import structlog
from pydantic import ValidationError
from sqlalchemy import Row, func
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from rca.core.auth import Principal
from rca.core.errors import Conflict, LimitReached, NotFound, Validation
from rca.core.ids import parse_uuid
from rca.domains.agents import repository as agents
from rca.domains.agents.service import owned_agent
from rca.domains.schedules import repository
from rca.domains.schedules.rule import next_run_after, normalize_rule, rule_problem
from rca.domains.schedules.schemas import (
    NO_PERMISSIONS,
    AnswerIn,
    ConfirmScheduleOut,
    DeclineScheduleOut,
    PatchScheduleIn,
    PauseIn,
    ProposeScheduleIn,
    RunPermissions,
    ScheduleEdits,
    ScheduleOut,
    ScheduleRule,
)
from rca.domains.widgets import repository as widgets

MAX_SCHEDULES_PER_AGENT = 20

MISSING_SCHEDULE = "This schedule no longer exists."
EXPIRED = "This schedule expired. Ask the agent to set it up again."
TURNED_DOWN = "You turned this schedule down."
ALREADY_CONFIRMED = "You've already confirmed this schedule."
FULL_AGENT = "This agent has the most scheduled tasks it can have. Delete one first."
MISSING_WIDGET = "That widget no longer exists."
MISSING_REPLACED = "That schedule doesn't exist."
FINISHED = "This schedule has finished. Edit it to give it a new time."
TIME_PASSED = "Its time passed while it was paused. Edit it to pick a new one."
NOT_OFFERED = "That action wasn't part of this schedule. Ask the agent to add it."
FILL_IN = "Fill in where each action should go."

log = structlog.get_logger()


def utc_now() -> datetime:
    """The "now" of a schedule's due times; tests replace it so they don't use the wall clock."""
    return datetime.now(UTC)


def narrow_permissions(offered: RunPermissions, sent: RunPermissions) -> RunPermissions | str:
    """What the form can do to what the agent offered: keep, switch off or fill in, never add. A
    new action goes through the agent again, which also checks that the action exists and its app
    is connected. A refusal comes back as the words for the user."""
    actions = []
    for asked in sent.actions:
        allowed = next((item for item in offered.actions if item.action == asked.action), None)
        if allowed is None:
            return NOT_OFFERED
        fixed = []
        for field in allowed.fixed:
            given = next((item for item in asked.fixed if item.name == field.name), None)
            value = field.value if given is None else given.value.strip()
            if not value:
                return FILL_IN
            fixed.append({"name": field.name, "value": value})
        actions.append({"action": allowed.action, "fixed": fixed})
    browser = ((sent.browser or "").strip() or None) if offered.browser else None
    return RunPermissions.model_validate({"actions": actions, "browser": browser})


def _stored_permissions(permissions: RunPermissions, use_browser: bool) -> dict:
    """The browser sentence is dropped for a task that doesn't use the browser."""
    kept = permissions if use_browser else permissions.model_copy(update={"browser": None})
    return kept.model_dump(mode="json", by_alias=True)


def _dump_rule(rule: ScheduleRule) -> dict:
    return rule.model_dump(mode="json", by_alias=True)


def read_schedule(row: Row) -> ScheduleOut:
    """A stored row that can't be read is as good as missing: logged, and answered like a
    schedule that is gone."""
    try:
        return ScheduleOut.model_validate(row)
    except ValidationError as exc:
        log.error("schedule_unreadable", schedule_id=str(row.id), error=str(exc))
        raise NotFound(MISSING_SCHEDULE) from exc


def read_schedules(rows: list[Row]) -> list[ScheduleOut]:
    """The readable ones: one bad row doesn't hide the rest."""
    found = []
    for row in rows:
        try:
            found.append(read_schedule(row))
        except NotFound:
            continue
    return found


def upcoming(schedule: ScheduleOut, now: datetime) -> datetime | None:
    """When the schedule next comes due, paused or not. A timezone the server doesn't know gives
    no run."""
    try:
        return next_run_after(schedule.rule, schedule.timezone, str(schedule.id), now)
    except ValueError:
        return None


def next_run(schedule: ScheduleOut, now: datetime) -> datetime | None:
    """When an active, unpaused schedule next runs."""
    return upcoming(schedule, now) if schedule.status == "active" and schedule.enabled else None


def parse_schedule_id(value: str, message: str = MISSING_SCHEDULE) -> UUID:
    found = parse_uuid(value)
    if found is None:
        raise NotFound(message)
    return found


def _rule_problem(rule: ScheduleRule, timezone: str, seed: str) -> None:
    if problem := rule_problem(rule, timezone, seed, utc_now()):
        raise Validation(problem, code="bad_schedule")


async def _hold_widget(
    conn: AsyncConnection, user_id: str, agent_id: UUID, widget_id: UUID | None
) -> None:
    """The widget a task feeds must be an active one of the same agent, and stays so until the
    transaction ends."""
    if widget_id is not None and not await widgets.hold_widget(conn, user_id, widget_id, agent_id):
        raise Validation(MISSING_WIDGET, code="no_widget")


async def propose_schedule(
    engine: AsyncEngine, principal: Principal, agent_id: str, body: ProposeScheduleIn
) -> UUID:
    """Saves a schedule for the user to confirm. Needs room for one (checked again when it is
    confirmed) unless it replaces another, and a widget that is an active one of the agent.
    The agent's proposals nobody answered within a week go first."""
    rule = normalize_rule(body.rule)
    _rule_problem(rule, body.timezone, "")
    async with engine.begin() as conn:
        agent = await owned_agent(conn, principal, agent_id)
        await repository.delete_stale_proposals(conn, principal.sub, agent.id)
        if body.replaces_schedule_id is None:
            if (
                await repository.count_active(conn, principal.sub, agent.id)
                >= MAX_SCHEDULES_PER_AGENT
            ):
                raise LimitReached(FULL_AGENT)
        else:
            replaced = await repository.find_schedule(
                conn, principal.sub, body.replaces_schedule_id
            )
            if replaced is None or replaced.agent_id != agent.id:
                raise NotFound(MISSING_REPLACED)
        await _hold_widget(conn, principal.sub, agent.id, body.widget_id)
        return await repository.insert_proposal(
            conn,
            {
                "user_id": principal.sub,
                "agent_id": agent.id,
                "title": body.title,
                "brief": body.brief,
                "rule": _dump_rule(rule),
                "timezone": body.timezone,
                "use_browser": body.use_browser,
                "private_brief": body.is_private,
                "permissions": (body.permissions or NO_PERMISSIONS).model_dump(
                    mode="json", by_alias=True
                ),
                "widget_id": body.widget_id,
                "replaces_schedule_id": body.replaces_schedule_id,
            },
        )


async def get_schedule(engine: AsyncEngine, user_id: str, schedule_id: str) -> ScheduleOut:
    """The user's schedule in any status."""
    found = parse_schedule_id(schedule_id)
    async with engine.connect() as conn:
        row = await repository.find_schedule(conn, user_id, found)
    if row is None:
        raise NotFound(MISSING_SCHEDULE)
    return read_schedule(row)


async def list_active(
    engine: AsyncEngine, principal: Principal, agent_id: str
) -> list[ScheduleOut]:
    """The agent's active schedules (paused ones too), newest first."""
    async with engine.connect() as conn:
        agent = await owned_agent(conn, principal, agent_id)
        rows = await repository.list_schedules(conn, principal.sub, agent.id, ("active",))
    return read_schedules(rows)


async def answer(
    engine: AsyncEngine, user_id: str, schedule_id: str, body: AnswerIn
) -> ConfirmScheduleOut | DeclineScheduleOut:
    """The user answered a schedule card. Confirming is the only thing that creates a schedule."""
    found = parse_schedule_id(schedule_id, EXPIRED)
    if body.answer == "decline":
        return await _decline(engine, user_id, found)
    return await _confirm(engine, user_id, found, body.schedule)


async def _decline(engine: AsyncEngine, user_id: str, found: UUID) -> DeclineScheduleOut:
    """Turning down a card that was answered already changes nothing."""
    async with engine.begin() as conn:
        if await repository.find_schedule(conn, user_id, found) is None:
            raise NotFound(EXPIRED)
        await repository.decline_proposal(conn, user_id, found)
    return DeclineScheduleOut(declined=True)


async def _confirm(
    engine: AsyncEngine, user_id: str, found: UUID, edits: ScheduleEdits
) -> ConfirmScheduleOut:
    """Takes the proposal (`proposed` to `active`) and removes the schedule it replaces, all or
    none. Of two confirms of one proposal (a double click, a second tab) exactly one wins and the
    other is 409, even when the agent is full: the proposal is taken before the count (which then
    includes it), and the agent's active schedules are locked meanwhile, so two confirms made at
    once can't both take the last place. The brief's privacy was set when it was proposed and
    stays."""
    rule = normalize_rule(edits.rule)
    async with engine.begin() as conn:
        proposal = await repository.find_schedule(conn, user_id, found)
        if proposal is None:
            raise NotFound(EXPIRED)
        if proposal.status != "proposed":
            raise _answered(proposal)
        _rule_problem(rule, edits.timezone, str(found))
        if not await agents.hold_agent(conn, proposal.agent_id):
            raise NotFound(EXPIRED)
        await _hold_widget(conn, user_id, proposal.agent_id, edits.widget_id)
        await repository.lock_active(conn, user_id, proposal.agent_id)
        permissions = narrow_permissions(_offered(proposal), edits.permissions)
        if isinstance(permissions, str):
            raise Validation(permissions, code="bad_permissions")
        row = await repository.claim_proposal(
            conn,
            user_id,
            found,
            {
                **_edited(edits, rule, permissions),
                "status": "active",
                "enabled": True,
                "due_since": func.now(),
            },
        )
        if row is None:
            # somebody else answered first: say how
            current = await repository.find_schedule(conn, user_id, found)
            if current is None:
                raise NotFound(EXPIRED)
            raise _answered(current)
        if proposal.replaces_schedule_id is not None:
            await repository.delete_replaced(
                conn, user_id, proposal.agent_id, proposal.replaces_schedule_id
            )
        active = await repository.count_active(conn, user_id, proposal.agent_id)
        if active > MAX_SCHEDULES_PER_AGENT:
            raise Validation(FULL_AGENT, code="limit_reached")
        schedule = read_schedule(row)
    return ConfirmScheduleOut(schedule=schedule, next_run_at=next_run(schedule, utc_now()))


def _answered(row: Row) -> Conflict:
    """The 409 for a card that is not waiting any more: turned down, or confirmed."""
    if row.status == "declined":
        return Conflict(TURNED_DOWN, code="already_declined")
    return Conflict(ALREADY_CONFIRMED, code="already_confirmed")


def _offered(row: Row) -> RunPermissions:
    """What the agent offered. Stored permissions that can't be read offer nothing."""
    try:
        return RunPermissions.model_validate(row.permissions)
    except ValidationError:
        return NO_PERMISSIONS


def _edited(edits: ScheduleEdits, rule: ScheduleRule, permissions: RunPermissions) -> dict:
    return {
        "title": edits.title,
        "brief": edits.brief,
        "rule": _dump_rule(rule),
        "timezone": edits.timezone,
        "use_browser": edits.use_browser,
        "widget_id": edits.widget_id,
        "permissions": _stored_permissions(permissions, edits.use_browser),
    }


async def change_schedule(
    engine: AsyncEngine, user_id: str, schedule_id: str, body: PatchScheduleIn
) -> ScheduleOut:
    """Pauses or resumes a confirmed schedule, or edits it."""
    found = parse_schedule_id(schedule_id)
    async with engine.begin() as conn:
        if isinstance(body, PauseIn):
            return await _pause_or_resume(conn, user_id, found, body.enabled)
        return await _edit(conn, user_id, found, body)


async def _pause_or_resume(
    conn: AsyncConnection, user_id: str, found: UUID, enabled: bool
) -> ScheduleOut:
    """Resuming counts the next run from now, so the time it missed while paused doesn't fire
    at once."""
    row = await repository.lock_confirmed(conn, user_id, found)
    if row is None:
        raise NotFound(MISSING_SCHEDULE)
    schedule = read_schedule(row)
    if schedule.status != "active":
        raise Conflict(FINISHED, code="finished")
    if enabled and upcoming(schedule, utc_now()) is None:
        raise Conflict(TIME_PASSED, code="time_passed")
    changes: dict = {"enabled": enabled}
    if enabled and not schedule.enabled:
        changes["due_since"] = func.now()
    updated = await repository.update_confirmed(conn, user_id, found, changes)
    if updated is None:
        raise NotFound(MISSING_SCHEDULE)
    return read_schedule(updated)


async def _edit(
    conn: AsyncConnection, user_id: str, found: UUID, edits: ScheduleEdits
) -> ScheduleOut:
    """Changes what a confirmed schedule does and when. A finished one-time schedule that gets a
    new time comes back to life. Counting from now starts again when the times moved."""
    rule = normalize_rule(edits.rule)
    current = await repository.find_confirmed(conn, user_id, found)
    if current is None:
        raise NotFound(MISSING_SCHEDULE)
    _rule_problem(rule, edits.timezone, str(found))
    if not await agents.hold_agent(conn, current.agent_id):
        raise NotFound(MISSING_SCHEDULE)
    await _hold_widget(conn, user_id, current.agent_id, edits.widget_id)
    row = await repository.lock_confirmed(conn, user_id, found)
    if row is None:
        raise NotFound(MISSING_SCHEDULE)
    schedule = read_schedule(row)
    permissions = narrow_permissions(_offered(row), edits.permissions)
    if isinstance(permissions, str):
        raise Validation(permissions, code="bad_permissions")
    changes = {**_edited(edits, rule, permissions), "status": "active"}
    if (
        rule != schedule.rule
        or edits.timezone != schedule.timezone
        or schedule.status == "finished"
    ):
        changes["due_since"] = func.now()
    updated = await repository.update_confirmed(conn, user_id, found, changes)
    if updated is None:
        raise NotFound(MISSING_SCHEDULE)
    return read_schedule(updated)


async def delete_schedule(engine: AsyncEngine, user_id: str, schedule_id: str) -> None:
    """Deletes a confirmed schedule. Its past runs stay in the history."""
    found = parse_schedule_id(schedule_id)
    async with engine.begin() as conn:
        if not await repository.delete_confirmed(conn, user_id, found):
            raise NotFound(MISSING_SCHEDULE)

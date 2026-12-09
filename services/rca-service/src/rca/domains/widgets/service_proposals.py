"""Designs waiting for the user's pick, and what a pick does: it adds the widget to a dashboard, or
(for a proposal made to edit a widget) changes the listed parts of that widget."""

from uuid import UUID

from sqlalchemy import Row, func
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from rca.core.auth import Principal
from rca.core.errors import Conflict, LimitReached, NotFound, Validation
from rca.core.ids import parse_uuid
from rca.domains.agents import repository as agents
from rca.domains.agents.service import owned_agent
from rca.domains.dashboards import repository as dashboards
from rca.domains.schedules.rule import normalize_rule
from rca.domains.widgets import repository
from rca.domains.widgets.schemas import ProposeWidgetIn, SelectDesignIn, SelectedWidget
from rca.domains.widgets.schemas_data import stored_json
from rca.domains.widgets.service import (
    MAX_WIDGETS_PER_AGENT,
    MISSING_WIDGET,
    record_or_missing,
    schedule_problem,
)

FULL_AGENT = "This agent has the most widgets it can have."
FULL_AGENT_DELETE = "This agent has the most widgets it can have. Delete one first."
DESIGNS_GONE = "These designs are no longer available. Ask the agent to make new ones."
ALREADY_PICKED = "You've already picked a design for this widget."
ALREADY_APPLIED = "You've already applied this change."
EDIT_TARGET_GONE = "This widget was deleted, so there's nothing to change."
NEED_DASHBOARD = "Create a dashboard first."


async def propose_widget(
    engine: AsyncEngine, principal: Principal, agent_id: str, body: ProposeWidgetIn
) -> UUID:
    """Saves designs for the user to pick from. A proposal that adds a widget needs room for one
    (checked again when it is picked); one that edits needs an active widget of the same agent.
    The agent's proposals nobody picked within a week go first."""
    rule = None if body.schedule is None else normalize_rule(body.schedule)
    if rule is not None and (problem := schedule_problem(rule, body.timezone, "")):
        raise Validation(problem, code="bad_schedule")
    edit = body.edit
    async with engine.begin() as conn:
        agent = await owned_agent(conn, principal, agent_id)
        await repository.delete_stale_proposals(conn, principal.sub, agent.id)
        if edit is None:
            if (
                await repository.count_active(conn, principal.sub, agent.id)
                >= MAX_WIDGETS_PER_AGENT
            ):
                raise LimitReached(FULL_AGENT)
        else:
            target = await repository.find_widget(conn, principal.sub, edit.widget_id)
            if target is None or target.status != "active" or target.agent_id != agent.id:
                raise NotFound(MISSING_WIDGET)
        return await repository.insert_proposal(
            conn,
            {
                "user_id": principal.sub,
                "agent_id": agent.id,
                "title": body.title,
                "subtitle": body.subtitle,
                "data": stored_json(body.data),
                "proposed_designs": [stored_json(design) for design in body.designs],
                "schedule": None if rule is None else rule.model_dump(mode="json", by_alias=True),
                "refresh_brief": body.refresh_brief,
                "timezone": body.timezone,
                "private_brief": body.is_private,
                "private_data": body.is_private,
                "edits_widget_id": None if edit is None else edit.widget_id,
                "edit_fields": None if edit is None else list(edit.fields),
            },
        )


async def select_design(
    engine: AsyncEngine, principal: Principal, widget_id: str, body: SelectDesignIn
) -> SelectedWidget:
    """The user picked a design. Of two picks of the same proposal (a double click, a second tab)
    exactly one wins; the other is 409. The change is all or none, and the answer is built before
    it is committed."""
    found = parse_uuid(widget_id)
    if found is None:
        raise NotFound(DESIGNS_GONE)
    design = stored_json(body.resolved_design)
    async with engine.begin() as conn:
        proposal = await repository.find_widget(conn, principal.sub, found)
        if proposal is None or body.design >= len(proposal.proposed_designs):
            raise NotFound(DESIGNS_GONE)
        if proposal.status != "proposed":
            raise Conflict(ALREADY_PICKED, code="already_picked")
        await owned_agent(conn, principal, str(proposal.agent_id))
        # before the widget locks of either path, the order an agent delete takes them in
        if not await agents.hold_agent(conn, proposal.agent_id):
            raise NotFound(DESIGNS_GONE)
        if proposal.edits_widget_id is None:
            kind, row = "added", await _add(conn, principal.sub, proposal, body, design)
        else:
            kind, row = "edited", await _edit(conn, principal.sub, proposal, body.design, design)
        refreshing = await repository.refreshing_ids(conn, [row.id])
        return SelectedWidget(kind=kind, widget=record_or_missing(row, row.id in refreshing))


async def _add(
    conn: AsyncConnection, user_id: str, proposal: Row, body: SelectDesignIn, design: dict
) -> Row:
    """Puts the widget on the dashboard at Medium. The agent's widgets are locked while they are
    counted, and the proposal is taken before the count (which then includes it), so a double
    click is 409 even when the agent is full, and two picks made at once can't both take the last
    place."""
    if body.dashboard_id is None or not await dashboards.dashboard_exists(
        conn, user_id, body.dashboard_id
    ):
        raise Validation(NEED_DASHBOARD, code="no_dashboard")
    await repository.lock_agent_active(conn, user_id, proposal.agent_id)
    row = await repository.claim_proposal(
        conn,
        user_id,
        proposal.id,
        {
            "status": "active",
            "dashboard_id": body.dashboard_id,
            "chosen_design": body.design,
            "design": design,
            "size": "medium",
            "data_updated_at": func.now(),
            "last_run_at": func.now(),
        },
    )
    if row is None:
        raise Conflict(ALREADY_PICKED, code="already_picked")
    if await repository.count_active(conn, user_id, proposal.agent_id) > MAX_WIDGETS_PER_AGENT:
        raise Validation(FULL_AGENT_DELETE, code="limit_reached")
    return row


async def _edit(
    conn: AsyncConnection, user_id: str, proposal: Row, index: int, design: dict
) -> Row:
    """Applies the proposal to the widget it edits: only the fields it set out to change move, so
    data from an update that ran since the card appeared survives. Private flags only ever go up
    here: a later update lowers them once it has really read public data. The widget is locked
    first, so two applies of one proposal wait for each other and the second finds it taken."""
    target = await repository.lock_widget(conn, user_id, proposal.edits_widget_id)
    if target is None or target.design is None:
        raise NotFound(EDIT_TARGET_GONE)
    proposed = await repository.claim_proposal(
        conn, user_id, proposal.id, {"status": "applied", "chosen_design": index}
    )
    if proposed is None:
        raise Conflict(ALREADY_APPLIED, code="already_applied")

    fields = set(proposal.edit_fields or [])
    changes: dict = {}
    if "title" in fields:
        changes["title"] = proposed.title
    if "subtitle" in fields:
        changes["subtitle"] = proposed.subtitle
    if "data" in fields:
        changes |= {
            "data": proposed.data,
            "private_data": target.private_data or proposed.private_data,
            "data_updated_at": func.now(),
            "sync_error": None,
        }
    if "design" in fields:
        changes["design"] = design
    if "schedule" in fields:
        changes |= {
            "refresh_brief": proposed.refresh_brief,
            "schedule": proposed.schedule,
            "timezone": proposed.timezone,
            "private_brief": target.private_brief or proposed.private_brief,
            "last_run_at": func.now(),
        }
    if not changes:
        return target
    row = await repository.update_widget(conn, user_id, target.id, changes)
    if row is None:
        raise NotFound(EDIT_TARGET_GONE)
    return row

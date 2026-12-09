from typing import Annotated

from fastapi import APIRouter, Depends, Response

from rca.api.deps import EngineDep, RuntimeDep, require
from rca.core.app_model import query_alias
from rca.core.auth import Principal
from rca.core.permissions import Permission
from rca.domains.widgets import service, service_proposals, service_updates
from rca.domains.widgets.schemas import (
    DuplicateWidgetIn,
    PatchScheduleIn,
    PatchWidgetIn,
    ProposalCreated,
    ProposeWidgetIn,
    RefreshQueued,
    SaveLayoutIn,
    ScheduleChanged,
    SelectDesignIn,
    SelectedWidget,
    WidgetDetail,
    WidgetRecord,
    WriteDataIn,
)

# Widgets are returned as stored: `response_model_exclude_unset` keeps a field the stored JSON
# doesn't have from gaining a null (see schemas_data.py)
router = APIRouter(tags=["widgets"])

Owner = Annotated[Principal, Depends(require(Permission.AGENTS_USE))]
OwnerOrRun = Annotated[Principal, Depends(require(Permission.AGENTS_USE, allow_run=True))]
NO_SUCH_WIDGET = {404: {"description": "No such widget of yours"}}


@router.get("/widgets", response_model_exclude_unset=True)
async def list_widgets(
    owner: Owner,
    engine: EngineDep,
    agent_id: Annotated[
        str | None, query_alias("agent_id", description="Only this agent's widgets")
    ] = None,
    dashboard_id: Annotated[
        str | None, query_alias("dashboard_id", description="Only the widgets on this dashboard")
    ] = None,
) -> list[WidgetRecord]:
    """Your active widgets, newest first: all of them, or those of one agent and/or dashboard. A
    pure read."""
    return await service.list_widgets(engine, owner.sub, agent_id, dashboard_id)


@router.get(
    "/widgets/{id}",
    response_model_exclude_unset=True,
    responses={404: {"description": "No such widget of yours, or of another agent than the run's"}},
)
async def get_widget(id: str, caller: OwnerOrRun, engine: EngineDep) -> WidgetDetail:
    """The widget with everything an agent reads, in any status."""
    return await service.get_widget(engine, caller, id)


@router.patch("/widgets/{id}", response_model_exclude_unset=True, responses=NO_SUCH_WIDGET)
async def update_widget(
    id: str, body: PatchWidgetIn, owner: Owner, engine: EngineDep
) -> WidgetRecord:
    """Changes the size, the restyling (`appearance: null` goes back to the design as picked) or
    the lock of an active widget."""
    return await service.update_widget(engine, owner.sub, id, body)


@router.delete("/widgets/{id}", status_code=204, responses=NO_SUCH_WIDGET)
async def delete_widget(id: str, owner: Owner, engine: EngineDep) -> Response:
    await service.delete_widget(engine, owner.sub, id)
    return Response(status_code=204)


@router.post(
    "/widgets/{id}/duplicate",
    status_code=201,
    response_model_exclude_unset=True,
    responses={**NO_SUCH_WIDGET, 409: {"description": "`limit_reached`: the agent has 24 widgets"}},
)
async def duplicate_widget(
    id: str, body: DuplicateWidgetIn, owner: Owner, engine: EngineDep
) -> WidgetRecord:
    """Copies an active widget onto its dashboard, into `layout` or the original's size."""
    return await service.duplicate_widget(engine, owner.sub, id, body.layout)


@router.put(
    "/dashboards/{id}/layout",
    status_code=204,
    responses={404: {"description": "No such dashboard of yours"}},
)
async def save_layout(id: str, body: SaveLayoutIn, owner: Owner, engine: EngineDep) -> Response:
    """Saves where the dashboard's widgets sit. Ids that aren't active widgets of yours on this
    dashboard are ignored."""
    await service.save_layout(engine, owner.sub, id, body.items)
    return Response(status_code=204)


@router.post(
    "/agents/{id}/widget-proposals",
    status_code=201,
    responses={
        404: {"description": "No such agent of yours (or the widget to edit)"},
        409: {"description": "`limit_reached`: the agent has 24 widgets (a proposal to add one)"},
    },
)
async def propose_widget(
    id: str, body: ProposeWidgetIn, owner: Owner, engine: EngineDep
) -> ProposalCreated:
    """Saves designs for the user to pick from on a chat card; with `edit`, the pick changes that
    widget instead of adding a new one."""
    return ProposalCreated(id=await service_proposals.propose_widget(engine, owner, id, body))


@router.post(
    "/widgets/{id}/select",
    response_model_exclude_unset=True,
    responses={
        404: {"description": "No such proposal of yours, or the widget it edits is gone"},
        409: {"description": "`already_picked` or `already_applied`: another pick got there first"},
    },
)
async def select_design(
    id: str, body: SelectDesignIn, owner: Owner, engine: EngineDep
) -> SelectedWidget:
    """The user picked a design: adds the widget to the dashboard at Medium, or applies the edit.
    Of two picks of one proposal exactly one wins."""
    return await service_proposals.select_design(engine, owner, id, body)


@router.post("/widgets/{id}/data", status_code=204, responses=NO_SUCH_WIDGET)
async def write_data(id: str, body: WriteDataIn, caller: OwnerOrRun, engine: EngineDep) -> Response:
    """Puts new data on an active widget; a background run only on a widget of its own agent."""
    await service_updates.write_data(engine, caller, id, body)
    return Response(status_code=204)


@router.patch(
    "/widgets/{id}/schedule",
    response_model_exclude_unset=True,
    responses=NO_SUCH_WIDGET,
)
async def change_schedule(
    id: str, body: PatchScheduleIn, owner: Owner, engine: EngineDep
) -> ScheduleChanged:
    """Changes when the widget updates, or pauses or resumes it; says whether the times moved and
    whether it was paused or resumed."""
    return await service_updates.change_schedule(engine, owner.sub, id, body)


@router.post("/widgets/{id}/refresh", status_code=202, responses=NO_SUCH_WIDGET)
async def refresh_widget(id: str, owner: Owner, runtime: RuntimeDep) -> RefreshQueued:
    """Update now: queues an update (`queued` is false when one is already going)."""
    return RefreshQueued(queued=await service_updates.refresh_widget(runtime, owner.sub, id))

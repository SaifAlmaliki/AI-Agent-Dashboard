from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response

from rca.api.deps import EngineDep, RuntimeDep, require
from rca.core.app_model import query_alias
from rca.core.auth import Principal
from rca.core.permissions import Permission
from rca.domains.schedules import service, service_runs, service_view
from rca.domains.schedules.schemas import (
    AnswerIn,
    ConfirmScheduleOut,
    DeclineScheduleOut,
    PatchScheduleIn,
    ProposeScheduleIn,
    ScheduleOut,
    SchedulingView,
)
from rca.domains.widgets.schemas import ProposalCreated, RefreshQueued

DEFAULT_RUNS = 20
MAX_RUNS = 200

router = APIRouter(tags=["schedules"])

Owner = Annotated[Principal, Depends(require(Permission.AGENTS_USE))]
NO_SUCH_AGENT = {404: {"description": "No such agent of yours"}}
NO_SUCH_SCHEDULE = {404: {"description": "No such schedule of yours"}}


@router.post(
    "/agents/{id}/schedule-proposals",
    status_code=201,
    responses={
        404: {"description": "No such agent of yours, or no such widget or schedule of it"},
        409: {"description": "`limit_reached`: the agent has 20 scheduled tasks"},
    },
)
async def propose_schedule(
    id: str, body: ProposeScheduleIn, owner: Owner, engine: EngineDep
) -> ProposalCreated:
    """Saves a schedule for the user to confirm on a chat card. Nothing runs until they do."""
    return ProposalCreated(id=await service.propose_schedule(engine, owner, id, body))


@router.get("/agents/{id}/schedules", responses=NO_SUCH_AGENT)
async def list_schedules(
    id: str, owner: Owner, engine: EngineDep, status: Literal["active"] = "active"
) -> list[ScheduleOut]:
    """The agent's schedules in this status (paused ones included), newest first. A pure read."""
    return await service.list_active(engine, owner, id)


@router.get("/agents/{id}/scheduling", responses=NO_SUCH_AGENT)
async def scheduling_view(
    id: str,
    owner: Owner,
    engine: EngineDep,
    runs: Annotated[
        int, query_alias("runs", ge=1, le=MAX_RUNS, description="How many runs of history")
    ] = DEFAULT_RUNS,
) -> SchedulingView:
    """What the panel's Scheduling section shows: the widgets' updates, the scheduled tasks and
    the latest runs. A pure read: what is due is started by the worker."""
    return await service_view.scheduling_view(engine, owner, id, runs)


@router.get("/schedules/{id}", responses=NO_SUCH_SCHEDULE)
async def get_schedule(id: str, owner: Owner, engine: EngineDep) -> ScheduleOut:
    """The schedule in any status (a card's proposal included)."""
    return await service.get_schedule(engine, owner.sub, id)


@router.post(
    "/schedules/{id}/confirm",
    responses={
        404: {"description": "No such schedule of yours, or it expired"},
        409: {"description": "`already_confirmed` or `already_declined`: answered already"},
    },
)
async def answer_schedule(
    id: str, body: AnswerIn, owner: Owner, engine: EngineDep
) -> ConfirmScheduleOut | DeclineScheduleOut:
    """The user answered a schedule card: confirming makes it a schedule (and removes the one it
    replaces), declining turns it down. Of two confirms exactly one wins."""
    return await service.answer(engine, owner.sub, id, body)


@router.post("/schedules/{id}/run", status_code=202, responses=NO_SUCH_SCHEDULE)
async def run_schedule(id: str, owner: Owner, runtime: RuntimeDep) -> RefreshQueued:
    """Run now: queues a run of a confirmed schedule, paused or finished ones too (`queued` is
    false when a run is already going)."""
    return RefreshQueued(queued=await service_runs.run_now(runtime, owner.sub, id))


@router.patch(
    "/schedules/{id}",
    responses={
        **NO_SUCH_SCHEDULE,
        409: {"description": "`finished` or `time_passed`: it can't be resumed as it is"},
    },
)
async def change_schedule(
    id: str, body: PatchScheduleIn, owner: Owner, engine: EngineDep
) -> ScheduleOut:
    """Pauses or resumes (`{enabled}`) or edits (the schedule form) a confirmed schedule."""
    return await service.change_schedule(engine, owner.sub, id, body)


@router.delete("/schedules/{id}", status_code=204, responses=NO_SUCH_SCHEDULE)
async def delete_schedule(id: str, owner: Owner, engine: EngineDep) -> Response:
    """Deletes a confirmed schedule; its past runs stay in the history."""
    await service.delete_schedule(engine, owner.sub, id)
    return Response(status_code=204)

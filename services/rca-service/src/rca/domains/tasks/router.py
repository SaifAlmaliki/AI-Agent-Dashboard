from typing import Annotated

from fastapi import APIRouter, Depends, Response

from rca.api.deps import EngineDep, RuntimeDep, require
from rca.core.auth import Principal
from rca.core.paging import limit_query
from rca.core.permissions import Permission
from rca.domains.tasks import service
from rca.domains.tasks.schemas import (
    DEFAULT_LIST_SIZE,
    MAX_LIST_SIZE,
    FinishIn,
    StartTaskIn,
    TaskForRun,
    TaskSummary,
)

router = APIRouter(tags=["tasks"])

Owner = Annotated[Principal, Depends(require(Permission.AGENTS_USE))]
# Only the run a task was dispatched for may claim and finish it; the service refuses anyone else
Runner = Annotated[Principal, Depends(require(Permission.AGENTS_USE, allow_run=True))]
NO_SUCH_AGENT = {404: {"description": "No such agent of yours"}}
NO_SUCH_TASK = {404: {"description": "No such task for this run"}}


@router.get("/agents/{id}/tasks", responses=NO_SUCH_AGENT)
async def list_tasks(
    id: str,
    owner: Owner,
    engine: EngineDep,
    limit: int = limit_query(DEFAULT_LIST_SIZE, MAX_LIST_SIZE),
) -> list[TaskSummary]:
    """The agent's latest background tasks from the chat, newest first. A pure read."""
    return await service.list_tasks(engine, owner, id, limit)


@router.post(
    "/agents/{id}/tasks",
    status_code=201,
    responses={**NO_SUCH_AGENT, 409: {"description": "`limit_reached`: three are already active"}},
)
async def start_task(
    id: str, body: StartTaskIn, owner: Owner, runtime: RuntimeDep
) -> TaskSummary:
    """Queues a background task; the worker hands it to the web app to run."""
    return await service.start_chat_task(runtime, owner, id, body.title, body.prompt)


@router.post(
    "/tasks/{id}/claim",
    responses={**NO_SUCH_TASK, 409: {"description": "`already_claimed`: another delivery got it"}},
)
async def claim_task(id: str, run: Runner, runtime: RuntimeDep) -> TaskForRun:
    """queued -> running, with the agent and the widget or schedule the run needs."""
    return await service.claim(runtime, run, id)


@router.post("/tasks/{id}/finish", status_code=204, responses=NO_SUCH_TASK)
async def finish_task(id: str, body: FinishIn, run: Runner, runtime: RuntimeDep) -> Response:
    """Records how the run ended. Repeating it changes nothing."""
    await service.finish(runtime, run, id, body)
    return Response(status_code=204)

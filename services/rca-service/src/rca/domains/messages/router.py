from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from rca.api.deps import EngineDep, require
from rca.core.auth import Principal
from rca.core.paging import limit_query
from rca.core.permissions import Permission
from rca.domains.messages import service
from rca.domains.messages.schemas import (
    MAX_PAGE_SIZE,
    PAGE_SIZE,
    ApprovalResultIn,
    ClaimIn,
    MessagePage,
    MessagesDeleted,
    ModelContext,
    SaveMessagesIn,
)

router = APIRouter(prefix="/agents/{id}", tags=["messages"])

Owner = Annotated[Principal, Depends(require(Permission.AGENTS_USE))]
NOT_FOUND = {404: {"description": "No such agent of yours"}}
NO_SUCH_APPROVAL = {404: {"description": "No such agent of yours, or no such approval"}}


@router.get("/messages", response_model_exclude_unset=True, responses=NOT_FOUND)
async def get_messages(
    id: str,
    owner: Owner,
    engine: EngineDep,
    before: Annotated[int | None, Query(ge=1)] = None,
    limit: int = limit_query(PAGE_SIZE, MAX_PAGE_SIZE),
) -> MessagePage:
    """The latest messages, oldest first, or the ones before the `before` cursor."""
    return await service.message_page(engine, owner.sub, id, before, limit)


@router.post("/messages", status_code=204, responses=NOT_FOUND)
async def save_messages(id: str, body: SaveMessagesIn, owner: Owner, engine: EngineDep) -> Response:
    await service.save_messages(engine, owner.sub, id, body.items)
    return Response(status_code=204)


@router.delete("/messages", responses=NOT_FOUND)
async def clear_messages(id: str, owner: Owner, engine: EngineDep) -> MessagesDeleted:
    """Starts a new conversation. Approval records stay, so a sealed token can't be used twice."""
    return await service.clear_conversation(engine, owner.sub, id)


@router.get("/model-context", response_model_exclude_unset=True, responses=NOT_FOUND)
async def get_model_context(id: str, owner: Owner, engine: EngineDep) -> ModelContext:
    return await service.model_context(engine, owner.sub, id)


@router.post(
    "/approvals/{cardId}/claim",
    status_code=204,
    responses={**NO_SUCH_APPROVAL, 409: {"description": "Already answered"}},
)
async def claim_approval(
    id: str, cardId: str, body: ClaimIn, owner: Owner, engine: EngineDep
) -> Response:
    """Takes the one answer an approval card gets; nothing may run unless this succeeds."""
    await service.claim_approval(engine, owner.sub, id, cardId, body.decision)
    return Response(status_code=204)


@router.post("/approvals/{cardId}/result", status_code=204, responses=NO_SUCH_APPROVAL)
async def record_approval_result(
    id: str, cardId: str, body: ApprovalResultIn, owner: Owner, engine: EngineDep
) -> Response:
    await service.record_approval_result(engine, owner.sub, id, cardId, body.ok, body.message)
    return Response(status_code=204)

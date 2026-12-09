from typing import Annotated

from fastapi import APIRouter, Depends

from rca.api.deps import EngineDep, require
from rca.core.auth import Principal
from rca.core.permissions import Permission
from rca.domains.agents import service
from rca.domains.agents.schemas import AgentDeleted, AgentOut, CreateAgentIn, UpdateAgentIn

router = APIRouter(prefix="/agents", tags=["agents"])

Owner = Annotated[Principal, Depends(require(Permission.AGENTS_USE))]
OwnerOrRun = Annotated[Principal, Depends(require(Permission.AGENTS_USE, allow_run=True))]
NOT_FOUND = {404: {"description": "No such agent of yours"}}
INVALID = {400: {"description": "The name or the instructions break the form's rules"}}


@router.get("")
async def list_agents(owner: Owner, engine: EngineDep) -> list[AgentOut]:
    return await service.list_agents(engine, owner.sub)


@router.get("/{id}", responses=NOT_FOUND)
async def get_agent(id: str, caller: OwnerOrRun, engine: EngineDep) -> AgentOut:
    return await service.get_agent(engine, caller, id)


@router.post("", status_code=201, responses=INVALID)
async def create_agent(body: CreateAgentIn, owner: Owner, engine: EngineDep) -> AgentOut:
    return await service.create_agent(engine, owner.sub, body)


@router.patch("/{id}", responses={**INVALID, **NOT_FOUND})
async def update_agent(id: str, body: UpdateAgentIn, owner: Owner, engine: EngineDep) -> AgentOut:
    return await service.update_agent(engine, owner.sub, id, body)


@router.delete("/{id}", responses=NOT_FOUND)
async def delete_agent(id: str, owner: Owner, engine: EngineDep) -> AgentDeleted:
    return await service.delete_agent(engine, owner.sub, id)

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from rca.api.deps import EngineDep, require
from rca.core.auth import Principal
from rca.core.permissions import Permission
from rca.domains.dashboards import service
from rca.domains.dashboards.schemas import CreateDashboardIn, DashboardOut, SetAppearanceIn

router = APIRouter(prefix="/dashboards", tags=["dashboards"])

Owner = Annotated[Principal, Depends(require(Permission.AGENTS_USE))]


@router.get("")
async def list_dashboards(owner: Owner, engine: EngineDep) -> list[DashboardOut]:
    return await service.list_dashboards(engine, owner.sub)


@router.post(
    "",
    status_code=201,
    responses={400: {"description": "The name is blank or longer than the limit"}},
)
async def create_dashboard(
    body: CreateDashboardIn, owner: Owner, engine: EngineDep
) -> DashboardOut:
    return await service.create_dashboard(engine, owner.sub, body)


@router.patch(
    "/{id}/appearance",
    status_code=204,
    responses={404: {"description": "No such dashboard of yours"}},
)
async def set_appearance(
    id: str, body: SetAppearanceIn, owner: Owner, engine: EngineDep
) -> Response:
    await service.set_appearance(engine, owner.sub, id, body.appearance)
    return Response(status_code=204)

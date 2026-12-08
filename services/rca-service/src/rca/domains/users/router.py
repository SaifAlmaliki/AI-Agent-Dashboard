from typing import Annotated

from fastapi import APIRouter, Depends, Response

from rca.api.deps import EngineDep, require
from rca.core.auth import Principal
from rca.core.permissions import Permission
from rca.core.security import generate_password
from rca.domains.users import service
from rca.domains.users.schemas import (
    CreateUserIn,
    DisableIn,
    GeneratedPassword,
    ResetPasswordIn,
    SetRoleIn,
    UserAdminOut,
    UserCleanup,
)

router = APIRouter(prefix="/users", tags=["users"])

Admin = Annotated[Principal, Depends(require(Permission.USERS_MANAGE))]
NOT_FOUND = {404: {"description": "No such user"}}


@router.get("")
async def list_users(_admin: Admin, engine: EngineDep) -> list[UserAdminOut]:
    return await service.list_users(engine)


@router.get("/generated-password")
async def generated_password(_admin: Admin) -> GeneratedPassword:
    return GeneratedPassword(password=generate_password())


@router.post("", status_code=201)
async def create_user(body: CreateUserIn, _admin: Admin, engine: EngineDep) -> UserAdminOut:
    return await service.create_user(engine, body)


@router.post("/{id}/reset-password", status_code=204, responses=NOT_FOUND)
async def reset_password(
    id: str, body: ResetPasswordIn, _admin: Admin, engine: EngineDep
) -> Response:
    await service.reset_password(engine, id, body.password)
    return Response(status_code=204)


@router.patch("/{id}", status_code=204, responses=NOT_FOUND)
async def set_role(id: str, body: SetRoleIn, admin: Admin, engine: EngineDep) -> Response:
    await service.set_role(engine, admin, id, body.role)
    return Response(status_code=204)


@router.post("/{id}/disable", responses=NOT_FOUND)
async def disable(id: str, body: DisableIn, admin: Admin, engine: EngineDep) -> UserCleanup:
    return await service.disable(engine, admin, id, body.intent)


@router.post("/{id}/enable", status_code=204, responses=NOT_FOUND)
async def enable(id: str, admin: Admin, engine: EngineDep) -> Response:
    await service.enable(engine, admin, id)
    return Response(status_code=204)


@router.delete("/{id}", status_code=204, responses=NOT_FOUND)
async def delete(id: str, admin: Admin, engine: EngineDep) -> Response:
    await service.delete(engine, admin, id)
    return Response(status_code=204)

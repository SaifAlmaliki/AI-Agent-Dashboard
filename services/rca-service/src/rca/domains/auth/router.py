from typing import Annotated

from fastapi import APIRouter, Depends, Response

from rca.api.deps import EngineDep, require
from rca.core.auth import Principal
from rca.domains.auth import service
from rca.domains.auth.schemas import (
    ChangePasswordIn,
    SessionOut,
    SetupStatusOut,
    SignInIn,
    SignInOut,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])

# Signed in, even while a password change is pending
SignedIn = Annotated[Principal, Depends(require(allow_password_change=True))]


@router.post("/sign-in")
async def sign_in(body: SignInIn, engine: EngineDep) -> SignInOut:
    return await service.sign_in(engine, body.email, body.password)


@router.get("/setup-status")
async def setup_status(engine: EngineDep) -> SetupStatusOut:
    return SetupStatusOut(has_admin=await service.has_admin(engine))


@router.post("/sign-out", status_code=204)
async def sign_out(principal: SignedIn, engine: EngineDep) -> Response:
    await service.sign_out(engine, principal)
    return Response(status_code=204)


@router.get("/session")
async def session(principal: SignedIn) -> SessionOut:
    assert principal.session_expires_at is not None  # a session principal always has one
    return SessionOut(
        user=UserOut(
            id=principal.sub,
            email=principal.email,
            name=principal.name,
            image=principal.image,
            role=principal.role,
            must_change_password=principal.must_change_password,
        ),
        permissions=sorted(principal.permissions),
        expires_at=principal.session_expires_at,
    )


@router.post("/change-password", status_code=204)
async def change_password(
    body: ChangePasswordIn, principal: SignedIn, engine: EngineDep
) -> Response:
    await service.change_password(engine, principal, body.current, body.next)
    return Response(status_code=204)

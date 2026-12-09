from typing import Annotated

from fastapi import APIRouter, Depends, Response

from rca.api.deps import EngineDep, require
from rca.core.auth import Principal
from rca.core.permissions import Permission
from rca.domains.browsers import service
from rca.domains.browsers.schemas import (
    BrowserCreated,
    BrowserRemoved,
    BrowserStateOut,
    ConfirmLeaseIn,
    CreateBrowserIn,
    CurrentUrlIn,
    HostIn,
    LeaseIn,
    SessionIn,
)

router = APIRouter(prefix="/agents/{id}/browser", tags=["browsers"])

# A background run uses its own agent's browser; only the owner signs it out
Owner = Annotated[Principal, Depends(require(Permission.AGENTS_USE))]
OwnerOrRun = Annotated[Principal, Depends(require(Permission.AGENTS_USE, allow_run=True))]
NOT_FOUND = {404: {"description": "No such agent of yours"}}
BUSY = {**NOT_FOUND, 409: {"description": "Another session holds the browser"}}


@router.get("", responses=NOT_FOUND)
async def get_browser(id: str, caller: OwnerOrRun, engine: EngineDep) -> BrowserStateOut:
    return await service.get_state(engine, caller, id)


@router.post("", responses=NOT_FOUND)
async def create_browser(
    id: str, body: CreateBrowserIn, caller: OwnerOrRun, engine: EngineDep
) -> BrowserCreated:
    """Records the agent's login context. `created` is False when another run got there first."""
    return await service.create_row(engine, caller, id, body.context_id)


@router.delete("", responses={**NOT_FOUND, 409: {"description": "A session holds the browser"}})
async def sign_out(id: str, owner: Owner, engine: EngineDep) -> BrowserRemoved:
    """Forgets every login. The caller then deletes the returned context at the provider."""
    return await service.sign_out(engine, owner, id)


@router.post("/lease", status_code=204, responses=BUSY)
async def take_lease(id: str, body: LeaseIn, caller: OwnerOrRun, engine: EngineDep) -> Response:
    """Takes the browser for a session being created, if its session is still `held`."""
    await service.take_lease(engine, caller, id, body)
    return Response(status_code=204)


@router.put(
    "/lease",
    status_code=204,
    responses={
        **NOT_FOUND,
        409: {"description": "`lease_lost`: the lease ran out and another run took the browser"},
    },
)
async def confirm_lease(
    id: str, body: ConfirmLeaseIn, caller: OwnerOrRun, engine: EngineDep
) -> Response:
    """The session was created: it takes the place of `starting`. On 409 lease_lost the caller must
    release the session it created."""
    await service.confirm_lease(engine, caller, id, body)
    return Response(status_code=204)


@router.post("/lease/abort", status_code=204, responses=NOT_FOUND)
async def abort_lease(id: str, caller: OwnerOrRun, engine: EngineDep) -> Response:
    """The session failed to start: gives the browser back."""
    await service.abort_lease(engine, caller, id)
    return Response(status_code=204)


@router.post("/lease/release", status_code=204, responses=NOT_FOUND)
async def release_lease(
    id: str, body: SessionIn, caller: OwnerOrRun, engine: EngineDep
) -> Response:
    """The session ended: gives the browser back and notes when."""
    await service.release_lease(engine, caller, id, body.session_id)
    return Response(status_code=204)


@router.post("/current-url", status_code=204, responses=NOT_FOUND)
async def save_current_url(
    id: str, body: CurrentUrlIn, caller: OwnerOrRun, engine: EngineDep
) -> Response:
    await service.save_current_url(engine, caller, id, body)
    return Response(status_code=204)


@router.post("/hosts", status_code=204, responses=NOT_FOUND)
async def add_signed_in_host(
    id: str, body: HostIn, caller: OwnerOrRun, engine: EngineDep
) -> Response:
    """A site the browser now has a login for; one already listed stays listed once."""
    await service.add_signed_in_host(engine, caller, id, body.host)
    return Response(status_code=204)

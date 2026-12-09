from typing import Annotated

from fastapi import APIRouter, Depends, Response

from rca.api.deps import EngineDep, require
from rca.core.app_model import query_alias
from rca.core.auth import Principal
from rca.core.permissions import Permission
from rca.domains.usage import service
from rca.domains.usage.schemas import UsageIn, UsageReport

router = APIRouter(prefix="/usage", tags=["usage"])

Owner = Annotated[Principal, Depends(require(Permission.AGENTS_USE))]
OwnerOrRun = Annotated[Principal, Depends(require(Permission.AGENTS_USE, allow_run=True))]


@router.post(
    "",
    status_code=204,
    responses={404: {"description": "A background run recording for an agent other than its own"}},
)
async def record_usage(body: UsageIn, caller: OwnerOrRun, engine: EngineDep) -> Response:
    """Saves what one run used, as the run ends. No entries saves nothing."""
    await service.record(engine, caller, body)
    return Response(status_code=204)


@router.get(
    "/report",
    responses={403: {"description": "Another user's usage without `usage.read_all`"}},
)
async def usage_report(
    owner: Owner,
    engine: EngineDep,
    days: Annotated[
        str | None, query_alias("days", description="7, 30 or 90; anything else is 30")
    ] = None,
    user_id: Annotated[
        str | None, query_alias("user_id", description="Defaults to the caller")
    ] = None,
) -> UsageReport:
    return await service.report(engine, owner, days, user_id)

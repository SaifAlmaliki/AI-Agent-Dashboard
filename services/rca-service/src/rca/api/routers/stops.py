from typing import Annotated

from fastapi import APIRouter, Depends, Query

from rca.api.deps import RuntimeDep, require
from rca.api.windows import Hours, StackerFilter, resolve_window
from rca.core.app_model import query_alias
from rca.core.models import Stop
from rca.core.permissions import Permission

router = APIRouter(tags=["plant"], dependencies=[Depends(require(Permission.INCIDENTS_READ))])


@router.get("/stops")
async def list_stops(
    runtime: RuntimeDep,
    stacker: StackerFilter = None,
    hours: Hours = 24,
    include_short: Annotated[
        bool, query_alias("include_short", description="Also stops under the minimum length")
    ] = False,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> list[Stop]:
    """Newest first; the stops that started in the window (an incident or anomaly that began
    earlier but still runs into the window is listed by `/incidents` and `/anomalies`)."""
    start, end = resolve_window(runtime, hours)
    return await runtime.plant.derived.stops(stacker, start, end, include_short, limit)

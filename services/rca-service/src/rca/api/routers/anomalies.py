from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime

from rca.api.deps import RuntimeDep, require
from rca.api.windows import Hours, StackerFilter, resolve_window
from rca.core.models import Anomaly
from rca.core.permissions import Permission

router = APIRouter(tags=["plant"], dependencies=[Depends(require(Permission.INCIDENTS_READ))])


@router.get("/anomalies")
async def list_anomalies(
    runtime: RuntimeDep,
    stacker: StackerFilter = None,
    hours: Hours = 24,
    start: Annotated[
        AwareDatetime | None, Query(description="With end: a fixed window, instead of hours")
    ] = None,
    end: Annotated[
        AwareDatetime | None, Query(description="With start; at most 30 days after it")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> list[Anomaly]:
    window_start, window_end = resolve_window(runtime, hours, start, end)
    return await runtime.plant.derived.anomalies(stacker, window_start, window_end, limit)

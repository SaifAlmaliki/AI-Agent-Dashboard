from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query

from rca.api.deps import RuntimeDep
from rca.api.schemas import StackerAlarmCount
from rca.api.windows import StackerFilter
from rca.core.models import AlarmEvent
from rca.ingest.store import TopAlarm

router = APIRouter()

Hours = Annotated[int, Query(ge=1, le=168, description="Window ending at the source clock now")]


@router.get("/alarms")
async def list_alarms(
    runtime: RuntimeDep,
    stacker: StackerFilter = None,
    hours: Hours = 24,
    type: Literal["alarm", "warning", "info"] | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> list[AlarmEvent]:
    start, end = runtime.window(hours)
    return await runtime.store.alarms(stacker, start, end, type, limit)


@router.get("/alarms/per-stacker")
async def alarms_per_stacker(runtime: RuntimeDep, hours: Hours = 24) -> list[StackerAlarmCount]:
    """Activations in the window, one entry per overview stacker (0 when it had none)."""
    start, end = runtime.window(hours)
    counts = await runtime.store.alarm_counts_per_stacker(start, end)
    return [
        StackerAlarmCount(stacker=n, count=counts.get(n, 0))
        for n in runtime.stackers_in(runtime.overview_scope)
    ]


@router.get("/alarms/top")
async def top_alarms(
    runtime: RuntimeDep,
    stacker: Annotated[
        int | None, Query(ge=1, description="Default: the first RCA stacker")
    ] = None,
    hours: Hours = 24,
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
    buckets: Annotated[int, Query(ge=1, le=96)] = 24,
) -> list[TopAlarm]:
    if stacker is None:
        rca_stackers = runtime.stackers_in(runtime.rca_scope)
        if not rca_stackers:
            raise HTTPException(422, detail="no stacker is in the RCA scope")
        stacker = rca_stackers[0]
    start, end = runtime.window(hours)
    return await runtime.store.top_alarms(stacker, start, end, limit, buckets)

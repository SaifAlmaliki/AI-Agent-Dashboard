from typing import Annotated

from fastapi import APIRouter, Query

from rca.api.deps import RuntimeDep
from rca.api.windows import Hours, StackerFilter, resolve_window
from rca.core.models import Stop

router = APIRouter()


@router.get("/stops")
async def list_stops(
    runtime: RuntimeDep,
    stacker: StackerFilter = None,
    hours: Hours = 24,
    include_short: Annotated[
        bool, Query(description="Also stops under the minimum length")
    ] = False,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> list[Stop]:
    start, end = resolve_window(runtime, hours)
    return await runtime.derived.stops(stacker, start, end, include_short, limit)

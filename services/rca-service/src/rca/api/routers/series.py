import math
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime

from rca.api.deps import RuntimeDep, require
from rca.api.routers.tags import clean_asset
from rca.api.windows import check_ordered
from rca.core.app_model import query_alias
from rca.core.errors import Unprocessable
from rca.core.permissions import Permission
from rca.ingest.store import Series

router = APIRouter(tags=["plant"], dependencies=[Depends(require(Permission.PLANT_READ))])

MAX_TAGS = 10
MAX_BUCKETS = 5000
DEFAULT_STEP_S = 10
DEFAULT_WINDOW = timedelta(hours=1)


@router.get("/series")
async def get_series(
    runtime: RuntimeDep,
    asset: Annotated[str, Query(min_length=1, description="Exact asset path of the tags")],
    tags: Annotated[str, Query(description="Comma-separated tag names, 1 to 10")],
    start: Annotated[AwareDatetime | None, Query(description="Default: end - 1 h")] = None,
    end: Annotated[AwareDatetime | None, Query(description="Default: source clock now")] = None,
    step_s: Annotated[
        int,
        query_alias(
            "step_s",
            ge=1,
            description="Bucket width; raised so a series has at most 5000 buckets",
        ),
    ] = DEFAULT_STEP_S,
) -> list[Series]:
    names = list(dict.fromkeys(t.strip() for t in tags.split(",") if t.strip()))
    if not 1 <= len(names) <= MAX_TAGS:
        raise Unprocessable(f"tags must hold 1 to {MAX_TAGS} names", code="invalid_tags")
    if end is None:
        end = runtime.window_end()
    if start is None:
        start = end - DEFAULT_WINDOW
    check_ordered(start, end)
    step = max(step_s, math.ceil((end - start).total_seconds() / MAX_BUCKETS))
    return await runtime.plant.store.series(clean_asset(asset), names, start, end, step)

from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime

from rca.api.deps import RuntimeDep, require
from rca.api.schemas import JournalAlarm, StackerAlarmCount
from rca.api.windows import JournalHours, StackerFilter, window_before
from rca.core.app_model import query_alias
from rca.core.errors import Unprocessable
from rca.core.permissions import Permission
from rca.ingest.store import MICROSECOND, TopAlarm

log = structlog.get_logger()
router = APIRouter(tags=["plant"], dependencies=[Depends(require(Permission.PLANT_READ))])

MAX_TIED_ROWS = 10_000


@router.get("/alarms")
async def list_alarms(
    runtime: RuntimeDep,
    stacker: StackerFilter = None,
    hours: JournalHours = 24,
    type: Literal["alarm", "warning", "info"] | None = None,
    station: Annotated[str | None, Query(min_length=1, max_length=20)] = None,
    q: Annotated[
        str | None,
        Query(
            min_length=1, max_length=200, description="Case-insensitive text contained in the alarm"
        ),
    ] = None,
    include_ignored: Annotated[
        bool,
        query_alias(
            "include_ignored", description="Also alarms on the ignore list, flagged `ignored`"
        ),
    ] = True,
    before: Annotated[
        AwareDatetime | None, Query(description="Paging cursor: only alarms older than this")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> list[JournalAlarm]:
    """Newest first. A full page also carries every further alarm stamped like its last row, so
    asking again with `before` = that timestamp loses none."""
    start, end = window_before(runtime, hours, before)
    template = runtime.template
    exclude = None if include_ignored else template.ignore_spec
    page = await runtime.plant.store.alarms(
        stacker, start, end, type, limit, station=station, text=q, exclude=exclude
    )
    if len(page) == limit:
        last = page[-1].timestamp
        tied = await runtime.plant.store.alarms(
            stacker,
            last,
            last + MICROSECOND,
            type,
            MAX_TIED_ROWS,
            station=station,
            text=q,
            exclude=exclude,
        )
        if len(tied) == MAX_TIED_ROWS:
            log.warning("journal_ties_truncated", at=last.isoformat(), limit=MAX_TIED_ROWS)
        page = [a for a in page if a.timestamp > last] + tied
    journal = []
    for alarm in page:
        reason = template.ignore_reason(alarm.alert_number, alarm.text)
        journal.append(
            JournalAlarm(**alarm.model_dump(), ignored=reason is not None, ignore_reason=reason)
        )
    return journal


@router.get("/alarms/per-stacker")
async def alarms_per_stacker(
    runtime: RuntimeDep, hours: JournalHours = 24
) -> list[StackerAlarmCount]:
    """Activations in the window, one entry per overview stacker (0 when it had none).
    Alarms on the ignore list are not counted."""
    start, end = runtime.window(hours)
    counts = await runtime.plant.store.alarm_counts_per_stacker(
        start, end, exclude=runtime.template.ignore_spec
    )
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
    hours: JournalHours = 24,
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
    buckets: Annotated[int, Query(ge=1, le=96)] = 24,
) -> list[TopAlarm]:
    """The most frequent alarms; those on the ignore list are left out."""
    if stacker is None:
        rca_stackers = runtime.stackers_in(runtime.rca_scope)
        if not rca_stackers:
            raise Unprocessable("no stacker is in the RCA scope", code="out_of_scope")
        stacker = rca_stackers[0]
    start, end = runtime.window(hours)
    return await runtime.plant.store.top_alarms(
        stacker, start, end, limit, buckets, exclude=runtime.template.ignore_spec
    )

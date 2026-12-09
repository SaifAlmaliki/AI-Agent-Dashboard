"""Query parameters and window logic shared by the routers that read a time window."""

from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Query

from rca.api.deps import Runtime
from rca.core.errors import Unprocessable

MAX_HOURS = 720
MAX_JOURNAL_HOURS = 168
MAX_FIXED_WINDOW = timedelta(days=30)

StackerFilter = Annotated[int | None, Query(ge=1, description="Only this stacker")]
Hours = Annotated[
    int, Query(ge=1, le=MAX_HOURS, description="Window ending at the source clock now")
]
JournalHours = Annotated[
    int, Query(ge=1, le=MAX_JOURNAL_HOURS, description="Window ending at the source clock now")
]


def invalid_window(detail: str) -> Unprocessable:
    return Unprocessable(detail, code="invalid_window")


def check_ordered(start: datetime, end: datetime) -> None:
    if end <= start:
        raise invalid_window("end must be after start")


def resolve_window(
    runtime: Runtime, hours: int, start: datetime | None = None, end: datetime | None = None
) -> tuple[datetime, datetime]:
    """The last `hours` up to the source clock now, or the fixed `[start, end)` when both are
    given (at most 30 days). One of the two alone is a client error."""
    if start is None and end is None:
        return runtime.window(hours)
    if start is None or end is None:
        raise invalid_window("start and end must be given together")
    check_ordered(start, end)
    if end - start > MAX_FIXED_WINDOW:
        raise invalid_window("the window may be at most 30 days")
    return start, end


def window_before(
    runtime: Runtime, hours: int, before: datetime | None = None
) -> tuple[datetime, datetime]:
    """The last `hours` up to the source clock now, ended earlier at the paging cursor `before`."""
    start, end = runtime.window(hours)
    return start, end if before is None else min(before, end)

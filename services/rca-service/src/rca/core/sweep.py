"""What the worker's sweeps over many rows share."""

from collections.abc import Awaitable, Callable, Iterable
from typing import TypeVar

import structlog

T = TypeVar("T")
log = structlog.get_logger()


class Reported:
    """The rows a sweep has already reported as failing, so a row that stays broken is an error
    once, not on every pass (every 15 seconds): the next passes say it at debug level. A row that
    changed (edited, and still wrong) is a new failure and is reported again. Remembers at most
    `limit` rows; past that it forgets them all, which only repeats a report."""

    def __init__(self, limit: int = 1000) -> None:
        self._limit = limit
        self._seen: set[tuple[str, str, int]] = set()

    def __len__(self) -> int:
        return len(self._seen)

    def first_time(self, event: str, row: object) -> bool:
        key = (event, str(getattr(row, "id", row)), hash(repr(row)))
        if key in self._seen:
            return False
        if len(self._seen) >= self._limit:
            self._seen.clear()
        self._seen.add(key)
        return True


async def claim_each(
    rows: Iterable[T],
    claim: Callable[[T], Awaitable[bool]],
    *,
    event: str,
    reported: Reported | None = None,
) -> int:
    """Runs `claim` for every row and counts the ones that queued something. A row that raises
    (a rule the engine can't read, say) is logged as `event` and skipped: it never stops the
    others, and it is tried again on the next pass. With `reported`, only the first pass logs it
    as an error."""
    queued = 0
    for row in rows:
        try:
            queued += bool(await claim(row))
        except Exception as exc:
            fields = {"row": str(getattr(row, "id", row)), "error": repr(exc)}
            if reported is None or reported.first_time(event, row):
                log.error(event, **fields)
            else:
                log.debug(event, **fields)
    return queued

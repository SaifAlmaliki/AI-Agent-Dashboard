"""What the worker's sweeps over many rows share."""

from collections.abc import Awaitable, Callable, Iterable
from typing import TypeVar

import structlog

T = TypeVar("T")
log = structlog.get_logger()


async def claim_each(
    rows: Iterable[T], claim: Callable[[T], Awaitable[bool]], *, event: str
) -> int:
    """Runs `claim` for every row and counts the ones that queued something. A row that raises
    (a rule the engine can't read, say) is logged as `event` and skipped: it never stops the
    others, and it is tried again on the next pass."""
    queued = 0
    for row in rows:
        try:
            queued += bool(await claim(row))
        except Exception as exc:
            log.error(event, row=str(getattr(row, "id", row)), error=repr(exc))
    return queued

from collections.abc import Callable, Sequence
from typing import Any, TypeVar

from fastapi import Query

T = TypeVar("T")
C = TypeVar("C")


def limit_query(default: int, maximum: int) -> Any:
    """The `limit` query parameter: `limit: int = limit_query(50, 200)`."""
    return Query(default, ge=1, le=maximum)


def keyset_page(
    rows: Sequence[T], limit: int, cursor: Callable[[T], C]
) -> tuple[list[T], C | None]:
    """Cut `limit + 1` rows, newest first, into a page and the cursor of its last row. The cursor
    is None on the last page."""
    page = list(rows[:limit])
    return page, (cursor(page[-1]) if len(rows) > limit else None)

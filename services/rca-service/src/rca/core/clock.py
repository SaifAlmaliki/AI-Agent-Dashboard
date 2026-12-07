from datetime import UTC, datetime
from typing import Literal


class SourceClock:
    """'Now' for every "last N hours" query: wall clock live, latest event time in replay."""

    def __init__(self, mode: Literal["live", "replay"]) -> None:
        self.mode = mode
        self._latest: datetime | None = None

    def observe(self, ts: datetime) -> None:
        if ts.tzinfo is None or ts.utcoffset() is None:
            raise ValueError("SourceClock.observe requires a timezone-aware datetime")
        ts = ts.astimezone(UTC)
        if self._latest is None or ts > self._latest:
            self._latest = ts

    def now(self) -> datetime:
        if self.mode == "replay" and self._latest is not None:
            return self._latest
        return datetime.now(UTC)

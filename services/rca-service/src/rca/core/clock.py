from datetime import UTC, datetime, timedelta
from typing import Literal

MAX_SKEW_MS = 300_000
MAX_SKEW = timedelta(milliseconds=MAX_SKEW_MS)
ALARM_LATE_MAX_S = 1200
ALARM_LATE_MAX = timedelta(seconds=ALARM_LATE_MAX_S)
# An alarm is stamped at most ALARM_LATE_MAX before its gateway time; the stacker's newest data
# time, which a stop's window is measured on, may be MAX_SKEW ahead of the gateway time. An alarm
# can reach a stop's window up to ALARM_LOOKBACK before the stop's start. A stop stays open to late
# alarms for LATE_ALARM_WINDOW of its stacker's data time after it ended.
ALARM_LOOKBACK = timedelta(seconds=120)
LATE_ALARM_REACH = ALARM_LATE_MAX + MAX_SKEW
LATE_ALARM_WINDOW = LATE_ALARM_REACH + ALARM_LOOKBACK


def trusted_time(ts: datetime, gateway_ts: datetime) -> datetime:
    """Event time to advance the clock and `last_seen` with: never more than 300 s ahead of the
    gateway time. Alarms and modes carry no gateway time, so the parser clamps them instead."""
    return gateway_ts if ts - gateway_ts > MAX_SKEW else ts


def trusted_alarm_time(ts: datetime, gateway_ts: datetime) -> datetime:
    """The time an alarm is stored and detected with. The PLC delivers alarms late (and keeps
    re-reporting them), so a stamp up to `ALARM_LATE_MAX_S` (20 min) before the gateway time is the
    activation time; a stamp more than 300 s ahead of it, or older than that, is replaced by the
    gateway time. Tag points, modes and counters keep the 300-s rule both ways."""
    behind = gateway_ts - ts
    return ts if -MAX_SKEW <= behind <= ALARM_LATE_MAX else gateway_ts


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

    @property
    def observed(self) -> bool:
        return self._latest is not None

    def now(self) -> datetime:
        if self.mode == "replay" and self._latest is not None:
            return self._latest
        return datetime.now(UTC)

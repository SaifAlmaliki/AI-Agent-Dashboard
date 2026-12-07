from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from rca.core.models import AlarmEvent, DerivedSource, Stop, stop_id
from rca.core.template import StackerTemplate
from rca.detect.state import StackerView

ALARM_LOOKBACK = timedelta(seconds=120)
FIRST_ALARM_LEAD = timedelta(seconds=5)


@dataclass(frozen=True)
class StopChange:
    kind: Literal["started", "updated", "ended"]
    stop: Stop


class StopDetector:
    """Turns tracker views and alarm events into stop changes, one open stop per stacker.

    A stop starts when the tracker says `stopped` and ends at the next PackML Execute (or, with no
    PackML ever seen, when a cut counter advances). Staleness never starts or ends a stop; a stale
    gap while one is open only sets `data_gap`. Alarm context comes from a small per-stacker buffer
    of non-ignored `alarm`-class activations that reaches back 120 s before the open stop.
    """

    def __init__(self, template: StackerTemplate) -> None:
        self._template = template
        self._stall = timedelta(seconds=template.counter_stall_s)
        self._open: dict[int, Stop] = {}
        self._alarms: dict[int, list[tuple[datetime, str]]] = {}

    def open_stop(self, stacker: int) -> Stop | None:
        return self._open.get(stacker)

    def seed_open(self, stop: Stop) -> None:
        if stop.ended_at is not None:
            raise ValueError("seed_open needs a stop that has not ended")
        self._open[stop.stacker] = stop

    def update(self, view: StackerView, now: datetime, source: DerivedSource) -> list[StopChange]:
        stop = self._open.get(view.stacker)
        changes = self._begin(view, now, source) if stop is None else self._follow(stop, view)
        self._prune(view.stacker, now)
        return changes

    def alarm(self, event: AlarmEvent) -> list[StopChange]:
        if (
            event.alert_type != "alarm"
            or event.state != "active"
            or self._template.ignore_reason(event.alert_number, event.text) is not None
        ):
            return []
        self._alarms.setdefault(event.stacker, []).append((event.timestamp, event.text))
        self._prune(event.stacker, event.timestamp)
        stop = self._open.get(event.stacker)
        return [] if stop is None else self._settle(stop, self._revise(stop))

    def _begin(self, view: StackerView, now: datetime, source: DerivedSource) -> list[StopChange]:
        if view.status != "stopped":
            return []
        started_at = self._started_at(view, now)
        stop = self._revise(
            Stop(
                id=stop_id(view.stacker, started_at),
                stacker=view.stacker,
                started_at=started_at,
                packml_state=view.packml_state,
                packml_mode=view.packml_mode,
                source=source,
            ),
            manual=self._is_manual(view),
        )
        self._open[view.stacker] = stop
        return [StopChange("started", stop)]

    def _follow(self, stop: Stop, view: StackerView) -> list[StopChange]:
        changes: dict = {
            "manual": stop.manual or self._is_manual(view),
            "data_gap": stop.data_gap or view.stale,
        }
        ended_at = self._ended_at(stop, view)
        if ended_at is not None:
            duration = (ended_at - stop.started_at).total_seconds()
            changes |= {
                "ended_at": ended_at,
                "duration_s": duration,
                "short": duration < self._template.stop_min_s,
            }
        return self._settle(stop, self._revise(stop, **changes))

    def _started_at(self, view: StackerView, now: datetime) -> datetime:
        if view.has_packml:
            return view.packml_state_at or now
        if view.newest_counter_change is not None:
            return view.newest_counter_change + self._stall
        return now

    def _ended_at(self, stop: Stop, view: StackerView) -> datetime | None:
        if (
            view.packml_state in self._template.packml.running
            and view.packml_state_at is not None
            and view.packml_state_at > stop.started_at
        ):
            return view.packml_state_at
        if (
            not view.has_packml
            and view.newest_counter_change is not None
            and view.newest_counter_change > stop.started_at
        ):
            return view.newest_counter_change
        return None

    def _is_manual(self, view: StackerView) -> bool:
        return view.packml_mode in self._template.packml.suspended_modes

    def _revise(self, stop: Stop, **changes) -> Stop:
        revised = stop.model_copy(update=changes)
        first_alarm, alarm_count = self._alarm_context(revised)
        return revised.model_copy(update={"first_alarm": first_alarm, "alarm_count": alarm_count})

    def _alarm_context(self, stop: Stop) -> tuple[str | None, int]:
        entries = self._alarms.get(stop.stacker, [])
        window_start = stop.started_at - ALARM_LOOKBACK
        first_window_end = stop.started_at + FIRST_ALARM_LEAD
        first = min(
            (e for e in entries if window_start <= e[0] <= first_window_end),
            key=lambda e: e[0],
            default=None,
        )
        count = sum(
            1
            for ts, _ in entries
            if ts >= window_start and (stop.ended_at is None or ts <= stop.ended_at)
        )
        return (first[1] if first else None), count

    def _settle(self, old: Stop, new: Stop) -> list[StopChange]:
        if new.ended_at is not None:
            del self._open[new.stacker]
            return [StopChange("ended", new)]
        if new == old:
            return []
        self._open[new.stacker] = new
        return [StopChange("updated", new)]

    def _prune(self, stacker: int, reference: datetime) -> None:
        entries = self._alarms.get(stacker)
        if not entries:
            return
        stop = self._open.get(stacker)
        cutoff = (stop.started_at if stop is not None else reference) - ALARM_LOOKBACK
        self._alarms[stacker] = [e for e in entries if e[0] >= cutoff]

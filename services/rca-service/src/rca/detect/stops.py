from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, NamedTuple

from rca.core.clock import ALARM_LATE_MAX, MAX_SKEW
from rca.core.models import AlarmEvent, DerivedSource, Stop, stop_id
from rca.core.template import StackerTemplate
from rca.detect.state import StackerView

ALARM_LOOKBACK = timedelta(seconds=120)
FIRST_ALARM_LEAD = timedelta(seconds=5)
# An alarm is stamped at most ALARM_LATE_MAX before its gateway time; the stacker's newest data
# time, which the stop's window is measured on, may be MAX_SKEW ahead of the gateway time. An alarm
# can reach a stop's window up to ALARM_LOOKBACK before the stop's start.
LATE_ALARM_REACH = ALARM_LATE_MAX + MAX_SKEW
LATE_ALARM_WINDOW = LATE_ALARM_REACH + ALARM_LOOKBACK


@dataclass(frozen=True)
class StopChange:
    """`updated` may carry an ended stop: a late alarm stamped inside a stop that has already
    ended revises it (`ended_at` is set), for up to `LATE_ALARM_WINDOW` of that stacker's data
    time."""

    kind: Literal["started", "updated", "ended"]
    stop: Stop


class _Activation(NamedTuple):
    """Field order is the tie-break order for alarms with the same time."""

    timestamp: datetime
    alert_number: int
    text: str


class StopDetector:
    """Turns tracker views and alarm events into stop changes, one open stop per stacker.

    A stop starts when the tracker says `stopped` and ends at the next PackML Execute (or, with no
    PackML ever seen, when a cut counter advances). Staleness never starts or ends a stop; a stale
    gap while one is open only sets `data_gap`. Times come from the data, never from detection
    time.

    Alarm context comes from a per-stacker buffer of non-ignored `alarm`-class activations, one
    per (alarm number, time): the PLC re-reports an activation again and again, and a re-report
    adds nothing. An alarm belongs to a stop by its own timestamp (from 120 s before the start to
    the end), whenever it arrives. The PLC delivers alarms up to `ALARM_LATE_MAX_S` late, so every
    stop stays open to them for `LATE_ALARM_WINDOW` of its stacker's data time after it ended (a
    late alarm then emits `updated` for that stop), and the buffer keeps activations for as long,
    so one stamped shortly before a stop's start still becomes its first alarm when it arrives
    after the stop (or the stop's state point) did. Pruning follows the stacker's newest data time.
    """

    def __init__(self, template: StackerTemplate) -> None:
        self._template = template
        self._stall = timedelta(seconds=template.counter_stall_s)
        self._open: dict[int, Stop] = {}
        self._ended: dict[int, list[Stop]] = {}
        self._alarms: dict[int, list[_Activation]] = {}
        self._newest: dict[int, datetime] = {}
        self._released: list[Stop] = []

    def take_released(self) -> list[Stop]:
        """The ended stops that stopped accepting late alarms since the last call, each once, in
        the revision they ended with. This is the one rule for when a stop is final (after
        `LATE_ALARM_WINDOW` of its stacker's data time): whoever keeps state for a stop (the
        incident builder) drops it on this signal instead of timing it out on its own."""
        released, self._released = self._released, []
        return released

    def update(self, view: StackerView, now: datetime, source: DerivedSource) -> list[StopChange]:
        """`now` is the source clock; start and end times never use it."""
        stop = self._open.get(view.stacker)
        changes = self._begin(view, source) if stop is None else self._follow(stop, view)
        if view.last_seen is not None:
            self._observe(view.stacker, view.last_seen)
        return changes

    def alarm(self, event: AlarmEvent) -> list[StopChange]:
        stacker = event.stacker
        self._observe(stacker, event.timestamp)
        if (
            event.alert_type != "alarm"
            or event.state != "active"
            or self._template.ignore_reason(event.alert_number, event.text) is not None
        ):
            return []
        entries = self._alarms.setdefault(stacker, [])
        activation = _Activation(event.timestamp, event.alert_number, event.text)
        known = next(
            (i for i, e in enumerate(entries) if e[:2] == activation[:2]),
            None,
        )
        if known is None:
            entries.append(activation)
        elif activation.text < entries[known].text:
            entries[known] = activation
        else:
            return []
        changes: list[StopChange] = []
        stop = self._open.get(stacker)
        if stop is not None:
            changes += self._settle(stop, self._revise(stop))
        ended = self._ended.setdefault(stacker, [])
        for index, old in enumerate(ended):
            revised = self._revise(old)
            if revised != old:
                ended[index] = revised
                changes.append(StopChange("updated", revised))
        return changes

    def _begin(self, view: StackerView, source: DerivedSource) -> list[StopChange]:
        if view.status != "stopped":
            return []
        started_at = self._started_at(view)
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

    def _started_at(self, view: StackerView) -> datetime:
        if view.has_packml:
            started_at = view.packml_state_since
        elif view.newest_counter_change is not None:
            started_at = view.newest_counter_change + self._stall
        else:
            started_at = None
        if started_at is None:
            raise RuntimeError(
                f"stacker {view.stacker} is stopped but has no data time to start at"
            )
        return started_at

    def _ended_at(self, stop: Stop, view: StackerView) -> datetime | None:
        if (
            view.packml_state in self._template.packml.running
            and view.packml_state_since is not None
            and view.packml_state_since > stop.started_at
        ):
            return view.packml_state_since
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
            (e for e in entries if window_start <= e.timestamp <= first_window_end), default=None
        )
        count = sum(
            1
            for e in entries
            if e.timestamp >= window_start
            and (stop.ended_at is None or e.timestamp <= stop.ended_at)
        )
        return (first.text if first else None), count

    def _settle(self, old: Stop, new: Stop) -> list[StopChange]:
        if new.ended_at is not None:
            del self._open[new.stacker]
            self._ended.setdefault(new.stacker, []).append(new)
            return [StopChange("ended", new)]
        if new == old:
            return []
        self._open[new.stacker] = new
        return [StopChange("updated", new)]

    def _observe(self, stacker: int, data_time: datetime) -> None:
        newest = max(data_time, self._newest.get(stacker, data_time))
        self._newest[stacker] = newest
        held: list[Stop] = []
        for stop in self._ended.get(stacker, []):
            if stop.ended_at is not None and newest <= stop.ended_at + LATE_ALARM_WINDOW:
                held.append(stop)
            else:
                self._released.append(stop)
        self._ended[stacker] = held
        entries = self._alarms.get(stacker)
        if entries:
            open_stop = self._open.get(stacker)
            anchors = [s.started_at for s in (open_stop, *held) if s is not None]
            cutoff = min(newest - LATE_ALARM_WINDOW, min(anchors, default=newest) - ALARM_LOOKBACK)
            self._alarms[stacker] = [e for e in entries if e.timestamp >= cutoff]

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from rca.core.clock import SourceClock, trusted_time
from rca.core.models import (
    AlarmEvent,
    BusEvent,
    ModeEvent,
    StackerState,
    StackerStatus,
    TagBatch,
    TagPoint,
)
from rca.core.template import StackerTemplate
from rca.ingest.store import StateInputs, stacker_of


def _as_int(value: float | str | bool) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return int(number) if number.is_integer() else None


@dataclass
class _Record:
    packml_state: int | None = None
    packml_state_at: datetime | None = None
    packml_state_since: datetime | None = None
    packml_mode: int | None = None
    packml_mode_at: datetime | None = None
    counters: dict[str, tuple[float | str | bool, datetime]] = field(default_factory=dict)
    last_mode: ModeEvent | None = None
    alarms: dict[int, AlarmEvent] = field(default_factory=dict)
    last_seen: datetime | None = None
    status: StackerStatus = "unconfirmed"
    since: datetime | None = None
    reported: StackerState | None = None

    def see(self, ts: datetime) -> None:
        if self.last_seen is None or ts > self.last_seen:
            self.last_seen = ts


@dataclass(frozen=True)
class StackerView:
    """What the stop detector needs from one stacker record at a given time."""

    stacker: int
    status: StackerStatus
    stale: bool
    packml_state: int | None
    packml_state_at: datetime | None
    packml_state_since: datetime | None
    packml_mode: int | None
    newest_counter_change: datetime | None
    has_packml: bool
    last_seen: datetime | None


class StateTracker:
    """Tracks running / stopped / suspended / unconfirmed per stacker from the event stream.

    Signal priority: PackML state if one has been seen, else the cut-counter fallback, else
    unconfirmed. A stacker silent for longer than `freshness_s` is unconfirmed regardless.
    PackML rule: a stopped state is `stopped` in any mode, a suspended state is `suspended`
    in any mode, and Execute is `suspended` only while the mode is in `suspended_modes`.

    The tracker is the API's consumer of the bus: `apply()` calls `clock.observe()` with the
    time of every event it sees, so in replay mode the source clock follows the stream.
    `apply()` and `tick()` return only the states that differ from the state last returned
    for that stacker (ignoring `last_seen`), and `warm()` seeds that baseline silently.
    """

    def __init__(self, template: StackerTemplate, freshness_s: int, clock: SourceClock) -> None:
        self._template = template
        self._freshness = timedelta(seconds=freshness_s)
        self._stall = timedelta(seconds=template.counter_stall_s)
        self._clock = clock
        self._records: dict[int, _Record] = {}

    def use_clock(self, clock: SourceClock) -> None:
        self._clock = clock

    def apply(self, event: BusEvent) -> list[StackerState]:
        touched: dict[int, datetime] = {}
        if isinstance(event, TagBatch):
            for point in event.items:
                stacker = stacker_of(point.asset_path)
                if stacker is not None and self._in_range(stacker):
                    self._clock.observe(trusted_time(point.timestamp, point.gateway_ts))
                    self._apply_point(self._record(stacker), point)
                    touched[stacker] = max(point.timestamp, touched.get(stacker, point.timestamp))
        elif self._in_range(event.stacker):
            self._clock.observe(event.timestamp)
            record = self._record(event.stacker)
            if isinstance(event, AlarmEvent):
                self._apply_alarm(record, event)
            else:
                self._apply_mode(record, event)
            touched[event.stacker] = event.timestamp
        return self._refresh(touched)

    def tick(self) -> list[StackerState]:
        now = self._clock.now()
        return self._refresh({stacker: now for stacker in self._records})

    def snapshot(self) -> list[StackerState]:
        return [self._state(n) for n in range(1, self._template.stacker_count + 1)]

    def view(self, stacker: int, now: datetime) -> StackerView:
        record = self._records.get(stacker)
        if record is None:
            record = _Record()
        return StackerView(
            stacker=stacker,
            status=self._evaluate(record, now),
            stale=self._is_stale(record, now),
            packml_state=record.packml_state,
            packml_state_at=record.packml_state_at,
            packml_state_since=record.packml_state_since,
            packml_mode=record.packml_mode,
            newest_counter_change=_newest_counter_change(record),
            has_packml=record.packml_state is not None,
            last_seen=record.last_seen,
        )

    def warm(self, stacker: int, inputs: StateInputs) -> list[StackerState]:
        """Merge what the store knows into the record, newer timestamp wins, so a re-warm after a
        bus outage never rolls back a newer in-memory value. Returns the state if it changed
        from the one last reported (nothing listens at startup; a re-warm broadcasts it)."""
        if not self._in_range(stacker):
            return []
        record = self._record(stacker)
        self._merge(record, inputs)
        if inputs.last_seen is not None:
            self._clock.observe(inputs.last_seen)
        now = self._clock.now()
        status = self._evaluate(record, now)
        if status != record.status or record.since is None:
            record.since = self._warm_since(record, now)
        record.status = status
        state = self._build(stacker, record)
        changed = _differs(state, record.reported)
        record.reported = state
        return [state] if changed else []

    def _merge(self, record: _Record, inputs: StateInputs) -> None:
        if inputs.packml_state is not None and (
            record.packml_state is None
            or inputs.packml_state_at is None
            or _newer(inputs.packml_state_at, record.packml_state_at)
        ):
            self._enter_packml_state(record, inputs.packml_state, inputs.packml_state_at)
        if inputs.packml_mode is not None and (
            record.packml_mode is None
            or inputs.packml_mode_at is None
            or _newer(inputs.packml_mode_at, record.packml_mode_at)
        ):
            record.packml_mode = inputs.packml_mode
            record.packml_mode_at = inputs.packml_mode_at
        for tag, (value, changed_at) in inputs.counters.items():
            current = record.counters.get(tag)
            if current is None or (value != current[0] and changed_at >= current[1]):
                record.counters[tag] = (value, changed_at)
        if inputs.last_mode is not None and (
            record.last_mode is None or inputs.last_mode.timestamp >= record.last_mode.timestamp
        ):
            record.last_mode = inputs.last_mode
        for number, stored in inputs.active_alarms.items():
            current_alarm = record.alarms.get(number)
            if current_alarm is None or stored.timestamp >= current_alarm.timestamp:
                record.alarms[number] = stored
        if inputs.last_seen is not None:
            record.see(inputs.last_seen)

    def _in_range(self, stacker: int) -> bool:
        return 1 <= stacker <= self._template.stacker_count

    def _record(self, stacker: int) -> _Record:
        record = self._records.get(stacker)
        if record is None:
            record = self._records[stacker] = _Record()
            record.reported = self._build(stacker, record)
        return record

    def _apply_point(self, record: _Record, point: TagPoint) -> None:
        record.see(trusted_time(point.timestamp, point.gateway_ts))
        packml = self._template.packml
        if point.tag == packml.state_tag:
            number = _as_int(point.value)
            if number is not None and _newer(point.timestamp, record.packml_state_at):
                self._enter_packml_state(record, number, point.timestamp)
        elif point.tag == packml.mode_tag:
            number = _as_int(point.value)
            if number is not None and _newer(point.timestamp, record.packml_mode_at):
                record.packml_mode, record.packml_mode_at = number, point.timestamp
        elif point.tag in self._template.counter_tags:
            previous = record.counters.get(point.tag)
            if previous is None:
                record.counters[point.tag] = (point.value, point.timestamp)
            elif point.timestamp >= previous[1] and point.value != previous[0]:
                record.counters[point.tag] = (point.value, point.timestamp)

    @staticmethod
    def _apply_alarm(record: _Record, event: AlarmEvent) -> None:
        record.see(event.timestamp)
        latest = record.alarms.get(event.alert_number)
        if latest is None or event.timestamp >= latest.timestamp:
            record.alarms[event.alert_number] = event

    @staticmethod
    def _apply_mode(record: _Record, event: ModeEvent) -> None:
        record.see(event.timestamp)
        if event.state != "activated":
            return
        if record.last_mode is None or event.timestamp >= record.last_mode.timestamp:
            record.last_mode = event

    def _refresh(self, touched: dict[int, datetime]) -> list[StackerState]:
        now = self._clock.now()
        changed: list[StackerState] = []
        for stacker, at in sorted(touched.items()):
            record = self._records[stacker]
            status = self._evaluate(record, now)
            if status != record.status:
                record.status, record.since = status, at
            state = self._build(stacker, record)
            if _differs(state, record.reported):
                record.reported = state
                changed.append(state)
        return changed

    def _evaluate(self, record: _Record, now: datetime) -> StackerStatus:
        if self._is_stale(record, now):
            return "unconfirmed"
        packml = self._template.packml
        if record.packml_state is not None:
            if record.packml_state not in {*packml.running, *packml.stopped, *packml.suspended}:
                return "unconfirmed"
            if record.packml_state in packml.suspended:
                return "suspended"
            if record.packml_state in packml.running:
                return "suspended" if record.packml_mode in packml.suspended_modes else "running"
            return "stopped"
        newest_change = _newest_counter_change(record)
        if newest_change is not None:
            if now - newest_change > self._stall:
                return "stopped"
            if record.last_mode is not None and record.last_mode.mode != "automatic":
                return "suspended"
            return "running"
        return "unconfirmed"

    def _enter_packml_state(self, record: _Record, number: int, at: datetime | None) -> None:
        """Take a PackML state; `packml_state_since` moves only when the state moves to another
        group (running / stopped / suspended, or another unknown number), so repeated points,
        stopped -> stopped changes and a warm from the store never shift it."""
        if (
            record.packml_state is None
            or record.packml_state_since is None
            or self._packml_group(number) != self._packml_group(record.packml_state)
        ):
            record.packml_state_since = at
        record.packml_state, record.packml_state_at = number, at

    def _packml_group(self, number: int) -> str | int:
        packml = self._template.packml
        for name, members in (
            ("running", packml.running),
            ("stopped", packml.stopped),
            ("suspended", packml.suspended),
        ):
            if number in members:
                return name
        return number

    def _is_stale(self, record: _Record, now: datetime) -> bool:
        return record.last_seen is None or now - record.last_seen > self._freshness

    def _warm_since(self, record: _Record, now: datetime) -> datetime | None:
        if record.last_seen is not None and self._is_stale(record, now):
            return now
        if record.packml_state is not None:
            return record.packml_state_at
        if record.status == "suspended" and record.last_mode is not None:
            return record.last_mode.timestamp
        return _newest_counter_change(record)

    def _build(self, stacker: int, record: _Record) -> StackerState:
        active = [a for a in record.alarms.values() if a.state == "active"]
        top = max(
            (a for a in active if a.alert_type == "alarm"),
            key=lambda a: a.timestamp,
            default=None,
        )
        return StackerState(
            stacker=stacker,
            status=record.status,
            since=record.since,
            packml_state=record.packml_state,
            packml_mode=record.packml_mode,
            active_alarms=len(active),
            top_alarm=top.text if top else None,
            last_seen=record.last_seen,
        )

    def _state(self, stacker: int) -> StackerState:
        record = self._records.get(stacker)
        return self._build(stacker, record if record is not None else _Record())


def _newest_counter_change(record: _Record) -> datetime | None:
    return max((changed_at for _, changed_at in record.counters.values()), default=None)


def _newer(ts: datetime, current: datetime | None) -> bool:
    return current is None or ts >= current


def _differs(new: StackerState, old: StackerState | None) -> bool:
    return old is None or new.model_copy(update={"last_seen": None}) != old.model_copy(
        update={"last_seen": None}
    )

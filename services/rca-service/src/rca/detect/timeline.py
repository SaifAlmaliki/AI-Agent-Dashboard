"""The incident timeline: stops, PackML changes, modes, alarms and anomalies around an incident
on one time axis. Pure; the API reads the data and hands it over."""

from datetime import datetime, timedelta
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict

from rca.core.models import AlarmEvent, Anomaly, Incident, ModeEvent, Stop, TagPoint
from rca.core.template import DEFAULT_STATION, PackmlMap, StackerTemplate

LEAD = timedelta(minutes=10)
TAIL = timedelta(minutes=2)


class TimelineItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: Literal["packml", "mode", "alarm", "anomaly", "stop"]
    at: AwareDatetime
    until: AwareDatetime | None = None
    station: str
    label: str
    code: int | None = None
    alert_type: Literal["alarm", "warning", "info"] | None = None
    alarm_state: Literal["active", "reset"] | None = None
    tag: str | None = None
    ignored: bool = False
    # PackML items only: the option-A status (the grid's colour), None for an unknown state.
    status: Literal["running", "stopped", "suspended"] | None = None


def timeline_window(incident: Incident, now: datetime) -> tuple[datetime, datetime]:
    return incident.started_at - LEAD, (incident.ended_at or now) + TAIL


def _packml_number(point: TagPoint) -> int | None:
    return None if isinstance(point.value, bool | str) else int(point.value)


def _packml_items(
    points: list[TagPoint],
    before: TagPoint | None,
    mode_points: list[TagPoint],
    mode_before: TagPoint | None,
    packml: PackmlMap,
    start: datetime,
    end: datetime,
) -> list[TimelineItem]:
    """One item per change of the PackML state or of its status (a mode change can turn Execute
    into suspended and back); it lasts until the next change or `end`. `before` / `mode_before`
    are the newest points older than the window: their values are the ones the window opens
    with, unless a point already sits at the window start."""
    state = None if before is None else _packml_number(before)
    mode = None if mode_before is None else _packml_number(mode_before)
    steps = sorted(
        [(p.timestamp, 0, _packml_number(p)) for p in points]
        + [(p.timestamp, 1, _packml_number(p)) for p in mode_points],
        key=lambda step: step[0],
    )
    changes: list[tuple[datetime, int, str]] = []

    def emit(at: datetime) -> None:
        if state is None:
            return
        status = packml.status(state, mode)
        if changes and changes[-1][0] == at:
            changes.pop()
        if not changes or changes[-1][1:] != (state, status):
            changes.append((at, state, status))

    if state is not None and (not steps or steps[0][0] > start):
        emit(start)
    for index, (at, kind, value) in enumerate(steps):
        if value is not None:
            if kind == 0:
                state = value
            else:
                mode = value
        if index + 1 == len(steps) or steps[index + 1][0] != at:
            emit(at)
    if not changes:
        return []
    untils = [at for at, _, _ in changes[1:]] + [end]
    return [
        TimelineItem(
            kind="packml",
            at=at,
            until=until,
            station=DEFAULT_STATION,
            label=f"PackML state {state}",
            code=state,
            status=None if status == "unconfirmed" else status,
        )
        for (at, state, status), until in zip(changes, untils, strict=True)
    ]


def _mode_station(mode: ModeEvent, template: StackerTemplate) -> str:
    last = mode.asset_path.rsplit("/", 1)[-1]
    known = {rule.code for rule in template.stations}
    return last if last in known else DEFAULT_STATION


def _alarm_item(alarm: AlarmEvent, ignored: bool) -> TimelineItem:
    return TimelineItem(
        kind="alarm",
        at=alarm.timestamp,
        station=alarm.station,
        label=alarm.text,
        code=alarm.alert_number,
        alert_type=alarm.alert_type,
        alarm_state=alarm.state,
        ignored=ignored,
    )


def build_timeline(
    incident: Incident,
    stops: list[Stop],
    anomalies: list[Anomaly],
    packml_points: list[TagPoint],
    modes: list[ModeEvent],
    alarms: list[AlarmEvent],
    template: StackerTemplate,
    now: datetime,
    *,
    show_ignored: bool,
    show_info: bool,
    packml_before: TagPoint | None = None,
    packml_mode_before: TagPoint | None = None,
) -> tuple[datetime, datetime, list[TimelineItem]]:
    """The window `[first stop - 10 min, (end or now) + 2 min]` and its items, oldest first.
    Alarms the template ignores are shown iff `show_ignored` (whatever their type); the other
    `info` alarms iff `show_info`. `packml_points` holds the state and mode tag points of the
    window; `packml_before` / `packml_mode_before` are the newest ones before it, so the lane
    does not start empty when the state last changed earlier and Execute is judged in the mode
    in effect (`PackmlMap.status`, the state tracker's rule)."""
    start, end = timeline_window(incident, now)
    packml = template.packml
    items = _packml_items(
        [p for p in packml_points if p.tag == packml.state_tag],
        packml_before,
        [p for p in packml_points if p.tag == packml.mode_tag],
        packml_mode_before,
        packml,
        start,
        end,
    )
    items += [
        TimelineItem(
            kind="stop",
            at=stop.started_at,
            until=stop.ended_at,
            station=DEFAULT_STATION,
            label="Stop" if stop.first_alarm is None else f"Stop: {stop.first_alarm}",
            code=stop.packml_state,
        )
        for stop in stops
    ]
    items += [
        TimelineItem(
            kind="anomaly",
            at=a.started_at,
            until=a.ended_at,
            station=template.station_for_tag(a.tag),
            label=f"{a.tag} {a.direction} ({a.detector})",
            tag=a.tag,
        )
        for a in anomalies
    ]
    items += [
        TimelineItem(
            kind="mode",
            at=m.timestamp,
            station=_mode_station(m, template),
            label=f"{m.mode} {m.state}",
        )
        for m in modes
    ]
    for alarm in alarms:
        ignored = template.ignore_reason(alarm.alert_number, alarm.text) is not None
        # an ignored alarm is shown by `show_ignored` alone, whatever its type
        if not (show_ignored if ignored else show_info or alarm.alert_type != "info"):
            continue
        items.append(_alarm_item(alarm, ignored))
    items.sort(key=lambda item: item.at)  # stable: ties stay packml, stop, anomaly, mode, alarm
    return start, end, items

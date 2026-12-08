"""The incident timeline: stops, PackML changes, modes, alarms and anomalies around an incident
on one time axis. Pure; the API reads the data and hands it over."""

from datetime import datetime, timedelta
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict

from rca.core.models import AlarmEvent, Anomaly, Incident, ModeEvent, Stop, TagPoint
from rca.core.template import DEFAULT_STATION, StackerTemplate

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


def timeline_window(incident: Incident, now: datetime) -> tuple[datetime, datetime]:
    return incident.started_at - LEAD, (incident.ended_at or now) + TAIL


def _packml_items(points: list[TagPoint], end: datetime) -> list[TimelineItem]:
    """One item per change of the PackML state; it lasts until the next change or `end`."""
    changes: list[tuple[datetime, int]] = []
    for point in sorted(points, key=lambda p: p.timestamp):
        if isinstance(point.value, bool | str):
            continue
        state = int(point.value)
        if not changes or changes[-1][1] != state:
            changes.append((point.timestamp, state))
    if not changes:
        return []
    untils = [at for at, _ in changes[1:]] + [end]
    return [
        TimelineItem(
            kind="packml",
            at=at,
            until=until,
            station=DEFAULT_STATION,
            label=f"PackML state {state}",
            code=state,
        )
        for (at, state), until in zip(changes, untils, strict=True)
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
) -> tuple[datetime, datetime, list[TimelineItem]]:
    """The window `[first stop - 10 min, (end or now) + 2 min]` and its items, oldest first.
    Alarms the template ignores are left out unless `show_ignored`, `info` alarms unless
    `show_info`."""
    start, end = timeline_window(incident, now)
    items = _packml_items(packml_points, end)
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
        if (ignored and not show_ignored) or (alarm.alert_type == "info" and not show_info):
            continue
        items.append(_alarm_item(alarm, ignored))
    items.sort(key=lambda item: item.at)  # stable: ties stay packml, stop, anomaly, mode, alarm
    return start, end, items

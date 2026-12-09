from typing import Annotated, Literal

from pydantic import AwareDatetime, StringConstraints

from rca.core.app_model import AppModel, FrozenModel
from rca.core.models import AlarmEvent, Anomaly, Incident, StackerState, Stop
from rca.detect.timeline import TimelineItem
from rca.ingest.store import TagInfo


class Ready(FrozenModel):
    db: bool
    bus: bool | None  # null when the twin is disabled (no bus)


class Meta(FrozenModel):
    source_mode: Literal["live", "replay"]
    overview_stackers: list[int]
    rca_stackers: list[int]
    freshness_s: int
    version: str
    now: AwareDatetime
    server_now: AwareDatetime  # wall clock of this server, to judge detect_last_seen against
    detect_last_seen: AwareDatetime | None  # wall clock; null until rca-detect has been heard


class StackerSummary(FrozenModel):
    number: int
    path: str
    in_rca_scope: bool
    state: StackerState


class AssetOverview(FrozenModel):
    area_code: str
    area_name: str
    stackers: list[StackerSummary]


class StationSummary(FrozenModel):
    code: str
    name: str
    path: str
    tags: list[TagInfo]


class StackerDetail(FrozenModel):
    number: int
    path: str
    state: StackerState
    stations: list[StationSummary]


class StackerAlarmCount(FrozenModel):
    stacker: int
    count: int


class JournalAlarm(AlarmEvent):
    ignored: bool
    ignore_reason: str | None


class IncidentDetail(FrozenModel):
    incident: Incident
    stops: list[Stop]
    anomalies: list[Anomaly]
    timeline: list[TimelineItem]
    window_start: AwareDatetime
    window_end: AwareDatetime
    truncated: bool  # a read hit its cap: the window's alarms or anomalies are not all here


class DismissRequest(AppModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]

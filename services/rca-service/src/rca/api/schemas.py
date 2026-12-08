from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints

from rca.core.models import AlarmEvent, Anomaly, Incident, StackerState, Stop
from rca.detect.timeline import TimelineItem
from rca.ingest.store import TagInfo


class _Out(BaseModel):
    model_config = ConfigDict(frozen=True)


class Ready(_Out):
    db: bool
    bus: bool | None  # null when the twin is disabled (no bus)


class Meta(_Out):
    source_mode: Literal["live", "replay"]
    overview_stackers: list[int]
    rca_stackers: list[int]
    freshness_s: int
    version: str
    now: AwareDatetime
    detect_last_seen: AwareDatetime | None  # wall clock; null until rca-detect has been heard


class StackerSummary(_Out):
    number: int
    path: str
    in_rca_scope: bool
    state: StackerState


class AssetOverview(_Out):
    area_code: str
    area_name: str
    stackers: list[StackerSummary]


class StationSummary(_Out):
    code: str
    name: str
    path: str
    tags: list[TagInfo]


class StackerDetail(_Out):
    number: int
    path: str
    state: StackerState
    stations: list[StationSummary]


class StackerAlarmCount(_Out):
    stacker: int
    count: int


class JournalAlarm(AlarmEvent):
    ignored: bool
    ignore_reason: str | None


class IncidentDetail(_Out):
    incident: Incident
    stops: list[Stop]
    anomalies: list[Anomaly]
    timeline: list[TimelineItem]
    window_start: AwareDatetime
    window_end: AwareDatetime
    truncated: bool  # a read hit its cap: the window's alarms or anomalies are not all here


class DismissRequest(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]

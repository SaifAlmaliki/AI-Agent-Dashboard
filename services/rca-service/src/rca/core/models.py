from datetime import UTC, datetime
from typing import Annotated, Literal, TypeGuard
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

Quality = Literal["good", "uncertain", "bad"]
Source = Literal["mqtt", "opcua", "replay"]
StackerStatus = Literal["running", "stopped", "suspended", "unconfirmed"]
DerivedSource = Literal["live", "replay"]
IncidentStatus = Literal["open", "resolved", "dismissed"]
DetectorName = Literal["zscore", "ewma", "threshold"]

STOP_NAMESPACE = uuid5(NAMESPACE_URL, "urn:blyzk:twin:stop")
INCIDENT_NAMESPACE = uuid5(NAMESPACE_URL, "urn:blyzk:twin:incident")
ANOMALY_NAMESPACE = uuid5(NAMESPACE_URL, "urn:blyzk:twin:anomaly")


def derived_source(source: Source) -> DerivedSource:
    return "replay" if source == "replay" else "live"


def _utc_iso(ts: datetime) -> str:
    return ts.astimezone(UTC).isoformat()


def stop_id(stacker: int, started_at: datetime) -> UUID:
    return uuid5(STOP_NAMESPACE, f"{stacker}|{_utc_iso(started_at)}")


def incident_id(stacker: int, first_stop_started_at: datetime) -> UUID:
    return uuid5(INCIDENT_NAMESPACE, f"{stacker}|{_utc_iso(first_stop_started_at)}")


def anomaly_id(stacker: int, tag: str, detector: DetectorName, started_at: datetime) -> UUID:
    return uuid5(ANOMALY_NAMESPACE, f"{stacker}|{tag}|{detector}|{_utc_iso(started_at)}")


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class TagPoint(_Frozen):
    asset_path: str
    tag: str
    value: float | str | bool
    unit: str | None
    quality: Quality
    timestamp: AwareDatetime
    gateway_ts: AwareDatetime
    source: Source
    raw_key: str
    clock_skew: bool = False


class AlarmEvent(_Frozen):
    kind: Literal["alarm"] = "alarm"
    asset_path: str
    stacker: int
    station: str
    alert_number: int
    alert_type: Literal["alarm", "warning", "info"]
    text: str
    state: Literal["active", "reset"]
    timestamp: AwareDatetime
    event_id: str
    source: Source


class ModeEvent(_Frozen):
    kind: Literal["mode"] = "mode"
    asset_path: str
    stacker: int
    mode: str
    state: Literal["activated", "deactivated"]
    timestamp: AwareDatetime
    source: Source


class TagBatch(_Frozen):
    kind: Literal["tags"] = "tags"
    items: list[TagPoint]


class StackerState(_Frozen):
    stacker: int
    status: StackerStatus
    since: AwareDatetime | None
    packml_state: int | None
    packml_mode: int | None
    active_alarms: int
    top_alarm: str | None
    last_seen: AwareDatetime | None


class Stop(_Frozen):
    id: UUID
    stacker: int
    started_at: AwareDatetime
    ended_at: AwareDatetime | None = None
    duration_s: float | None = None
    packml_state: int | None
    packml_mode: int | None
    manual: bool = False
    first_alarm: str | None = None
    alarm_count: int = 0
    short: bool = False
    data_gap: bool = False
    source: DerivedSource
    incident_id: UUID | None = None


class Incident(_Frozen):
    id: UUID
    stacker: int
    title: str
    started_at: AwareDatetime
    ended_at: AwareDatetime | None
    downtime_s: float
    stop_count: int
    manual: bool
    status: IncidentStatus
    dismissed_by: str | None = None
    dismissed_by_sub: str | None = None
    dismissed_at: AwareDatetime | None = None
    dismiss_reason: str | None = None
    source: DerivedSource
    created_at: AwareDatetime | None = None
    updated_at: AwareDatetime | None = None


class Anomaly(_Frozen):
    id: UUID
    stacker: int
    asset_path: str
    tag: str
    detector: DetectorName
    started_at: AwareDatetime
    ended_at: AwareDatetime | None = None
    peak: float
    score: float
    direction: Literal["high", "low"]
    source: DerivedSource


class IncidentEvent(_Frozen):
    kind: Literal["incident"] = "incident"
    asset_path: str
    item: Incident


class AnomalyEvent(_Frozen):
    kind: Literal["anomaly"] = "anomaly"
    item: Anomaly


class HeartbeatEvent(_Frozen):
    kind: Literal["heartbeat"] = "heartbeat"
    sent_at: AwareDatetime
    live: bool = True  # False while rca-detect is still catching up: it is not detecting yet


BusEvent = Annotated[TagBatch | AlarmEvent | ModeEvent, Field(discriminator="kind")]
DerivedEvent = IncidentEvent | AnomalyEvent
BusMessage = Annotated[
    TagBatch | AlarmEvent | ModeEvent | IncidentEvent | AnomalyEvent | HeartbeatEvent,
    Field(discriminator="kind"),
]


def is_raw_event(message: BusMessage) -> TypeGuard[TagBatch | AlarmEvent | ModeEvent]:
    """Raw plant events, as opposed to what rca-detect derives from them or its heartbeat."""
    return isinstance(message, (TagBatch, AlarmEvent, ModeEvent))


__all__ = [
    "ANOMALY_NAMESPACE",
    "INCIDENT_NAMESPACE",
    "STOP_NAMESPACE",
    "AlarmEvent",
    "Anomaly",
    "AnomalyEvent",
    "BusEvent",
    "BusMessage",
    "DerivedEvent",
    "DerivedSource",
    "DetectorName",
    "HeartbeatEvent",
    "Incident",
    "IncidentEvent",
    "IncidentStatus",
    "ModeEvent",
    "Quality",
    "Source",
    "StackerState",
    "StackerStatus",
    "Stop",
    "TagBatch",
    "TagPoint",
    "anomaly_id",
    "derived_source",
    "incident_id",
    "is_raw_event",
    "stop_id",
]

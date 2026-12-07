from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

Quality = Literal["good", "uncertain", "bad"]
Source = Literal["mqtt", "opcua", "replay"]
StackerStatus = Literal["running", "stopped", "suspended", "unconfirmed"]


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


BusEvent = Annotated[TagBatch | AlarmEvent | ModeEvent, Field(discriminator="kind")]

__all__ = [
    "AlarmEvent",
    "BusEvent",
    "ModeEvent",
    "Quality",
    "Source",
    "StackerState",
    "StackerStatus",
    "TagBatch",
    "TagPoint",
]

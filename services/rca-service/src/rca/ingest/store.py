from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Protocol, runtime_checkable

from pydantic import AwareDatetime, BaseModel, ConfigDict

from rca.core.models import AlarmEvent, BusEvent, ModeEvent
from rca.core.template import StackerTemplate

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_MICROSECOND = timedelta(microseconds=1)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class TagInfo(_Frozen):
    asset_path: str
    tag: str
    name: str | None
    unit: str | None
    last_value: float | str | bool | None
    last_ts: AwareDatetime | None


class Series(_Frozen):
    tag: str
    points: list[tuple[int, float | None]]


class TopAlarm(_Frozen):
    alert_number: int
    alert_type: str
    text: str
    station: str
    count: int
    buckets: list[int]


class StateInputs(_Frozen):
    packml_state: int | None
    packml_state_at: AwareDatetime | None
    packml_mode: int | None
    packml_mode_at: AwareDatetime | None = None
    counters: dict[str, tuple[float, AwareDatetime]]
    last_mode: ModeEvent | None
    active_alarms: dict[int, AlarmEvent]
    last_seen: AwareDatetime | None


class StateTags(_Frozen):
    """Tag names the state tracker is warmed from; defaults mirror config/stacker.yaml."""

    state_tag: str = "machine_packml_state"
    mode_tag: str = "machine_packml_mode"
    counter_tags: tuple[str, ...] = ("anode_cut_count", "cathode_cut_count")

    @classmethod
    def from_template(cls, template: StackerTemplate | None) -> "StateTags":
        if template is None:
            return cls()
        return cls(
            state_tag=template.packml.state_tag,
            mode_tag=template.packml.mode_tag,
            counter_tags=tuple(template.counter_tags),
        )


@runtime_checkable
class TimeSeriesStore(Protocol):
    async def write(self, events: Sequence[BusEvent]) -> None: ...

    async def list_tags(self, asset_prefix: str) -> list[TagInfo]: ...

    async def series(
        self, asset_path: str, tags: list[str], start: datetime, end: datetime, step_s: int
    ) -> list[Series]: ...

    async def alarms(
        self,
        stacker: int | None,
        start: datetime,
        end: datetime,
        alert_type: str | None,
        limit: int,
    ) -> list[AlarmEvent]: ...

    async def alarm_counts_per_stacker(self, start: datetime, end: datetime) -> dict[int, int]: ...

    async def top_alarms(
        self, stacker: int, start: datetime, end: datetime, limit: int, buckets: int
    ) -> list[TopAlarm]: ...

    async def latest_state_inputs(self, stacker: int) -> StateInputs: ...

    async def ping(self) -> bool: ...


def epoch_us(ts: datetime) -> int:
    return (ts - EPOCH) // _MICROSECOND


def split_value(value: float | str | bool) -> tuple[float | None, str | None]:
    """Column encoding of a point value: numbers in value_num, text and bools in value_text."""
    if isinstance(value, bool):
        return None, "true" if value else "false"
    if isinstance(value, str):
        return None, value
    return float(value), None


def under_prefix(asset_path: str, prefix: str) -> bool:
    prefix = prefix.rstrip("/")
    return asset_path == prefix or asset_path.startswith(prefix + "/")


def stacker_of(asset_path: str) -> int | None:
    parts = asset_path.split("/")
    if len(parts) > 3 and parts[3].isdecimal():
        return int(parts[3])
    return None

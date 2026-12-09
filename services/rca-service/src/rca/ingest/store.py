from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime, timedelta
from typing import Protocol, runtime_checkable

from pydantic import AwareDatetime, BaseModel, ConfigDict

from rca.core.app_model import FrozenModel
from rca.core.models import AlarmEvent, BusEvent, ModeEvent, TagBatch, TagPoint
from rca.core.template import IgnoreSpec, StackerTemplate

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
MICROSECOND = timedelta(microseconds=1)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class TagInfo(FrozenModel):
    asset_path: str
    tag: str
    name: str | None
    unit: str | None
    last_value: float | str | bool | None
    last_ts: AwareDatetime | None


class Series(FrozenModel):
    tag: str
    points: list[tuple[int, float | None]]


class TopAlarm(FrozenModel):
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

    def rank(self, tag: str) -> int:
        """Order of tags at one instant: PackML mode, PackML state, counters, process values."""
        if tag == self.mode_tag:
            return 0
        if tag == self.state_tag:
            return 1
        return 2 if tag in self.counter_tags else 3

    def point_key(self, point: TagPoint) -> tuple[datetime, int, str, str]:
        """The one order tag points are fed in, by the live pipeline within a message and by the
        stores' `iter_events` across the stored points (recompute, catch-up): time, then `rank`,
        then asset path and tag. Whatever order a message listed them in, ties resolve alike."""
        return (point.timestamp, self.rank(point.tag), point.asset_path, point.tag)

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
        *,
        station: str | None = None,
        text: str | None = None,
        exclude: IgnoreSpec | None = None,
        oldest_first: bool = False,
    ) -> list[AlarmEvent]:
        """Newest first, or oldest first with `oldest_first` (then `limit` keeps the start of the
        window). `text` is a case-insensitive literal substring; `exclude` drops alarms whose
        number or text the ignore list matches."""
        ...

    async def alarm_counts_per_stacker(
        self, start: datetime, end: datetime, *, exclude: IgnoreSpec | None = None
    ) -> dict[int, int]: ...

    async def top_alarms(
        self,
        stacker: int,
        start: datetime,
        end: datetime,
        limit: int,
        buckets: int,
        *,
        exclude: IgnoreSpec | None = None,
    ) -> list[TopAlarm]: ...

    async def latest_state_inputs(self, stacker: int) -> StateInputs: ...

    def iter_events(
        self, stackers: list[int], start: datetime, end: datetime
    ) -> AsyncIterator[BusEvent]: ...

    async def points(
        self,
        asset_prefix: str,
        tags: list[str],
        start: datetime,
        end: datetime,
        limit: int | None = 10_000,
    ) -> list[TagPoint]:
        """Oldest first; `limit=None` reads every row of the window."""
        ...

    async def latest_point_before(
        self, asset_prefix: str, tag: str, before: datetime, lookback: timedelta
    ) -> TagPoint | None:
        """The newest point of `tag` under `asset_prefix` strictly before `before`, looking back at
        most `lookback` (so the scan is bounded: callers pass the retention period, older data is
        gone anyway)."""
        ...

    async def modes(self, stacker: int, start: datetime, end: datetime) -> list[ModeEvent]: ...

    async def drop_raw_before(self, cutoff: datetime) -> None:
        """Drop raw points, alarms and modes older than `cutoff`. Timescale drops whole 1-day
        chunks, so it may keep up to a day longer than the memory store."""
        ...

    async def ping(self) -> bool: ...


def epoch_us(ts: datetime) -> int:
    return (ts - EPOCH) // MICROSECOND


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


def stored_point(point: TagPoint) -> TagPoint:
    """A point as `points` and `iter_events` return it: the stored columns only, so bools come back
    as text, there is no unit and the gateway time is the event time."""
    num, text = split_value(point.value)
    return point.model_copy(
        update={
            "value": text if num is None else num,
            "unit": None,
            "gateway_ts": point.timestamp,
        }
    )


def ordered_events(
    modes: Sequence[ModeEvent],
    points: Sequence[TagPoint],
    alarms: Sequence[AlarmEvent],
    tags: StateTags,
) -> list[BusEvent]:
    """Merge by time; at the same instant modes come first, then tags (in `StateTags.point_key`
    order), then alarms. Modes and alarms keep the order they came in. (Live, the pipeline can only
    apply this order within one message: events of different messages arrive in bus order.)"""
    merged: list[tuple[datetime, int, BusEvent]] = [(m.timestamp, 0, m) for m in modes]
    merged += [(p.timestamp, 1, TagBatch(items=[p])) for p in sorted(points, key=tags.point_key)]
    merged += [(a.timestamp, 2, a) for a in alarms]
    merged.sort(key=lambda item: item[:2])
    return [event for _, _, event in merged]

import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from rca.core.clock import MAX_SKEW_MS
from rca.core.models import AlarmEvent, BusEvent, ModeEvent, Source, TagBatch, TagPoint
from rca.core.template import DEFAULT_STATION, Scope, StackerTemplate

MAX_PAYLOAD_BYTES = 1_048_576

PT_ALARM = 33
PT_MODE = 34
PT_PROCESS_VALUES = 46

_SOURCE_ID = re.compile(
    r"^(?P<site>[\w-]+\.[\w-]+)\.(?P<area>[\w-]+):\d+\.(?P<machine_type>[\w-]+):(?P<number>\d+)\.(?P<unit>[\w.-]+)$"
)
_MODE_STATES = {"mode_activated": "activated", "mode_deactivated": "deactivated"}


@dataclass(frozen=True)
class Equipment:
    site: str
    area: str
    machine_type: str
    number: int
    unit: str


def parse_equipment(source_id: str) -> Equipment | None:
    match = _SOURCE_ID.match(source_id) if isinstance(source_id, str) else None
    if match is None or match["machine_type"] != "stacking":
        return None
    return Equipment(
        site=match["site"],
        area=match["area"],
        machine_type=match["machine_type"],
        number=int(match["number"]),
        unit=match["unit"],
    )


@dataclass(frozen=True)
class ParseResult:
    events: list[BusEvent]
    skipped: str | None = None


class _BadBody(Exception):
    pass


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _from_ms(value: Any) -> datetime:
    if not _is_number(value) or not math.isfinite(value):
        raise _BadBody("timestamp is not a number")
    try:
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    except (OverflowError, OSError, ValueError) as exc:
        raise _BadBody("timestamp out of range") from exc


def _parse_iso_utc(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


@dataclass
class MaaParser:
    template: StackerTemplate
    overview_scope: Scope
    rca_scope: Scope
    source: Source
    stats: Counter[str] = field(default_factory=Counter)

    def parse(self, payload: bytes) -> ParseResult:
        reason, events = self._parse(payload)
        if reason is not None:
            self.stats[reason] += 1
            return ParseResult(events=[], skipped=reason)
        return ParseResult(events=events)

    def _parse(self, payload: bytes) -> tuple[str | None, list[BusEvent]]:
        if len(payload) > MAX_PAYLOAD_BYTES:
            return "too_large", []
        try:
            message = json.loads(payload)
        except (ValueError, RecursionError):
            return "not_json", []
        meta = message.get("meta") if isinstance(message, dict) else None
        if not isinstance(meta, dict) or not isinstance(meta.get("source_id"), str):
            return "no_meta", []
        if meta.get("interface_class_id") != 0:
            return "mes_answer", []
        equipment = parse_equipment(meta["source_id"])
        if equipment is None:
            return "not_stacking", []
        payload_type = meta.get("payload_type_id")
        if payload_type not in (PT_ALARM, PT_MODE, PT_PROCESS_VALUES):
            return "unsupported_type", []
        if not self.overview_scope.matches(equipment.number):
            return "out_of_scope", []
        data = message.get("data")
        try:
            gateway_ts = _from_ms(meta.get("gateway_ts"))
            if not isinstance(data, dict):
                raise _BadBody("data is not an object")
            if payload_type == PT_PROCESS_VALUES:
                return self._tags(equipment, meta, data, gateway_ts)
            if payload_type == PT_ALARM:
                return None, [self._alarm(equipment, meta, data, gateway_ts)]
            return None, [self._mode(equipment, data, gateway_ts)]
        except (_BadBody, ValidationError):
            return "bad_body", []

    def _asset_path(self, equipment: Equipment, station: str) -> str:
        return f"{equipment.site}/{equipment.area}/stacking/{equipment.number}/{station}"

    def _tags(
        self, equipment: Equipment, meta: dict, data: dict, gateway_ts: datetime
    ) -> tuple[str | None, list[BusEvent]]:
        gateway_ms = meta["gateway_ts"]
        template = self.template
        points: dict[tuple[str, datetime], TagPoint] = {}
        for raw_key, entries in data.items():
            if not isinstance(entries, list):
                continue
            tag = template.canonical_tag(raw_key)
            for entry in entries:
                point = self._point(equipment, raw_key, tag, entry, gateway_ms, gateway_ts)
                if point is None:
                    continue
                key = (tag, point.timestamp)
                existing = points.get(key)
                if existing is None or (existing.raw_key != tag and raw_key == tag):
                    points[key] = point
        if not points:
            raise _BadBody("no usable points")
        items = list(points.values())
        if not self.rca_scope.matches(equipment.number):
            keep = {template.packml.state_tag, template.packml.mode_tag, *template.counter_tags}
            items = [p for p in items if p.tag in keep]
            if not items:
                return "out_of_scope", []
        return None, [TagBatch(items=items)]

    def _point(
        self,
        equipment: Equipment,
        raw_key: str,
        tag: str,
        entry: Any,
        gateway_ms: float,
        gateway_ts: datetime,
    ) -> TagPoint | None:
        if not isinstance(entry, dict):
            return None
        value = entry.get("value")
        if value is None or isinstance(value, list | dict):
            return None
        if _is_number(value) and not math.isfinite(value):
            return None
        orig_ms = entry.get("orig_ts")
        try:
            orig_ts = _from_ms(orig_ms)
        except _BadBody:
            # no usable source time: keep the value, stamped with the gateway time
            orig_ts = None
        skewed = orig_ts is not None and abs(orig_ms - gateway_ms) > MAX_SKEW_MS
        use_gateway = orig_ts is None or skewed
        station = self.template.station_for_tag(tag)
        return TagPoint(
            asset_path=self._asset_path(equipment, station),
            tag=tag,
            value=value,
            unit=self.template.units.get(tag),
            quality="uncertain" if use_gateway else "good",
            timestamp=gateway_ts if use_gateway else orig_ts,
            gateway_ts=gateway_ts,
            source=self.source,
            raw_key=raw_key,
            clock_skew=skewed,
        )

    def _alarm(
        self, equipment: Equipment, meta: dict, data: dict, gateway_ts: datetime
    ) -> AlarmEvent:
        number = data.get("alert_number")
        if not isinstance(number, int) or isinstance(number, bool):
            raise _BadBody("alert_number")
        text = data.get("alert_text")
        text = text if isinstance(text, str) else ""
        station = self.template.station_for_alarm(text)
        # same skew rule as tag points; alarms and modes carry no gateway time on the model, so the
        # clamp happens here and nothing downstream (clock, tracker) sees a far-future event time
        stamped = _parse_iso_utc(data.get("alert_timestamp"))
        if stamped is None or abs((stamped - gateway_ts).total_seconds() * 1000) > MAX_SKEW_MS:
            stamped = gateway_ts
        return AlarmEvent(
            asset_path=self._asset_path(equipment, station),
            stacker=equipment.number,
            station=station,
            alert_number=number,
            alert_type=data.get("alert_type"),
            text=text,
            state=data.get("alert_state"),
            timestamp=stamped,
            event_id=str(meta.get("event_id", "")),
            source=self.source,
        )

    def _mode(self, equipment: Equipment, data: dict, gateway_ts: datetime) -> ModeEvent:
        raw_state = data.get("mode_state")
        mode = data.get("mode")
        if (
            not isinstance(raw_state, str)
            or raw_state not in _MODE_STATES
            or not isinstance(mode, str)
        ):
            raise _BadBody("mode body")
        state = _MODE_STATES[raw_state]
        return ModeEvent(
            asset_path=self._asset_path(equipment, DEFAULT_STATION),
            stacker=equipment.number,
            mode=mode,
            state=state,
            timestamp=gateway_ts,
            source=self.source,
        )

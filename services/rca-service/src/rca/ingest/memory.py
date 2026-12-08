from collections import defaultdict
from collections.abc import AsyncIterator, Sequence
from datetime import datetime

from rca.core.models import AlarmEvent, BusEvent, ModeEvent, TagBatch, TagPoint
from rca.core.template import IgnoreSpec, StackerTemplate
from rca.ingest.store import (
    LATEST_POINT_LOOKBACK,
    Series,
    StateInputs,
    StateTags,
    TagInfo,
    TopAlarm,
    epoch_us,
    ordered_events,
    split_value,
    stacker_of,
    stored_point,
    under_prefix,
)


class InMemoryStore:
    """Reference implementation of TimeSeriesStore; mirrors the Timescale dedup rules."""

    def __init__(self, template: StackerTemplate | None = None) -> None:
        self._tags = StateTags.from_template(template)
        self._points: dict[tuple[str, str, datetime], TagPoint] = {}
        self._alarms: dict[tuple[str, int, str, datetime], AlarmEvent] = {}
        self._modes: dict[tuple[str, datetime, str, str], ModeEvent] = {}
        self._names: dict[tuple[str, str], TagPoint] = {}

    async def write(self, events: Sequence[BusEvent]) -> None:
        for event in events:
            if isinstance(event, TagBatch):
                for point in event.items:
                    self._add_point(point)
            elif isinstance(event, AlarmEvent):
                key = (event.event_id, event.alert_number, event.state, event.timestamp)
                self._alarms.setdefault(key, event)
            else:
                key = (event.asset_path, event.timestamp, event.mode, event.state)
                self._modes.setdefault(key, event)

    def _add_point(self, point: TagPoint) -> None:
        self._points.setdefault((point.asset_path, point.tag, point.timestamp), point)
        key = (point.asset_path, point.tag)
        current = self._names.get(key)
        if current is None or current.timestamp <= point.timestamp:
            unit = point.unit
            if unit is None and current is not None:
                unit = current.unit
            self._names[key] = point.model_copy(update={"unit": unit})

    async def ping(self) -> bool:
        return True

    async def list_tags(self, asset_prefix: str) -> list[TagInfo]:
        found = []
        for (asset_path, tag), point in sorted(self._names.items()):
            if under_prefix(asset_path, asset_prefix):
                num, text = split_value(point.value)
                found.append(
                    TagInfo(
                        asset_path=asset_path,
                        tag=tag,
                        name=None,
                        unit=point.unit,
                        last_value=num if text is None else text,
                        last_ts=point.timestamp,
                    )
                )
        return found

    async def series(
        self, asset_path: str, tags: list[str], start: datetime, end: datetime, step_s: int
    ) -> list[Series]:
        step_us = step_s * 1_000_000
        buckets: dict[str, dict[int, list[float]]] = {tag: defaultdict(list) for tag in tags}
        for (path, tag, ts), point in self._points.items():
            if path != asset_path or tag not in buckets or not start <= ts < end:
                continue
            num, _ = split_value(point.value)
            if num is not None:
                buckets[tag][epoch_us(ts) // step_us * step_s * 1000].append(num)
        return [
            Series(
                tag=tag,
                points=[(b, sum(v) / len(v)) for b, v in sorted(buckets[tag].items())],
            )
            for tag in dict.fromkeys(tags)
        ]

    def _alarms_between(
        self, start: datetime, end: datetime, exclude: IgnoreSpec | None = None
    ) -> list[AlarmEvent]:
        return [
            a
            for a in self._alarms.values()
            if start <= a.timestamp < end
            and (exclude is None or not exclude.matches(a.alert_number, a.text))
        ]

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
        needle = None if text is None else text.lower()
        rows = [
            a
            for a in self._alarms_between(start, end, exclude)
            if (stacker is None or a.stacker == stacker)
            and (alert_type is None or a.alert_type == alert_type)
            and (station is None or a.station == station)
            and (needle is None or needle in a.text.lower())
        ]
        rows.sort(key=lambda a: (a.alert_number, a.event_id, a.state))
        rows.sort(key=lambda a: a.timestamp, reverse=not oldest_first)
        return rows[:limit]

    async def alarm_counts_per_stacker(
        self, start: datetime, end: datetime, *, exclude: IgnoreSpec | None = None
    ) -> dict[int, int]:
        counts: dict[int, int] = defaultdict(int)
        for alarm in self._alarms_between(start, end, exclude):
            if alarm.state == "active":
                counts[alarm.stacker] += 1
        return dict(sorted(counts.items()))

    async def top_alarms(
        self,
        stacker: int,
        start: datetime,
        end: datetime,
        limit: int,
        buckets: int,
        *,
        exclude: IgnoreSpec | None = None,
    ) -> list[TopAlarm]:
        start_us, span_us = epoch_us(start), epoch_us(end) - epoch_us(start)
        activations: dict[int, list[AlarmEvent]] = defaultdict(list)
        for alarm in self._alarms_between(start, end, exclude):
            if alarm.stacker == stacker and alarm.state == "active":
                activations[alarm.alert_number].append(alarm)
        ranked = sorted(activations.items(), key=lambda item: (-len(item[1]), item[0]))
        top = []
        for number, items in ranked[:limit]:
            histogram = [0] * buckets
            for item in items:
                histogram[(epoch_us(item.timestamp) - start_us) * buckets // span_us] += 1
            latest = max(items, key=lambda a: (a.timestamp, a.event_id))
            top.append(
                TopAlarm(
                    alert_number=number,
                    alert_type=latest.alert_type,
                    text=latest.text,
                    station=latest.station,
                    count=len(items),
                    buckets=histogram,
                )
            )
        return top

    async def latest_state_inputs(self, stacker: int) -> StateInputs:
        names = {
            (path, tag): point
            for (path, tag), point in self._names.items()
            if stacker_of(path) == stacker
        }

        def latest(tag: str) -> TagPoint | None:
            candidates = [p for (_, t), p in names.items() if t == tag]
            return max(candidates, key=lambda p: p.timestamp, default=None)

        def numeric(point: TagPoint | None) -> float | None:
            return None if point is None else split_value(point.value)[0]

        state, mode = latest(self._tags.state_tag), latest(self._tags.mode_tag)
        state_num, mode_num = numeric(state), numeric(mode)
        counters = {}
        for tag in self._tags.counter_tags:
            point = latest(tag)
            if point is not None and numeric(point) is not None:
                counters[tag] = (numeric(point), point.timestamp)

        modes = [m for m in self._modes.values() if m.stacker == stacker]
        last_mode = max(modes, key=lambda m: (m.timestamp, m.state, m.mode), default=None)

        newest: dict[int, AlarmEvent] = {}
        for alarm in self._alarms.values():
            if alarm.stacker != stacker:
                continue
            seen = newest.get(alarm.alert_number)
            if seen is None or (alarm.timestamp, alarm.state) > (seen.timestamp, seen.state):
                newest[alarm.alert_number] = alarm
        active = {n: a for n, a in sorted(newest.items()) if a.state == "active"}

        seen_times = [p.timestamp for p in names.values()]
        seen_times += [a.timestamp for a in self._alarms.values() if a.stacker == stacker]
        seen_times += [m.timestamp for m in modes]
        return StateInputs(
            packml_state=None if state_num is None else int(state_num),
            packml_state_at=None if state_num is None else state.timestamp,
            packml_mode=None if mode_num is None else int(mode_num),
            packml_mode_at=None if mode_num is None else mode.timestamp,
            counters=counters,
            last_mode=last_mode,
            active_alarms=active,
            last_seen=max(seen_times, default=None),
        )

    def _points_between(self, start: datetime, end: datetime) -> list[TagPoint]:
        found = [p for p in self._points.values() if start <= p.timestamp < end]
        found.sort(key=lambda p: (p.timestamp, p.asset_path, p.tag))
        return [stored_point(p) for p in found]

    def _modes_between(self, start: datetime, end: datetime) -> list[ModeEvent]:
        found = [m for m in self._modes.values() if start <= m.timestamp < end]
        return sorted(found, key=lambda m: (m.timestamp, m.asset_path, m.mode, m.state))

    async def iter_events(
        self, stackers: list[int], start: datetime, end: datetime
    ) -> AsyncIterator[BusEvent]:
        wanted = set(stackers)
        alarms = sorted(
            (a for a in self._alarms_between(start, end) if a.stacker in wanted),
            key=lambda a: (a.timestamp, a.alert_number, a.event_id, a.state),
        )
        modes = [m for m in self._modes_between(start, end) if m.stacker in wanted]
        points = [p for p in self._points_between(start, end) if stacker_of(p.asset_path) in wanted]
        for event in ordered_events(modes, points, alarms, self._tags):
            yield event

    async def points(
        self,
        asset_prefix: str,
        tags: list[str],
        start: datetime,
        end: datetime,
        limit: int | None = 10_000,
    ) -> list[TagPoint]:
        wanted = set(tags)
        found = [
            p
            for p in self._points_between(start, end)
            if p.tag in wanted and under_prefix(p.asset_path, asset_prefix)
        ]
        return found[:limit]

    async def latest_point_before(
        self, asset_prefix: str, tag: str, before: datetime
    ) -> TagPoint | None:
        found = [
            p
            for p in self._points_between(before - LATEST_POINT_LOOKBACK, before)
            if p.tag == tag and under_prefix(p.asset_path, asset_prefix)
        ]
        if not found:
            return None
        newest = max(p.timestamp for p in found)
        return next(p for p in found if p.timestamp == newest)

    async def modes(self, stacker: int, start: datetime, end: datetime) -> list[ModeEvent]:
        return [m for m in self._modes_between(start, end) if m.stacker == stacker]

    async def drop_raw_before(self, cutoff: datetime) -> None:
        self._points = {k: p for k, p in self._points.items() if p.timestamp >= cutoff}
        self._alarms = {k: a for k, a in self._alarms.items() if a.timestamp >= cutoff}
        self._modes = {k: m for k, m in self._modes.items() if m.timestamp >= cutoff}

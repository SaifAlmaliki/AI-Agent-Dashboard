import asyncio
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from rca.core.models import AlarmEvent, BusEvent, ModeEvent, TagBatch, TagPoint
from rca.core.template import IgnoreSpec, StackerTemplate
from rca.ingest.store import (
    EPOCH,
    LATEST_POINT_LOOKBACK,
    Series,
    StateInputs,
    StateTags,
    TagInfo,
    TopAlarm,
    epoch_us,
    ordered_events,
    split_value,
)

PING_TIMEOUT_S = 2
EVENT_CHUNK = timedelta(minutes=10)

# The plant tables live in their own schema; the service's role (twin_app) only sees this one.
SCHEMA = "twin"
TAG_POINTS = f"{SCHEMA}.tag_points"
TAG_NAMES = f"{SCHEMA}.tag_names"
ALARM_EVENTS = f"{SCHEMA}.alarm_events"
MODE_EVENTS = f"{SCHEMA}.mode_events"
STOPS = f"{SCHEMA}.stops"
INCIDENTS = f"{SCHEMA}.incidents"
ANOMALIES = f"{SCHEMA}.anomalies"
DROP_RAW_CHUNKS = f"{SCHEMA}.drop_raw_chunks"

_INSERT_POINT = sql_text(
    f"""
    INSERT INTO {TAG_POINTS}
        (time, asset_path, tag, value_num, value_text, quality, source, raw_key, clock_skew)
    VALUES
        (:time, :asset_path, :tag, :value_num, :value_text, :quality, :source, :raw_key,
         :clock_skew)
    ON CONFLICT DO NOTHING
    """
)
_UPSERT_NAME = sql_text(
    f"""
    INSERT INTO {TAG_NAMES} (asset_path, tag, unit, last_value_num, last_value_text, last_ts)
    VALUES (:asset_path, :tag, :unit, :value_num, :value_text, :time)
    ON CONFLICT (asset_path, tag) DO UPDATE SET
        unit = COALESCE(EXCLUDED.unit, tag_names.unit),
        last_value_num = EXCLUDED.last_value_num,
        last_value_text = EXCLUDED.last_value_text,
        last_ts = EXCLUDED.last_ts
    WHERE tag_names.last_ts IS NULL OR tag_names.last_ts <= EXCLUDED.last_ts
    """
)
_INSERT_ALARM = sql_text(
    f"""
    INSERT INTO {ALARM_EVENTS}
        (time, asset_path, stacker, station, alert_number, alert_type, text, state, event_id,
         source)
    VALUES
        (:time, :asset_path, :stacker, :station, :alert_number, :alert_type, :text, :state,
         :event_id, :source)
    ON CONFLICT DO NOTHING
    """
)
_INSERT_MODE = sql_text(
    f"""
    INSERT INTO {MODE_EVENTS} (time, asset_path, stacker, mode, state, source)
    VALUES (:time, :asset_path, :stacker, :mode, :state, :source)
    ON CONFLICT DO NOTHING
    """
)

_ALARM_COLUMNS = (
    "time, asset_path, stacker, station, alert_number, alert_type, text, state, event_id, source"
)
_MODE_COLUMNS = "time, asset_path, stacker, mode, state, source"
_POINT_COLUMNS = (
    "time, asset_path, tag, value_num, value_text, quality, source, raw_key, clock_skew"
)


def _alarm(row: Mapping[str, Any]) -> AlarmEvent:
    return AlarmEvent(
        asset_path=row["asset_path"],
        stacker=row["stacker"],
        station=row["station"],
        alert_number=row["alert_number"],
        alert_type=row["alert_type"],
        text=row["text"],
        state=row["state"],
        timestamp=row["time"],
        event_id=row["event_id"],
        source=row["source"],
    )


def _mode(row: Mapping[str, Any]) -> ModeEvent:
    return ModeEvent(
        asset_path=row["asset_path"],
        stacker=row["stacker"],
        mode=row["mode"],
        state=row["state"],
        timestamp=row["time"],
        source=row["source"],
    )


def _point(row: Mapping[str, Any]) -> TagPoint:
    return TagPoint(
        asset_path=row["asset_path"],
        tag=row["tag"],
        value=row["value_text"] if row["value_num"] is None else row["value_num"],
        unit=None,
        quality=row["quality"],
        timestamp=row["time"],
        gateway_ts=row["time"],
        source=row["source"],
        raw_key=row["raw_key"],
        clock_skew=row["clock_skew"],
    )


def _not_ignored(exclude: IgnoreSpec | None) -> tuple[str, dict[str, Any]]:
    """SQL condition and bind parameters that drop alarms the ignore list matches; the patterns
    are the same ones Python `re` uses in the memory store, on the text without trailing CR/LF
    (see `_ignore_pattern_matches`)."""
    if exclude is None or not (exclude.patterns or exclude.numbers):
        return "TRUE", {}
    return (
        "NOT (alert_number = ANY(CAST(:ignore_numbers AS int[]))"
        " OR rtrim(text, E'\\r\\n') ~* ANY(CAST(:ignore_patterns AS text[])))",
        {"ignore_numbers": list(exclude.numbers), "ignore_patterns": list(exclude.patterns)},
    )


def _seconds(ts: datetime) -> Decimal:
    return Decimal(epoch_us(ts)).scaleb(-6)


async def ping_engine(engine: AsyncEngine) -> bool:
    try:
        async with asyncio.timeout(PING_TIMEOUT_S):
            async with engine.connect() as conn:
                await conn.execute(sql_text("SELECT 1"))
    except Exception:
        return False
    return True


class TimescaleStore:
    def __init__(self, engine: AsyncEngine, template: StackerTemplate | None = None) -> None:
        self._engine = engine
        self._tags = StateTags.from_template(template)

    async def write(self, events: Sequence[BusEvent]) -> None:
        points: list[TagPoint] = []
        alarms: list[AlarmEvent] = []
        modes: list[ModeEvent] = []
        for event in events:
            if isinstance(event, TagBatch):
                points.extend(event.items)
            elif isinstance(event, AlarmEvent):
                alarms.append(event)
            else:
                modes.append(event)
        if not (points or alarms or modes):
            return

        point_rows = []
        latest: dict[tuple[str, str], dict[str, Any]] = {}
        for p in points:
            num, txt = split_value(p.value)
            row = {
                "time": p.timestamp,
                "asset_path": p.asset_path,
                "tag": p.tag,
                "value_num": num,
                "value_text": txt,
                "quality": p.quality,
                "source": p.source,
                "raw_key": p.raw_key,
                "clock_skew": p.clock_skew,
            }
            point_rows.append(row)
            key = (p.asset_path, p.tag)
            if key not in latest or latest[key]["time"] <= p.timestamp:
                latest[key] = {**row, "unit": p.unit}

        async with self._engine.begin() as conn:
            if point_rows:
                await conn.execute(_INSERT_POINT, point_rows)
                await conn.execute(_UPSERT_NAME, list(latest.values()))
            if alarms:
                await conn.execute(
                    _INSERT_ALARM,
                    [
                        {
                            "time": a.timestamp,
                            "asset_path": a.asset_path,
                            "stacker": a.stacker,
                            "station": a.station,
                            "alert_number": a.alert_number,
                            "alert_type": a.alert_type,
                            "text": a.text,
                            "state": a.state,
                            "event_id": a.event_id,
                            "source": a.source,
                        }
                        for a in alarms
                    ],
                )
            if modes:
                await conn.execute(
                    _INSERT_MODE,
                    [
                        {
                            "time": m.timestamp,
                            "asset_path": m.asset_path,
                            "stacker": m.stacker,
                            "mode": m.mode,
                            "state": m.state,
                            "source": m.source,
                        }
                        for m in modes
                    ],
                )

    async def ping(self) -> bool:
        return await ping_engine(self._engine)

    async def list_tags(self, asset_prefix: str) -> list[TagInfo]:
        prefix = asset_prefix.rstrip("/")
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                sql_text(
                    f"""
                    SELECT asset_path, tag, name, unit, last_value_num, last_value_text, last_ts
                    FROM {TAG_NAMES}
                    WHERE asset_path = :prefix OR starts_with(asset_path, :prefix || '/')
                    ORDER BY asset_path COLLATE "C", tag COLLATE "C"
                    """
                ),
                {"prefix": prefix},
            )
            return [
                TagInfo(
                    asset_path=r.asset_path,
                    tag=r.tag,
                    name=r.name,
                    unit=r.unit,
                    last_value=r.last_value_num
                    if r.last_value_num is not None
                    else r.last_value_text,
                    last_ts=r.last_ts,
                )
                for r in rows
            ]

    async def series(
        self, asset_path: str, tags: list[str], start: datetime, end: datetime, step_s: int
    ) -> list[Series]:
        wanted = list(dict.fromkeys(tags))
        points: dict[str, list[tuple[int, float | None]]] = {tag: [] for tag in wanted}
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                sql_text(
                    f"""
                    SELECT tag,
                           time_bucket(CAST(:step AS int) * INTERVAL '1 second', time,
                                       CAST(:epoch AS timestamptz)) AS bucket,
                           avg(value_num) AS value
                    FROM {TAG_POINTS}
                    WHERE asset_path = :asset_path AND tag = ANY(CAST(:tags AS text[]))
                      AND time >= :start AND time < :end AND value_num IS NOT NULL
                    GROUP BY tag, bucket
                    ORDER BY tag, bucket
                    """
                ),
                {
                    "step": step_s,
                    "epoch": EPOCH,
                    "asset_path": asset_path,
                    "tags": wanted,
                    "start": start,
                    "end": end,
                },
            )
            for r in rows:
                points[r.tag].append((epoch_us(r.bucket) // 1000, float(r.value)))
        return [Series(tag=tag, points=points[tag]) for tag in wanted]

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
        not_ignored, ignore_params = _not_ignored(exclude)
        direction = "ASC" if oldest_first else "DESC"
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                sql_text(
                    f"""
                    SELECT {_ALARM_COLUMNS}
                    FROM {ALARM_EVENTS}
                    WHERE time >= :start AND time < :end
                      AND (CAST(:stacker AS int) IS NULL OR stacker = :stacker)
                      AND (CAST(:alert_type AS text) IS NULL OR alert_type = :alert_type)
                      AND (CAST(:station AS text) IS NULL OR station = :station)
                      AND (CAST(:q AS text) IS NULL
                           OR position(lower(CAST(:q AS text)) in lower(text)) > 0)
                      AND {not_ignored}
                    ORDER BY time {direction}, alert_number, event_id COLLATE "C", state
                    LIMIT :limit
                    """
                ),
                {
                    "start": start,
                    "end": end,
                    "stacker": stacker,
                    "alert_type": alert_type,
                    "station": station,
                    "q": text,
                    "limit": limit,
                    **ignore_params,
                },
            )
            return [_alarm(r._mapping) for r in rows]

    async def alarm_counts_per_stacker(
        self, start: datetime, end: datetime, *, exclude: IgnoreSpec | None = None
    ) -> dict[int, int]:
        not_ignored, ignore_params = _not_ignored(exclude)
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                sql_text(
                    f"""
                    SELECT stacker, count(*) AS n
                    FROM {ALARM_EVENTS}
                    WHERE state = 'active' AND time >= :start AND time < :end AND {not_ignored}
                    GROUP BY stacker
                    ORDER BY stacker
                    """
                ),
                {"start": start, "end": end, **ignore_params},
            )
            return {r.stacker: r.n for r in rows}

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
        not_ignored, ignore_params = _not_ignored(exclude)
        window = {"stacker": stacker, "start": start, "end": end, **ignore_params}
        where = (
            "stacker = :stacker AND state = 'active' AND time >= :start AND time < :end"
            f" AND {not_ignored}"
        )
        async with self._engine.connect() as conn:
            ranked = (
                await conn.execute(
                    sql_text(
                        f"""
                        SELECT alert_number, count(*) AS n
                        FROM {ALARM_EVENTS} WHERE {where}
                        GROUP BY alert_number
                        ORDER BY n DESC, alert_number
                        LIMIT :limit
                        """
                    ),
                    {**window, "limit": limit},
                )
            ).all()
            if not ranked:
                return []
            numbers = [r.alert_number for r in ranked]
            latest = {
                r.alert_number: r
                for r in await conn.execute(
                    sql_text(
                        f"""
                        SELECT DISTINCT ON (alert_number) alert_number, alert_type, text, station
                        FROM {ALARM_EVENTS}
                        WHERE {where} AND alert_number = ANY(CAST(:numbers AS int[]))
                        ORDER BY alert_number, time DESC, event_id COLLATE "C" DESC
                        """
                    ),
                    {**window, "numbers": numbers},
                )
            }
            histograms: dict[int, list[int]] = {n: [0] * buckets for n in numbers}
            for r in await conn.execute(
                sql_text(
                    f"""
                    SELECT alert_number,
                           width_bucket(extract(epoch FROM time), CAST(:lo AS numeric),
                                        CAST(:hi AS numeric), CAST(:buckets AS int)) AS bucket,
                           count(*) AS n
                    FROM {ALARM_EVENTS}
                    WHERE {where} AND alert_number = ANY(CAST(:numbers AS int[]))
                    GROUP BY alert_number, bucket
                    """
                ),
                {
                    **window,
                    "numbers": numbers,
                    "lo": _seconds(start),
                    "hi": _seconds(end),
                    "buckets": buckets,
                },
            ):
                histograms[r.alert_number][r.bucket - 1] = r.n
        return [
            TopAlarm(
                alert_number=r.alert_number,
                alert_type=latest[r.alert_number].alert_type,
                text=latest[r.alert_number].text,
                station=latest[r.alert_number].station,
                count=r.n,
                buckets=histograms[r.alert_number],
            )
            for r in ranked
        ]

    async def latest_state_inputs(self, stacker: int) -> StateInputs:
        params = {"stacker": str(stacker), "int_stacker": stacker}
        wanted = [self._tags.state_tag, self._tags.mode_tag, *self._tags.counter_tags]
        async with self._engine.connect() as conn:
            name_rows = await conn.execute(
                sql_text(
                    f"""
                    SELECT tag, last_value_num, last_ts
                    FROM {TAG_NAMES}
                    WHERE split_part(asset_path, '/', 4) = :stacker
                      AND tag = ANY(CAST(:tags AS text[]))
                    """
                ),
                {**params, "tags": wanted},
            )
            latest: dict[str, Any] = {}
            for r in name_rows:
                if r.tag not in latest or r.last_ts > latest[r.tag].last_ts:
                    latest[r.tag] = r
            tags_seen = (
                await conn.execute(
                    sql_text(
                        f"SELECT max(last_ts) FROM {TAG_NAMES} "
                        "WHERE split_part(asset_path, '/', 4) = :stacker"
                    ),
                    params,
                )
            ).scalar()
            mode_row = (
                await conn.execute(
                    sql_text(
                        f"""
                        SELECT {_MODE_COLUMNS}
                        FROM {MODE_EVENTS} WHERE stacker = :int_stacker
                        ORDER BY time DESC, state DESC, mode DESC LIMIT 1
                        """
                    ),
                    params,
                )
            ).first()
            alarm_rows = await conn.execute(
                sql_text(
                    f"""
                    SELECT DISTINCT ON (alert_number) {_ALARM_COLUMNS}
                    FROM {ALARM_EVENTS} WHERE stacker = :int_stacker
                    ORDER BY alert_number, time DESC, state DESC
                    """
                ),
                params,
            )
            active = {r.alert_number: _alarm(r._mapping) for r in alarm_rows if r.state == "active"}
            alarms_seen = (
                await conn.execute(
                    sql_text(f"SELECT max(time) FROM {ALARM_EVENTS} WHERE stacker = :int_stacker"),
                    params,
                )
            ).scalar()

        def numeric(tag: str) -> Any:
            row = latest.get(tag)
            return None if row is None else row.last_value_num

        state_num, mode_num = numeric(self._tags.state_tag), numeric(self._tags.mode_tag)
        state_row = latest.get(self._tags.state_tag)
        counters = {
            tag: (float(latest[tag].last_value_num), latest[tag].last_ts)
            for tag in self._tags.counter_tags
            if numeric(tag) is not None
        }
        last_mode = None if mode_row is None else _mode(mode_row._mapping)
        seen = [t for t in (tags_seen, alarms_seen) if t is not None]
        if last_mode is not None:
            seen.append(last_mode.timestamp)
        return StateInputs(
            packml_state=None if state_num is None else int(state_num),
            packml_state_at=None if state_num is None else state_row.last_ts,
            packml_mode=None if mode_num is None else int(mode_num),
            packml_mode_at=None if mode_num is None else latest[self._tags.mode_tag].last_ts,
            counters=counters,
            last_mode=last_mode,
            active_alarms=active,
            last_seen=max(seen, default=None),
        )

    async def iter_events(
        self, stackers: list[int], start: datetime, end: datetime
    ) -> AsyncIterator[BusEvent]:
        if not stackers:
            return
        cursor = start
        while cursor < end:
            upper = min(cursor + EVENT_CHUNK, end)
            async with self._engine.connect() as conn:
                modes = await self._modes(conn, stackers, cursor, upper)
                points = await self._points(conn, cursor, upper, stackers=stackers)
                alarms = await self._alarms_of(conn, stackers, cursor, upper)
                if not (modes or points or alarms):
                    # nothing in this chunk: jump to the next event instead of walking the gap
                    following = await self._next_event_time(conn, stackers, upper, end)
                    if following is None:
                        return
                    cursor = following
                    continue
            for event in ordered_events(modes, points, alarms, self._tags):
                yield event
            cursor = upper

    @staticmethod
    async def _next_event_time(
        conn: AsyncConnection, stackers: list[int], start: datetime, end: datetime
    ) -> datetime | None:
        row = await conn.execute(
            sql_text(
                f"""
                SELECT min(t) FROM (
                    (SELECT time AS t FROM {MODE_EVENTS}
                     WHERE stacker = ANY(CAST(:stackers AS int[]))
                       AND time >= :start AND time < :end
                     ORDER BY time LIMIT 1)
                    UNION ALL
                    (SELECT time FROM {ALARM_EVENTS}
                     WHERE stacker = ANY(CAST(:stackers AS int[]))
                       AND time >= :start AND time < :end
                     ORDER BY time LIMIT 1)
                    UNION ALL
                    (SELECT time FROM {TAG_POINTS}
                     WHERE split_part(asset_path, '/', 4) = ANY(CAST(:stacker_names AS text[]))
                       AND time >= :start AND time < :end
                     ORDER BY time LIMIT 1)
                ) AS next_events
                """
            ),
            {
                "stackers": stackers,
                "stacker_names": [str(s) for s in stackers],
                "start": start,
                "end": end,
            },
        )
        return row.scalar()

    async def points(
        self,
        asset_prefix: str,
        tags: list[str],
        start: datetime,
        end: datetime,
        limit: int | None = 10_000,
    ) -> list[TagPoint]:
        async with self._engine.connect() as conn:
            return await self._points(
                conn, start, end, prefix=asset_prefix.rstrip("/"), tags=tags, limit=limit
            )

    async def latest_point_before(
        self, asset_prefix: str, tag: str, before: datetime
    ) -> TagPoint | None:
        async with self._engine.connect() as conn:
            found = await self._points(
                conn,
                before - LATEST_POINT_LOOKBACK,
                before,
                prefix=asset_prefix.rstrip("/"),
                tags=[tag],
                limit=1,
                newest_first=True,
            )
        return found[0] if found else None

    async def modes(self, stacker: int, start: datetime, end: datetime) -> list[ModeEvent]:
        async with self._engine.connect() as conn:
            return await self._modes(conn, [stacker], start, end)

    async def drop_raw_before(self, cutoff: datetime) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(sql_text(f"SELECT {DROP_RAW_CHUNKS}(:cutoff)"), {"cutoff": cutoff})

    @staticmethod
    async def _modes(
        conn: AsyncConnection, stackers: list[int], start: datetime, end: datetime
    ) -> list[ModeEvent]:
        rows = await conn.execute(
            sql_text(
                f"""
                SELECT {_MODE_COLUMNS}
                FROM {MODE_EVENTS}
                WHERE stacker = ANY(CAST(:stackers AS int[])) AND time >= :start AND time < :end
                ORDER BY time, asset_path COLLATE "C", mode COLLATE "C", state COLLATE "C"
                """
            ),
            {"stackers": stackers, "start": start, "end": end},
        )
        return [_mode(r._mapping) for r in rows]

    @staticmethod
    async def _alarms_of(
        conn: AsyncConnection, stackers: list[int], start: datetime, end: datetime
    ) -> list[AlarmEvent]:
        rows = await conn.execute(
            sql_text(
                f"""
                SELECT {_ALARM_COLUMNS}
                FROM {ALARM_EVENTS}
                WHERE stacker = ANY(CAST(:stackers AS int[])) AND time >= :start AND time < :end
                ORDER BY time, alert_number, event_id COLLATE "C", state COLLATE "C"
                """
            ),
            {"stackers": stackers, "start": start, "end": end},
        )
        return [_alarm(r._mapping) for r in rows]

    @staticmethod
    async def _points(
        conn: AsyncConnection,
        start: datetime,
        end: datetime,
        *,
        stackers: list[int] | None = None,
        prefix: str | None = None,
        tags: list[str] | None = None,
        limit: int | None = None,
        newest_first: bool = False,
    ) -> list[TagPoint]:
        where = ["time >= :start AND time < :end"]
        params: dict[str, Any] = {"start": start, "end": end}
        if stackers is not None:
            where.append("split_part(asset_path, '/', 4) = ANY(CAST(:stackers AS text[]))")
            params["stackers"] = [str(s) for s in stackers]
        if prefix is not None:
            where.append("(asset_path = :prefix OR starts_with(asset_path, :prefix || '/'))")
            params["prefix"] = prefix
        if tags is not None:
            where.append("tag = ANY(CAST(:tags AS text[]))")
            params["tags"] = tags
        direction = "DESC" if newest_first else "ASC"
        rows = await conn.execute(
            sql_text(
                f"""
                SELECT {_POINT_COLUMNS}
                FROM {TAG_POINTS}
                WHERE {" AND ".join(where)}
                ORDER BY time {direction}, asset_path COLLATE "C", tag COLLATE "C"
                LIMIT CAST(:limit AS int)
                """
            ),
            {**params, "limit": limit},
        )
        return [_point(r._mapping) for r in rows]

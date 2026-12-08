from datetime import timedelta

import pytest
from tests.fixtures.builders import T0, alarm, batch, mode, point_on

from rca.core.models import TagBatch
from rca.core.template import IgnoreSpec
from rca.ingest.memory import InMemoryStore
from rca.ingest.store import TimeSeriesStore

M7 = "de.sz/cp/stacking/7/M"
LOOKBACK = timedelta(days=30)
E7 = "de.sz/cp/stacking/7/E"
M8 = "de.sz/cp/stacking/8/M"


def ms(ts) -> int:
    return int(ts.timestamp() * 1000)


@pytest.fixture
async def store():
    yield InMemoryStore()


def test_in_memory_store_satisfies_protocol():
    assert isinstance(InMemoryStore(), TimeSeriesStore)


async def test_ping_is_true_for_a_healthy_store(store):
    assert await store.ping() is True


async def test_series_buckets_average(store):
    t = T0 + timedelta(minutes=3)
    await store.write(
        [
            batch(point_on(E7, "e_stacking_speed", 10, t + timedelta(seconds=5))),
            batch(point_on(E7, "e_stacking_speed", 20, t + timedelta(seconds=40))),
        ]
    )
    result = await store.series(E7, ["e_stacking_speed"], T0, T0 + timedelta(hours=1), step_s=60)
    assert len(result) == 1
    assert result[0].tag == "e_stacking_speed"
    assert result[0].points == [(ms(t), 15.0)]


async def test_series_omits_gaps_excludes_non_numeric_and_sorts(store):
    await store.write(
        [
            batch(
                point_on(E7, "x", 3, T0 + timedelta(minutes=10)),
                point_on(E7, "x", 1, T0 + timedelta(minutes=1)),
                point_on(E7, "x", "text", T0 + timedelta(minutes=5)),
                point_on(E7, "x", True, T0 + timedelta(minutes=6)),
                point_on(E7, "flag", True, T0 + timedelta(minutes=1)),
                point_on(E7, "x", 99, T0 + timedelta(hours=2)),
            )
        ]
    )
    result = await store.series(E7, ["x", "flag", "missing"], T0, T0 + timedelta(hours=1), 60)
    by_tag = {s.tag: s.points for s in result}
    assert by_tag["x"] == [
        (ms(T0 + timedelta(minutes=1)), 1.0),
        (ms(T0 + timedelta(minutes=10)), 3.0),
    ]
    assert by_tag["flag"] == []
    assert by_tag["missing"] == []


async def test_series_end_is_exclusive(store):
    end = T0 + timedelta(minutes=10)
    await store.write([batch(point_on(E7, "x", 1, end), point_on(E7, "x", 2, T0))])
    (series,) = await store.series(E7, ["x"], T0, end, 60)
    assert series.points == [(ms(T0), 2.0)]


async def test_top_alarms_counts_and_buckets(store):
    end = T0 + timedelta(hours=24)
    await store.write(
        [
            alarm(11024, T0 + timedelta(hours=1, minutes=5), event_id="a1"),
            alarm(11024, T0 + timedelta(hours=1, minutes=6), state="reset", event_id="a1"),
            alarm(11024, T0 + timedelta(hours=5, minutes=30), event_id="a2"),
            alarm(11024, T0 + timedelta(hours=23, minutes=59), event_id="a3"),
            alarm(11030, T0 + timedelta(hours=2, minutes=30), event_id="b1"),
            alarm(11024, T0 + timedelta(hours=3, minutes=30), stacker=8, event_id="c1"),
        ]
    )
    top = await store.top_alarms(7, T0, end, limit=10, buckets=24)
    assert [t.alert_number for t in top] == [11024, 11030]
    first = top[0]
    assert first.count == 3
    assert len(first.buckets) == 24
    assert sum(first.buckets) == 3
    assert first.buckets[1] == 1 and first.buckets[5] == 1 and first.buckets[23] == 1
    assert top[1].count == 1
    assert top[1].buckets[2] == 1


async def test_top_alarms_ordering_text_and_limit(store):
    end = T0 + timedelta(hours=4)
    await store.write(
        [
            alarm(30, T0 + timedelta(minutes=1), text="old", station="A", event_id="x1"),
            alarm(
                30,
                T0 + timedelta(minutes=50),
                text="new",
                station="K",
                alert_type="warning",
                event_id="x2",
            ),
            alarm(20, T0 + timedelta(minutes=2), event_id="y1"),
            alarm(20, T0 + timedelta(minutes=3), event_id="y2"),
            alarm(10, T0 + timedelta(minutes=4), alert_type="info", event_id="z1"),
            alarm(10, T0 + timedelta(minutes=5), alert_type="info", event_id="z2"),
            alarm(5, T0 + timedelta(minutes=6), event_id="w1"),
            alarm(40, end, event_id="outside"),
        ]
    )
    top = await store.top_alarms(7, T0, end, limit=3, buckets=4)
    assert [(t.alert_number, t.count) for t in top] == [(10, 2), (20, 2), (30, 2)]
    thirty = top[2]
    assert (thirty.text, thirty.station, thirty.alert_type) == ("new", "K", "warning")
    assert thirty.buckets == [2, 0, 0, 0]


async def test_alarm_counts_per_stacker_ignores_resets(store):
    end = T0 + timedelta(hours=2)
    await store.write(
        [
            alarm(1, T0 + timedelta(minutes=1), event_id="a"),
            alarm(1, T0 + timedelta(minutes=2), state="reset", event_id="a"),
            alarm(2, T0 + timedelta(minutes=3), alert_type="warning", event_id="b"),
            alarm(3, T0 + timedelta(minutes=4), stacker=8, event_id="c"),
            alarm(3, T0 + timedelta(minutes=5), stacker=8, state="reset", event_id="c"),
            alarm(4, T0 + timedelta(minutes=6), stacker=9, state="reset", event_id="d"),
            alarm(5, end, stacker=8, event_id="e"),
        ]
    )
    assert await store.alarm_counts_per_stacker(T0, end) == {7: 2, 8: 1}


async def test_alarms_newest_first_with_filters(store):
    end = T0 + timedelta(hours=2)
    await store.write(
        [
            alarm(1, T0 + timedelta(minutes=1), event_id="a"),
            alarm(2, T0 + timedelta(minutes=5), alert_type="warning", event_id="b"),
            alarm(3, T0 + timedelta(minutes=3), stacker=8, event_id="c"),
            alarm(4, end, event_id="outside"),
        ]
    )
    everything = await store.alarms(None, T0, end, None, 10)
    assert [a.alert_number for a in everything] == [2, 3, 1]
    assert [a.alert_number for a in await store.alarms(7, T0, end, None, 10)] == [2, 1]
    assert [a.alert_number for a in await store.alarms(None, T0, end, "warning", 10)] == [2]
    assert [a.alert_number for a in await store.alarms(None, T0, end, None, 2)] == [2, 3]
    assert everything[0] == alarm(2, T0 + timedelta(minutes=5), alert_type="warning", event_id="b")


async def test_alarms_oldest_first_keeps_the_start_of_the_window(store):
    end = T0 + timedelta(hours=2)
    await store.write(
        [
            alarm(1, T0 + timedelta(minutes=1), event_id="a"),
            alarm(2, T0 + timedelta(minutes=5), event_id="b"),
            alarm(3, T0 + timedelta(minutes=3), event_id="c"),
            alarm(5, T0 + timedelta(minutes=3), event_id="d"),
            alarm(4, end, event_id="outside"),
        ]
    )

    everything = await store.alarms(None, T0, end, None, 10, oldest_first=True)
    first_two = await store.alarms(None, T0, end, None, 2, oldest_first=True)

    assert [a.alert_number for a in everything] == [1, 3, 5, 2]
    assert [a.alert_number for a in first_two] == [1, 3]
    assert [a.alert_number for a in await store.alarms(None, T0, end, None, 2)] == [2, 3]


# The shipped ignore list against texts both regex engines must classify the same way (Python
# `re.I` in the memory store, PostgreSQL `~*` in Timescale).
IGNORED_TEXTS = [
    "Duplex detection not enabled",
    "DUPLEX DETECTION NOT ENABLED on station E",
    "Double-sheet detection not enabled",
    "Double sheet detection not active",
    "Camera not on",
    "Camera is not turned on/check cabling",
    "Camera not running automatically",
    "Camera not on\n",
    "Camera not on\r\n",
    "Machine not in auto operation",
    "Machine is not in automatic operation",
]
KEPT_TEXTS = [
    "Duplex detection enabled",
    "Doublesheet detection not enabled",
    "Camera not online",
    "Camera not on.",
    "Camera is on",
    "Machine not in manual operation",
    "Separator tension too high",
]


async def test_a_dot_in_an_ignore_pattern_also_matches_a_newline_inside_the_text(store):
    end = T0 + timedelta(hours=2)
    texts = ["Camera\nnot on", "Camera\r\nnot on", "Camera not on", "Camera not off"]
    await store.write(
        [
            alarm(2000 + i, T0 + timedelta(minutes=i + 1), text=t, event_id=f"d{i}")
            for i, t in enumerate(texts)
        ]
    )

    left = await store.alarms(
        None, T0, end, None, 100, exclude=IgnoreSpec(patterns=("camera.+not on",))
    )

    assert [a.text for a in left] == ["Camera not off"]


async def test_alarms_exclude_patterns_and_numbers(store, template):
    end = T0 + timedelta(hours=2)
    texts = [*IGNORED_TEXTS, *KEPT_TEXTS]
    await store.write(
        [
            alarm(1000 + i, T0 + timedelta(minutes=i + 1), text=t, event_id=f"t{i}")
            for i, t in enumerate(texts)
        ]
        + [
            alarm(51176, T0 + timedelta(minutes=50), text="Cutter jam", event_id="n1"),
            alarm(60000, T0 + timedelta(minutes=51), text="Cutter jam", event_id="n2"),
        ]
    )
    spec = template.ignore_spec
    kept = {1000 + i for i, t in enumerate(texts) if t in KEPT_TEXTS}

    left = await store.alarms(None, T0, end, None, 100, exclude=spec)
    assert {a.alert_number for a in left} == kept | {51176, 60000}
    assert len(await store.alarms(None, T0, end, None, 100)) == len(texts) + 2

    numbered = spec.model_copy(update={"numbers": (60000,)})
    left = await store.alarms(None, T0, end, None, 100, exclude=numbered)
    assert {a.alert_number for a in left} == kept | {51176}
    unfiltered = await store.alarms(None, T0, end, None, 100)
    assert await store.alarms(None, T0, end, None, 100, exclude=IgnoreSpec()) == unfiltered

    counts = await store.alarm_counts_per_stacker(T0, end, exclude=spec)
    assert counts == {7: len(kept) + 2}
    top = await store.top_alarms(7, T0, end, 100, 4, exclude=spec)
    assert {t.alert_number for t in top} == kept | {51176, 60000}


async def test_alarms_text_is_literal(store):
    end = T0 + timedelta(hours=2)
    await store.write(
        [
            alarm(1, T0 + timedelta(minutes=1), text="Tank level 50% low", event_id="a"),
            alarm(2, T0 + timedelta(minutes=2), text="Tank level 500 low", event_id="b"),
            alarm(3, T0 + timedelta(minutes=3), text="Valve a_b stuck", event_id="c"),
            alarm(4, T0 + timedelta(minutes=4), text="Valve axb stuck", event_id="d"),
            alarm(5, T0 + timedelta(minutes=5), text=r"Path C:\temp (x)", event_id="e"),
        ]
    )

    async def numbers(q: str) -> list[int]:
        found = await store.alarms(None, T0, end, None, 10, text=q)
        return sorted(a.alert_number for a in found)

    assert await numbers("50%") == [1]
    assert await numbers("a_b") == [3]
    assert await numbers("LEVEL") == [1, 2]
    assert await numbers("c:\\temp (x)") == [5]
    assert await numbers("nothing like it") == []


async def test_alarms_filter_by_station_and_compose(store):
    end = T0 + timedelta(hours=2)
    await store.write(
        [
            alarm(1, T0 + timedelta(minutes=1), station="E", text="Jam", event_id="a"),
            alarm(2, T0 + timedelta(minutes=2), station="C", text="Jam again", event_id="b"),
            alarm(3, T0 + timedelta(minutes=3), station="C", text="Other", event_id="c"),
        ]
    )
    found = await store.alarms(None, T0, end, None, 10, station="C", text="jam")
    assert [a.alert_number for a in found] == [2]


async def test_list_tags_has_last_value(store):
    await store.write(
        [
            batch(
                point_on(E7, "e_stacking_speed", 10, T0, unit="m/s"),
                point_on(E7, "e_stacking_speed", 12.5, T0 + timedelta(minutes=1), unit="m/s"),
                point_on(E7, "e_stacking_mode", "auto", T0),
                point_on(M7, "machine_packml_state", 6, T0),
                point_on(M8, "machine_packml_state", 2, T0),
            )
        ]
    )
    listed = await store.list_tags("de.sz/cp/stacking/7")
    assert [(t.asset_path, t.tag) for t in listed] == [
        (E7, "e_stacking_mode"),
        (E7, "e_stacking_speed"),
        (M7, "machine_packml_state"),
    ]
    speed = next(t for t in listed if t.tag == "e_stacking_speed")
    assert speed.last_value == 12.5
    assert speed.last_ts == T0 + timedelta(minutes=1)
    assert speed.unit == "m/s"
    assert speed.name is None
    assert next(t for t in listed if t.tag == "e_stacking_mode").last_value == "auto"


async def test_list_tags_prefix_is_path_segment_aware(store):
    await store.write(
        [
            batch(
                point_on("de.sz/cp/stacking/1/M", "a", 1, T0),
                point_on("de.sz/cp/stacking/13/M", "a", 1, T0),
            )
        ]
    )
    assert [t.asset_path for t in await store.list_tags("de.sz/cp/stacking/1")] == [
        "de.sz/cp/stacking/1/M"
    ]
    assert len(await store.list_tags("de.sz/cp/stacking/1/M")) == 1
    assert len(await store.list_tags("de.sz/cp/stacking")) == 2


async def test_late_older_point_does_not_replace_last_value(store):
    await store.write([batch(point_on(E7, "x", 2, T0 + timedelta(minutes=5)))])
    await store.write([batch(point_on(E7, "x", 1, T0))])
    (info,) = await store.list_tags(E7)
    assert info.last_value == 2
    assert info.last_ts == T0 + timedelta(minutes=5)


async def test_latest_state_inputs(store):
    await store.write(
        [
            batch(
                point_on(M7, "machine_packml_state", 2, T0),
                point_on(M7, "machine_packml_state", 6, T0 + timedelta(seconds=30)),
                point_on(M7, "machine_packml_mode", 1, T0 + timedelta(seconds=10)),
                point_on(E7, "anode_cut_count", 100, T0 + timedelta(seconds=20)),
                point_on(E7, "anode_cut_count", 105, T0 + timedelta(seconds=40)),
                point_on(E7, "cathode_cut_count", 90, T0 + timedelta(seconds=25)),
                point_on(E7, "unrelated", 1, T0 + timedelta(minutes=9)),
                point_on(M8, "machine_packml_state", 7, T0 + timedelta(hours=1)),
            ),
            mode("manual", T0 + timedelta(seconds=5), "deactivated"),
            mode("automatic", T0 + timedelta(seconds=15)),
            alarm(11024, T0 + timedelta(seconds=1), event_id="a1"),
            alarm(11024, T0 + timedelta(seconds=2), state="reset", event_id="a1"),
            alarm(11030, T0 + timedelta(seconds=3), event_id="b1"),
            alarm(11031, T0 + timedelta(seconds=4), event_id="c1"),
            alarm(11031, T0 + timedelta(seconds=50), state="reset", event_id="c1"),
            alarm(11040, T0 + timedelta(seconds=3), stacker=8, event_id="d1"),
        ]
    )
    inputs = await store.latest_state_inputs(7)
    assert inputs.packml_state == 6
    assert inputs.packml_state_at == T0 + timedelta(seconds=30)
    assert inputs.packml_mode == 1
    assert inputs.counters == {
        "anode_cut_count": (105.0, T0 + timedelta(seconds=40)),
        "cathode_cut_count": (90.0, T0 + timedelta(seconds=25)),
    }
    assert inputs.last_mode is not None
    assert (inputs.last_mode.mode, inputs.last_mode.state) == ("automatic", "activated")
    assert list(inputs.active_alarms) == [11030]
    assert inputs.active_alarms[11030].state == "active"
    assert inputs.last_seen == T0 + timedelta(minutes=9)


async def test_latest_state_inputs_empty(store):
    inputs = await store.latest_state_inputs(7)
    assert inputs.packml_state is None
    assert inputs.packml_state_at is None
    assert inputs.packml_mode is None
    assert inputs.counters == {}
    assert inputs.last_mode is None
    assert inputs.active_alarms == {}
    assert inputs.last_seen is None


async def test_last_seen_covers_alarms_and_modes(store):
    await store.write(
        [
            batch(point_on(E7, "x", 1, T0)),
            alarm(1, T0 + timedelta(minutes=1), event_id="a"),
            mode("automatic", T0 + timedelta(minutes=2)),
        ]
    )
    assert (await store.latest_state_inputs(7)).last_seen == T0 + timedelta(minutes=2)


async def test_write_twice_is_idempotent(store):
    end = T0 + timedelta(hours=2)
    events = [
        batch(
            point_on(E7, "x", 10, T0 + timedelta(minutes=1)),
            point_on(E7, "x", 20, T0 + timedelta(minutes=1, seconds=10)),
        ),
        alarm(7, T0 + timedelta(minutes=2), event_id="a"),
        alarm(7, T0 + timedelta(minutes=3), state="reset", event_id="a"),
        mode("automatic", T0 + timedelta(minutes=4)),
    ]
    await store.write(events)
    await store.write(events)
    (series,) = await store.series(E7, ["x"], T0, end, 60)
    assert series.points == [(ms(T0 + timedelta(minutes=1)), 15.0)]
    assert await store.alarm_counts_per_stacker(T0, end) == {7: 1}
    assert len(await store.alarms(None, T0, end, None, 10)) == 2
    top = await store.top_alarms(7, T0, end, 10, 2)
    assert [(t.alert_number, t.count) for t in top] == [(7, 1)]


async def test_write_empty_is_noop(store):
    await store.write([])
    await store.write([batch()])
    assert await store.list_tags("de.sz") == []


async def collect(events) -> list:
    return [event async for event in events]


async def test_iter_events_orders_by_time_and_filters_stackers(store):
    t = T0 + timedelta(minutes=1)
    await store.write(
        [
            batch(
                point_on(E7, "x", 3, t + timedelta(minutes=25)),
                point_on(E7, "x", "text", t),
                point_on(M8, "x", 9, t),
                point_on(E7, "y", 2, t + timedelta(minutes=12)),
            ),
            alarm(5, t, event_id="a"),
            alarm(6, t, stacker=8, event_id="b"),
            mode("automatic", t),
            mode("manual", t + timedelta(minutes=11), stacker=8),
            alarm(5, t + timedelta(minutes=30), state="reset", event_id="a"),
        ]
    )
    events = await collect(store.iter_events([7], T0, T0 + timedelta(hours=1)))
    times = [e.items[0].timestamp if isinstance(e, TagBatch) else e.timestamp for e in events]
    assert times == sorted(times)
    assert [e.kind for e in events] == ["mode", "tags", "alarm", "tags", "tags", "alarm"]
    assert all(
        (e.items[0].asset_path if isinstance(e, TagBatch) else e.asset_path).split("/")[3] == "7"
        for e in events
    )


async def test_iter_events_yields_one_point_batches_without_gateway_time_or_unit(store):
    t = T0 + timedelta(minutes=2)
    await store.write([batch(point_on(E7, "x", 1.5, t, unit="m/s"))])
    (event,) = await collect(store.iter_events([7], T0, T0 + timedelta(hours=1)))
    assert isinstance(event, TagBatch) and len(event.items) == 1
    stored = event.items[0]
    assert (stored.asset_path, stored.tag, stored.value, stored.timestamp) == (E7, "x", 1.5, t)
    assert stored.unit is None and stored.gateway_ts == t
    assert (stored.quality, stored.source, stored.raw_key) == ("good", "replay", "x")


async def test_iter_events_orders_points_of_one_instant_mode_state_counter_process(store):
    t = T0 + timedelta(minutes=2)
    await store.write(
        [
            batch(
                point_on(E7, "e_stacking_separator_tension", 3.0, t),
                point_on(M7, "z_process", 1.0, t),
                point_on(M7, "machine_packml_state", 6, t),
                point_on(M7, "a_process", 1.0, t),
                point_on(M7, "anode_cut_count", 4, t),
                point_on(M7, "machine_packml_mode", 1, t),
            ),
            batch(point_on(M7, "machine_packml_state", 2, t - timedelta(seconds=1))),
        ]
    )

    events = await collect(store.iter_events([7], T0, T0 + timedelta(hours=1)))

    assert [(e.items[0].tag, e.items[0].timestamp == t) for e in events] == [
        ("machine_packml_state", False),
        ("machine_packml_mode", True),
        ("machine_packml_state", True),
        ("anode_cut_count", True),
        ("e_stacking_separator_tension", True),
        ("a_process", True),
        ("z_process", True),
    ]


async def test_iter_events_window_is_half_open_and_spans_chunks(store):
    end = T0 + timedelta(minutes=40)
    await store.write(
        [
            batch(
                point_on(E7, "x", 0, T0 - timedelta(seconds=1)),
                point_on(E7, "x", 1, T0),
                point_on(E7, "x", 2, T0 + timedelta(minutes=10)),
                point_on(E7, "x", 3, T0 + timedelta(minutes=39, seconds=59)),
                point_on(E7, "x", 4, end),
            )
        ]
    )
    values = [e.items[0].value for e in await collect(store.iter_events([7], T0, end))]
    assert values == [1, 2, 3]
    assert await collect(store.iter_events([], T0, end)) == []


async def test_points_and_modes_window(store):
    await store.write(
        [
            batch(
                point_on(E7, "x", 3, T0 + timedelta(minutes=3)),
                point_on(E7, "x", 1, T0 + timedelta(minutes=1)),
                point_on(E7, "y", 7, T0 + timedelta(minutes=2)),
                point_on(M7, "x", 8, T0 + timedelta(minutes=2)),
                point_on(M8, "x", 9, T0 + timedelta(minutes=2)),
                point_on(E7, "x", 5, T0 + timedelta(hours=2)),
            ),
            mode("manual", T0 + timedelta(minutes=5)),
            mode("automatic", T0 + timedelta(minutes=4)),
            mode("automatic", T0 + timedelta(minutes=6), stacker=8),
            mode("manual", T0 + timedelta(hours=3)),
        ]
    )
    end = T0 + timedelta(hours=1)
    found = await store.points("de.sz/cp/stacking/7", ["x", "y"], T0, end)
    assert [(p.asset_path, p.tag, p.value) for p in found] == [
        (E7, "x", 1),
        (E7, "y", 7),
        (M7, "x", 8),
        (E7, "x", 3),
    ]
    assert found[0].unit is None and found[0].gateway_ts == found[0].timestamp
    assert [p.value for p in await store.points(E7, ["x"], T0, end)] == [1, 3]
    assert [p.value for p in await store.points(E7, ["x"], T0, end, limit=1)] == [1]
    assert await store.points(E7, ["missing"], T0, end) == []
    assert [p.value for p in await store.points(E7, ["x"], T0, end, limit=None)] == [1, 3]
    found_modes = await store.modes(7, T0, end)
    assert [(m.mode, m.timestamp) for m in found_modes] == [
        ("automatic", T0 + timedelta(minutes=4)),
        ("manual", T0 + timedelta(minutes=5)),
    ]
    assert await store.modes(9, T0, end) == []


async def test_points_without_a_limit_return_every_row_past_the_default_cap(store):
    count = 10_003
    await store.write(
        [batch(*(point_on(E7, "x", i, T0 + timedelta(milliseconds=i)) for i in range(count)))]
    )
    end = T0 + timedelta(hours=1)

    capped = await store.points(E7, ["x"], T0, end)
    found = await store.points(E7, ["x"], T0, end, limit=None)

    assert len(capped) == 10_000
    assert [p.value for p in found] == list(range(count))


async def test_iter_events_skips_long_empty_spans_and_keeps_order_and_filters(store):
    first, last = T0, T0 + timedelta(days=30)
    await store.write(
        [
            batch(point_on(E7, "x", 1, first), point_on(M8, "x", 9, T0 + timedelta(days=10))),
            alarm(5, last, event_id="late"),
            mode("manual", last),
            batch(point_on(E7, "x", 2, last + timedelta(minutes=25))),
            alarm(6, T0 + timedelta(days=90), event_id="at-the-end"),
        ]
    )
    end = T0 + timedelta(days=90)

    events = await collect(store.iter_events([7], T0 - timedelta(days=1), end))

    assert [e.kind for e in events] == ["tags", "mode", "alarm", "tags"]
    assert [e.items[0].value if isinstance(e, TagBatch) else e.timestamp for e in events] == [
        1,
        last,
        last,
        2,
    ]
    assert await collect(store.iter_events([7], last + timedelta(hours=1), end)) == []


async def test_latest_point_before_is_the_newest_strictly_earlier_point(store):
    await store.write(
        [
            batch(
                point_on(M7, "s", 6, T0 - timedelta(hours=3)),
                point_on(M7, "s", 2, T0 - timedelta(hours=1), unit="x"),
                point_on(M7, "s", 9, T0),
                point_on(M7, "other", 5, T0 - timedelta(minutes=30)),
                point_on(M8, "s", 4, T0 - timedelta(minutes=10)),
            )
        ]
    )

    latest = await store.latest_point_before("de.sz/cp/stacking/7", "s", T0, LOOKBACK)

    assert latest is not None
    assert (latest.asset_path, latest.tag, latest.value) == (M7, "s", 2)
    assert latest.timestamp == T0 - timedelta(hours=1)
    assert latest.unit is None and latest.gateway_ts == latest.timestamp
    older = await store.latest_point_before(M7, "s", T0 - timedelta(hours=1), LOOKBACK)
    assert older is not None and older.value == 6
    assert await store.latest_point_before(M7, "s", T0 - timedelta(hours=3), LOOKBACK) is None
    assert await store.latest_point_before(M7, "missing", T0, LOOKBACK) is None
    assert await store.latest_point_before("de.sz/cp/stacking/9", "s", T0, LOOKBACK) is None


async def test_latest_point_before_looks_back_the_given_time(store):
    lookback = timedelta(days=12)
    inside = T0 - lookback + timedelta(minutes=1)
    outside = T0 - lookback - timedelta(minutes=1)
    await store.write([batch(point_on(M7, "s", 6, inside), point_on(M7, "old", 1, outside))])

    found = await store.latest_point_before(M7, "s", T0, lookback)

    assert found is not None and found.value == 6
    assert await store.latest_point_before(M7, "old", T0, lookback) is None
    wider = await store.latest_point_before(M7, "old", T0, lookback + timedelta(hours=1))
    assert wider is not None and wider.value == 1


async def test_drop_raw_before(store):
    old = T0 - timedelta(days=31)
    await store.write(
        [
            batch(point_on(E7, "x", 1, T0), point_on(E7, "x", 2, old)),
            alarm(1, T0, event_id="new"),
            alarm(2, old, event_id="old"),
            mode("automatic", T0),
            mode("manual", old),
        ]
    )
    await store.drop_raw_before(T0 - timedelta(days=30))
    window = (old - timedelta(days=1), T0 + timedelta(hours=1))
    assert [p.value for p in await store.points(E7, ["x"], *window)] == [1]
    assert [a.alert_number for a in await store.alarms(None, *window, None, 10)] == [1]
    assert [m.mode for m in await store.modes(7, *window)] == ["automatic"]

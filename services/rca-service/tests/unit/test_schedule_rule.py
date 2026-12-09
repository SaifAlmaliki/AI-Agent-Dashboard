"""The schedule rules, pinned to today's TypeScript by tests/fixtures/schedule_vectors.json.

Regenerate the vectors from the repo root:
node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON \\
    services/rca-service/tests/fixtures/make_schedule_vectors.ts
(the flag is the one `npm test` uses).
lib/schedules/rule.test.ts runs the same file against the TS rules.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from rca.domains.schedules.rule import (
    crons_for,
    default_widget_rule,
    is_valid_timezone,
    next_run_after,
    normalize_rule,
    rule_problem,
    spread,
)
from rca.domains.schedules.schemas import Daily, Interval, Once, ScheduleRule, Weekly

VECTORS = json.loads(
    Path(__file__).parents[1].joinpath("fixtures", "schedule_vectors.json").read_text("utf-8")
)
RULE = TypeAdapter(ScheduleRule)


def _when(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _cases() -> list:
    return [
        pytest.param(group, row, id=f"{group}-{index}")
        for group, rows in VECTORS.items()
        for index, row in enumerate(rows)
    ]


def _iso(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@pytest.mark.parametrize(("group", "row"), _cases())
def test_vectors(group: str, row: dict) -> None:
    if group == "next_run_after":
        got = _iso(
            next_run_after(
                RULE.validate_python(row["rule"]), row["timezone"], row["seed"], _when(row["after"])
            )
        )
    elif group == "rule_problem":
        got = rule_problem(
            RULE.validate_python(row["rule"]), row["timezone"], row["seed"], _when(row["now"])
        )
    elif group == "crons_for":
        got = crons_for(RULE.validate_python(row["rule"]), row["seed"])
    else:
        assert group == "default_widget_rule", f"no test for vector group {group}"
        got = default_widget_rule(row["seed"]).model_dump(mode="json")
    assert got == row["expected"]


def test_vector_file_covers_every_group_and_kind() -> None:
    assert set(VECTORS) == {"next_run_after", "rule_problem", "crons_for", "default_widget_rule"}
    for group in ("next_run_after", "rule_problem", "crons_for"):
        assert {row["rule"]["kind"] for row in VECTORS[group]} == {
            "once",
            "interval",
            "daily",
            "weekly",
            "monthly",
        }


def test_spread_walks_code_points_and_counts_an_astral_character_as_its_high_surrogate() -> None:
    # TS: for (const char of seed) hash = (hash * 31 + char.charCodeAt(0)) % 3600
    assert spread("", 15) == 0
    assert spread("a", 1000) == 97
    assert spread("ab", 3600) == (97 * 31 + 98) % 3600
    assert spread("\U0001f4c8", 3600) == 0xD83D % 3600
    assert spread("\U0001f4c8", 3600) == spread("\ud83d", 3600)


def test_normalize_rule_sorts_and_dedupes_lists_only() -> None:
    assert normalize_rule(Daily(kind="daily", times=["18:00", "08:00", "18:00"])).times == [
        "08:00",
        "18:00",
    ]
    assert normalize_rule(Weekly(kind="weekly", days=[3, 1, 3, 0], time="09:00")).days == [0, 1, 3]
    once = Once(kind="once", date="2026-12-05", time="08:00")
    assert normalize_rule(once) == once


def test_normalize_rule_leaves_its_input_alone() -> None:
    rule = Daily(kind="daily", times=["18:00", "08:00"])
    normalize_rule(rule)
    assert rule.times == ["18:00", "08:00"]


@pytest.mark.parametrize(
    "name",
    [
        "UTC",
        "utc",
        "Europe/Berlin",
        "europe/berlin",
        "America/New_York",
        "Asia/Kolkata",
        "Etc/GMT+1",
    ],
)
def test_valid_timezones(name: str) -> None:
    assert is_valid_timezone(name)


@pytest.mark.parametrize(
    "name",
    [
        "",
        " ",
        "Mars/Olympus",
        "Europe/Berlin ",
        "../etc/passwd",
        "Europe/",
        "/Europe/Berlin",
        "Z",
        "+02:00",
        "-05:30",
        "+0200",
        "+02",
        "Factory",
        "factory",
    ],
)
def test_invalid_timezones(name: str) -> None:
    assert not is_valid_timezone(name)


def test_dates_past_what_python_can_hold_are_none_not_an_overflow() -> None:
    last_day = Once(kind="once", date="9999-12-31", time="23:59")
    now = datetime(2026, 12, 9, tzinfo=UTC)
    for zone in ("America/New_York", "Europe/Berlin", "Asia/Kolkata", "UTC"):
        assert rule_problem(last_day, zone, "s", now) == "Pick a date within the next year."
    assert next_run_after(last_day, "America/New_York", "s", now) is None
    # the cron scan runs off the end of the calendar the same way
    near_end = datetime(9999, 12, 31, 23, 50, tzinfo=UTC)
    assert (
        next_run_after(Daily(kind="daily", times=["08:00"]), "America/New_York", "s", near_end)
        is None
    )
    assert (
        next_run_after(Interval(kind="interval", minutes=15), "Asia/Kolkata", "s", near_end) is None
    )


def test_the_error_contract_is_value_error_for_a_naive_moment_or_an_unknown_zone() -> None:
    rule = Daily(kind="daily", times=["08:00"])
    now = datetime(2026, 1, 1, tzinfo=UTC)
    with pytest.raises(ValueError, match="Unknown timezone"):
        next_run_after(rule, "Mars/Olympus", "s", now)
    assert rule_problem(rule, "Mars/Olympus", "s", now) == "That timezone isn't recognized."


def test_a_naive_datetime_is_refused() -> None:
    rule = Daily(kind="daily", times=["08:00"])
    with pytest.raises(ValueError, match="timezone"):
        next_run_after(rule, "UTC", "seed", datetime(2026, 1, 1))
    with pytest.raises(ValueError, match="timezone"):
        rule_problem(rule, "UTC", "seed", datetime(2026, 1, 1))


def test_results_are_utc_aware_datetimes() -> None:
    got = next_run_after(
        Daily(kind="daily", times=["08:00"]), "Europe/Berlin", "s", datetime(2026, 6, 1, tzinfo=UTC)
    )
    assert got == datetime(2026, 6, 1, 6, 0, tzinfo=UTC)
    assert got is not None and got.utcoffset().total_seconds() == 0


@pytest.mark.parametrize(
    "rule",
    [
        {"kind": "once", "date": "2026-12-05", "time": "08:00"},
        {"kind": "interval", "minutes": 15},
        {"kind": "interval", "minutes": 720},
        {"kind": "daily", "times": ["00:00", "23:59", "12:30", "08:05"]},
        {"kind": "weekly", "days": [0, 6], "time": "09:15"},
        {"kind": "weekly", "days": [3, 1, 3, 0], "time": "09:15"},
        {"kind": "monthly", "day": 28, "time": "23:30"},
        {"kind": "once", "date": "2026-02-30", "time": "08:00"},
    ],
)
def test_schema_accepts_what_the_ts_schema_accepts(rule: dict) -> None:
    assert RULE.validate_python(rule).model_dump(mode="json") == rule


@pytest.mark.parametrize(
    "rule",
    [
        {"kind": "once", "date": "2026-13-01", "time": "08:00"},
        {"kind": "once", "date": "2026-00-10", "time": "08:00"},
        {"kind": "once", "date": "2026-12-32", "time": "08:00"},
        {"kind": "once", "date": "2026-12-00", "time": "08:00"},
        {"kind": "once", "date": "26-12-05", "time": "08:00"},
        {"kind": "once", "date": "2026-12-05\n", "time": "08:00"},
        {"kind": "once", "date": "٢٠٢٦-١٢-٠٥", "time": "08:00"},
        {"kind": "once", "date": "2026-12-05", "time": "24:00"},
        {"kind": "once", "date": "2026-12-05", "time": "8:00"},
        {"kind": "once", "date": "2026-12-05", "time": "08:60"},
        {"kind": "once", "date": "2026-12-05", "time": "08:00\n"},
        {"kind": "interval", "minutes": 10},
        {"kind": "interval", "minutes": "15"},
        {"kind": "interval", "minutes": True},
        {"kind": "daily", "times": []},
        {"kind": "daily", "times": ["01:00", "02:00", "03:00", "04:00", "05:00"]},
        {"kind": "weekly", "days": [], "time": "08:00"},
        {"kind": "weekly", "days": [7], "time": "08:00"},
        {"kind": "weekly", "days": [-1], "time": "08:00"},
        {"kind": "weekly", "days": ["1"], "time": "08:00"},
        {"kind": "weekly", "days": [0, 1, 2, 3, 4, 5, 6, 0], "time": "08:00"},
        {"kind": "monthly", "day": 29, "time": "08:00"},
        {"kind": "monthly", "day": 0, "time": "08:00"},
        {"kind": "monthly", "day": 1.5, "time": "08:00"},
        {"kind": "yearly", "time": "08:00"},
        {"minutes": 15},
    ],
)
def test_schema_refuses_what_the_ts_schema_refuses(rule: dict) -> None:
    with pytest.raises(ValidationError):
        RULE.validate_python(rule)


def test_schema_ignores_unknown_fields_like_the_ts_schema() -> None:
    rule = RULE.validate_python({"kind": "interval", "minutes": 30, "extra": 1})
    assert rule == Interval(kind="interval", minutes=30)
    assert rule.model_dump(mode="json") == {"kind": "interval", "minutes": 30}

from datetime import UTC, datetime, timedelta, timezone

import pytest

from rca.core.clock import SourceClock


def dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def test_replay_clock_follows_events():
    c = SourceClock("replay")
    c.observe(dt("2026-11-19T12:00:00+00:00"))
    c.observe(dt("2026-11-19T11:00:00+00:00"))
    assert c.now() == dt("2026-11-19T12:00:00+00:00")


def test_replay_clock_uses_wall_clock_before_first_observation():
    before = datetime.now(UTC)
    now = SourceClock("replay").now()
    assert before <= now <= datetime.now(UTC)
    assert now.tzinfo is not None


def test_live_clock_ignores_observations():
    c = SourceClock("live")
    c.observe(dt("2020-01-01T00:00:00+00:00"))
    assert datetime.now(UTC) - c.now() < timedelta(seconds=5)


def test_observe_rejects_naive_datetime():
    with pytest.raises(ValueError):
        SourceClock("replay").observe(datetime(2026, 11, 19, 12, 0))


def test_replay_clock_returns_utc():
    c = SourceClock("replay")
    c.observe(datetime(2026, 11, 19, 13, 0, tzinfo=timezone(timedelta(hours=1))))
    assert c.now().utcoffset() == timedelta(0)
    assert c.now() == dt("2026-11-19T12:00:00+00:00")

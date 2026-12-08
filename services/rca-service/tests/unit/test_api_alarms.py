from datetime import timedelta

from structlog.testing import capture_logs
from tests.fixtures.builders import T0, alarm

from rca.api.routers import alarms as alarms_router

DUPLEX = "Duplex detection not enabled"
DUPLEX_REASON = "Duplex detection is not enabled; informational"


def worded(number: int, ts, text: str, **kwargs):
    return alarm(number, ts, **kwargs).model_copy(update={"text": text})


def _numbers(response) -> list[int]:
    assert response.status_code == 200
    return [a["alert_number"] for a in response.json()]


async def test_journal_marks_ignored(running_client, replay_settings, auth, store):
    await store.write(
        [
            alarm(51176, T0 - timedelta(seconds=10)),
            worded(60001, T0 - timedelta(seconds=5), DUPLEX),
            alarm(60002, T0),
        ]
    )
    async with running_client(replay_settings) as (c, _):
        everything = (await c.get("/v1/alarms", headers=auth)).json()
        kept = await c.get("/v1/alarms", params={"include_ignored": False}, headers=auth)
    by_number = {a["alert_number"]: a for a in everything}
    assert [a["alert_number"] for a in everything] == [60002, 60001, 51176]
    assert by_number[60001]["ignored"] is True
    assert by_number[60001]["ignore_reason"] == DUPLEX_REASON
    assert by_number[51176]["ignored"] is False and by_number[51176]["ignore_reason"] is None
    assert _numbers(kept) == [60002, 51176]


async def test_journal_filters_station_text_type_and_stacker(
    running_client, replay_settings, auth, store
):
    await store.write(
        [
            worded(1, T0 - timedelta(seconds=40), "Tank level 50% low", station="E"),
            worded(2, T0 - timedelta(seconds=30), "Tank level 500 low", station="C"),
            worded(3, T0 - timedelta(seconds=20), "Valve stuck", station="C", alert_type="warning"),
            worded(4, T0 - timedelta(seconds=10), "Tank level 50% low", station="C", stacker=3),
            worded(5, T0, "Tank level 50% low", station="C"),
        ]
    )
    async with running_client(replay_settings) as (c, _):

        async def ask(**params) -> list[int]:
            return _numbers(await c.get("/v1/alarms", params=params, headers=auth))

        assert await ask(q="50%") == [5, 4, 1]
        assert await ask(q="50%", station="C") == [5, 4]
        assert await ask(q="50%", station="C", stacker=7) == [5]
        assert await ask(type="warning", q="valve") == [3]
        assert await ask(q="50_") == []


async def test_journal_cursor_keeps_ties(running_client, replay_settings, auth, store):
    older = [alarm(100 + i, T0 - timedelta(minutes=5 + i)) for i in range(2)]
    ties = [alarm(10 + i, T0) for i in range(5)]
    await store.write([*older, *ties])
    async with running_client(replay_settings) as (c, _):
        page = await c.get("/v1/alarms", params={"limit": 3}, headers=auth)
        rest = await c.get(
            "/v1/alarms", params={"limit": 3, "before": T0.isoformat()}, headers=auth
        )
        exact = await c.get("/v1/alarms", params={"limit": 5}, headers=auth)
    assert _numbers(page) == [10, 11, 12, 13, 14]
    assert _numbers(rest) == [100, 101]
    assert _numbers(exact) == [10, 11, 12, 13, 14]


async def test_journal_cursor_pages_walk_every_alarm_once(
    running_client, replay_settings, auth, store
):
    offsets = [0, 0, 1, 2] * 2
    stamps = [T0 - timedelta(seconds=s, minutes=i // 4) for i, s in enumerate(offsets)]
    await store.write([alarm(i + 1, t) for i, t in enumerate(stamps)])
    seen: list[int] = []
    params: dict = {"limit": 3}
    async with running_client(replay_settings) as (c, _):
        for _ in range(10):
            page = (await c.get("/v1/alarms", params=params, headers=auth)).json()
            if not page:
                break
            seen += [a["alert_number"] for a in page]
            params["before"] = page[-1]["timestamp"]
    assert sorted(seen) == list(range(1, len(stamps) + 1))


async def test_journal_window_ends_at_before(running_client, replay_settings, auth, store):
    await store.write([alarm(i, T0 - timedelta(hours=i)) for i in range(4)])
    async with running_client(replay_settings) as (c, _):
        r = await c.get(
            "/v1/alarms",
            params={"before": (T0 - timedelta(hours=1)).isoformat(), "hours": 4},
            headers=auth,
        )
    assert _numbers(r) == [2, 3]


async def test_journal_rejects_a_naive_before(client, auth):
    r = await client.get("/v1/alarms", params={"before": "2026-11-19T12:00:00"}, headers=auth)
    assert r.status_code == 422


async def test_top_alarms_exclude_ignored(running_client, replay_settings, auth, store):
    await store.write(
        [worded(60001, T0 - timedelta(minutes=i + 1), DUPLEX) for i in range(10)]
        + [alarm(51176, T0)]
    )
    async with running_client(replay_settings) as (c, _):
        r = await c.get("/v1/alarms/top", params={"stacker": 7}, headers=auth)
    assert [a["alert_number"] for a in r.json()] == [51176]


async def test_per_stacker_excludes_ignored(running_client, replay_settings, auth, store):
    await store.write(
        [
            worded(60001, T0 - timedelta(minutes=1), DUPLEX),
            worded(60002, T0 - timedelta(minutes=2), DUPLEX, stacker=3),
            alarm(51176, T0),
            alarm(51177, T0, stacker=3),
        ]
    )
    async with running_client(replay_settings) as (c, _):
        r = await c.get("/v1/alarms/per-stacker", headers=auth)
    counts = {row["stacker"]: row["count"] for row in r.json()}
    assert counts[7] == 1 and counts[3] == 1 and counts[1] == 0


async def test_journal_warns_when_the_tied_rows_hit_the_cap(
    running_client, replay_settings, auth, store, monkeypatch
):
    monkeypatch.setattr(alarms_router, "MAX_TIED_ROWS", 2)
    await store.write([alarm(10 + i, T0) for i in range(5)])
    async with running_client(replay_settings) as (c, _):
        with capture_logs() as logs:
            r = await c.get("/v1/alarms", params={"limit": 3}, headers=auth)
    assert _numbers(r) == [10, 11]
    warned = [e for e in logs if e["event"] == "journal_ties_truncated"]
    assert len(warned) == 1 and warned[0]["limit"] == 2

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from tests.conftest import ROOT, make_token
from tests.fixtures.events import T0, alarm, point, tags

from rca.core.models import HeartbeatEvent
from rca.ingest.memory import InMemoryStore

PROTECTED = [
    "/v1/meta",
    "/v1/assets",
    "/v1/assets/7",
    "/v1/tags?asset=de.sz/cp/stacking/7",
    "/v1/series?asset=de.sz/cp/stacking/7/E&tags=a",
    "/v1/alarms",
    "/v1/alarms/per-stacker",
    "/v1/alarms/top",
]


async def eventually(check, timeout: float = 2.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while not check():
        assert asyncio.get_running_loop().time() < deadline, "condition not reached"
        await asyncio.sleep(0.01)


# --- auth ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("path", PROTECTED)
async def test_requires_token(client, path):
    assert (await client.get(path)).status_code == 401


async def test_rejects_bad_expired_and_foreign_tokens(client, test_settings):
    expired = make_token(test_settings, now=1_700_000_000)
    foreign = make_token(test_settings, secret="y" * 32)
    for header in (
        {"Authorization": "Bearer not-a-jwt"},
        {"Authorization": f"Bearer {expired}"},
        {"Authorization": f"Bearer {foreign}"},
        {"Authorization": "Basic dXNlcjpwdw=="},
    ):
        r = await client.get("/v1/assets", headers=header)
        assert r.status_code == 401
        assert r.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("role", ["admin", "engineer", "operator", "member"])
async def test_every_role_is_accepted(client, test_settings, role):
    headers = {"Authorization": f"Bearer {make_token(test_settings, role=role)}"}
    assert (await client.get("/v1/assets", headers=headers)).status_code == 200


async def test_health_needs_no_token(client):
    assert (await client.get("/v1/health")).status_code == 200


# --- /ready -------------------------------------------------------------------------------------


async def test_ready_503_when_bus_down(client):
    r = await client.get("/v1/ready")
    assert r.status_code == 503 and r.json() == {"db": True, "bus": False}


async def test_ready_200_when_db_and_bus_are_up(running_client):
    async with running_client() as (c, app):
        await eventually(lambda: app.state.runtime.consumer.connected)
        r = await c.get("/v1/ready")
    assert r.status_code == 200 and r.json() == {"db": True, "bus": True}


async def test_ready_503_when_db_down(running_client, store):
    async def down() -> bool:
        return False

    store.ping = down
    async with running_client() as (c, app):
        await eventually(lambda: app.state.runtime.consumer.connected)
        r = await c.get("/v1/ready")
    assert r.status_code == 503 and r.json() == {"db": False, "bus": True}


async def test_ready_503_after_the_bus_source_ends(running_client, bus):
    async with running_client() as (c, app):
        await eventually(lambda: app.state.runtime.consumer.connected)
        await bus.end()
        await eventually(lambda: not app.state.runtime.consumer.connected)
        r = await c.get("/v1/ready")
    assert r.status_code == 503 and r.json()["bus"] is False


# --- /meta --------------------------------------------------------------------------------------


async def test_meta_reports_source_mode(running_client, replay_settings, store):
    await store.write([alarm(1, T0)])
    async with running_client(replay_settings) as (c, _):
        r = await c.get("/v1/meta", headers=_auth(replay_settings))
    body = r.json()
    assert body["source_mode"] == "replay"
    assert body["overview_stackers"] == list(range(1, 33)) and body["rca_stackers"] == [7]
    assert body["freshness_s"] == 300 and body["version"]
    assert body["now"].startswith("2026-11-19T12:00:00")


async def test_meta_live_mode_uses_the_wall_clock(client, auth):
    body = (await client.get("/v1/meta", headers=auth)).json()
    assert body["source_mode"] == "live" and not body["now"].startswith("2026-11-19")


async def test_meta_reports_detect_last_seen(running_client, bus, replay_settings):
    async with running_client(replay_settings) as (c, app):
        headers = _auth(replay_settings)
        assert (await c.get("/v1/meta", headers=headers)).json()["detect_last_seen"] is None

        await bus.push(HeartbeatEvent(sent_at=T0, live=False))
        await bus.push(alarm(1, T0))  # barrier: the heartbeat was handled before it
        await eventually(lambda: app.state.runtime.clock.observed)
        assert (await c.get("/v1/meta", headers=headers)).json()["detect_last_seen"] is None

        before = datetime.now(UTC)
        await bus.push(HeartbeatEvent(sent_at=T0))
        await eventually(lambda: app.state.runtime.consumer.detect_last_seen is not None)
        seen = (await c.get("/v1/meta", headers=headers)).json()["detect_last_seen"]
    assert before <= datetime.fromisoformat(seen) <= datetime.now(UTC)


def _auth(settings) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token(settings)}"}


# --- /assets ------------------------------------------------------------------------------------


async def test_assets_lists_32_with_7_clickable(client, auth):
    body = (await client.get("/v1/assets", headers=auth)).json()
    assert body["area_code"] == "OP100" and body["area_name"] == "Stacking area"
    assert len(body["stackers"]) == 32
    assert [s["number"] for s in body["stackers"] if s["in_rca_scope"]] == [7]
    seven = body["stackers"][6]
    assert seven["path"] == "de.sz/cp/stacking/7"
    assert seven["state"]["stacker"] == 7 and seven["state"]["status"] == "unconfirmed"


async def test_stacker_detail_lists_stations_with_tags_in_template_order(client, auth, store):
    await store.write(
        [
            tags(
                point(7, "M", "machine_packml_state", 6, T0),
                point(7, "E", "e_stacking_x", 1.5, T0, sub="Cut"),
                point(7, "E", "e_stacking_y", 2.5, T0),
                point(8, "A", "anode_x", 9, T0),
            )
        ]
    )
    r = await client.get("/v1/assets/7", headers=auth)
    body = r.json()
    assert r.status_code == 200 and body["number"] == 7 and body["path"] == "de.sz/cp/stacking/7"
    assert [s["code"] for s in body["stations"]] == ["E", "M"]  # template order, no empty ones
    station = body["stations"][0]
    assert station["name"] == "E stacking" and station["path"] == "de.sz/cp/stacking/7/E"
    assert {t["tag"] for t in station["tags"]} == {"e_stacking_x", "e_stacking_y"}
    assert station["tags"][0]["asset_path"].startswith("de.sz/cp/stacking/7/E")


async def test_stacker_detail_404_outside_scope(client, auth):
    assert (await client.get("/v1/assets/12", headers=auth)).status_code == 404
    assert (await client.get("/v1/assets/99", headers=auth)).status_code == 404
    assert (await client.get("/v1/assets/x", headers=auth)).status_code == 422


async def test_assets_state_is_warmed_from_the_store_on_startup(
    running_client, replay_settings, store
):
    await store.write([tags(point(7, "M", "machine_packml_state", 6, T0))])
    async with running_client(replay_settings) as (c, _):
        body = (await c.get("/v1/assets", headers=_auth(replay_settings))).json()
    seven = body["stackers"][6]["state"]
    assert seven["status"] == "running" and seven["packml_state"] == 6


# --- /tags --------------------------------------------------------------------------------------


async def test_tags_lists_under_the_asset_prefix(client, auth, store):
    await store.write(
        [tags(point(7, "E", "a", 1.0, T0), point(7, "M", "b", 2.0, T0), point(8, "E", "c", 3, T0))]
    )
    r = await client.get("/v1/tags", params={"asset": "de.sz/cp/stacking/7"}, headers=auth)
    assert r.status_code == 200 and [t["tag"] for t in r.json()] == ["a", "b"]
    r = await client.get("/v1/tags", params={"asset": "de.sz/cp/stacking/7/E/"}, headers=auth)
    assert [t["tag"] for t in r.json()] == ["a"]


@pytest.mark.parametrize("params", [{}, {"asset": ""}, {"asset": "  "}, {"asset": "/"}])
async def test_tags_requires_a_non_empty_asset(client, auth, params):
    assert (await client.get("/v1/tags", params=params, headers=auth)).status_code == 422


# --- /series ------------------------------------------------------------------------------------


class SpyStore(InMemoryStore):
    def __init__(self, template):
        super().__init__(template)
        self.series_calls = []

    async def series(self, asset_path, tags, start, end, step_s):
        self.series_calls.append((asset_path, tags, start, end, step_s))
        return await super().series(asset_path, tags, start, end, step_s)


@pytest.fixture
def spy(template) -> SpyStore:
    return SpyStore(template)


SERIES = "/v1/series"
ASSET = "de.sz/cp/stacking/7/E"


async def test_series_returns_bucketed_points(running_client, spy, test_settings):
    await spy.write(
        [tags(*(point(7, "E", "t", float(i), T0 + timedelta(seconds=i)) for i in range(30)))]
    )
    params = {
        "asset": ASSET,
        "tags": "t,t, missing",
        "start": T0.isoformat(),
        "end": (T0 + timedelta(seconds=30)).isoformat(),
        "step_s": 10,
    }
    async with running_client(store=spy) as (c, _):
        r = await c.get(SERIES, params=params, headers=_auth(test_settings))
    body = r.json()
    assert r.status_code == 200 and [s["tag"] for s in body] == ["t", "missing"]
    assert [v for _, v in body[0]["points"]] == [4.5, 14.5, 24.5] and body[1]["points"] == []
    assert spy.series_calls[0][1] == ["t", "missing"]


async def test_series_rejects_11_tags_and_no_tags(client, auth):
    many = ",".join(f"t{i}" for i in range(11))
    for tag_list in (many, "", " , "):
        r = await client.get(SERIES, params={"asset": ASSET, "tags": tag_list}, headers=auth)
        assert r.status_code == 422
    ten = ",".join(f"t{i}" for i in range(10))
    assert (
        await client.get(SERIES, params={"asset": ASSET, "tags": ten}, headers=auth)
    ).status_code == 200


async def test_series_validates_window_and_step(client, auth):
    base = {"asset": ASSET, "tags": "t"}
    start, end = "2026-11-19T12:00:00Z", "2026-11-19T13:00:00Z"
    for bad in (
        {"start": end, "end": start},
        {"start": start, "end": start},
        {"start": start, "end": end, "step_s": 0},
        {"start": "2026-11-19T12:00:00", "end": end},  # naive datetime
        {"asset": ""},
    ):
        r = await client.get(SERIES, params={**base, **bad}, headers=auth)
        assert r.status_code == 422, bad


async def test_series_raises_the_step_to_cap_buckets_at_5000(running_client, spy, test_settings):
    days = 10
    params = {
        "asset": ASSET,
        "tags": "t",
        "start": T0.isoformat(),
        "end": (T0 + timedelta(days=days)).isoformat(),
        "step_s": 1,
    }
    async with running_client(store=spy) as (c, _):
        assert (await c.get(SERIES, params=params, headers=_auth(test_settings))).status_code == 200
    step = spy.series_calls[0][4]
    assert step == 173 and days * 86400 / step <= 5000  # ceil(864000 / 5000)


async def test_series_defaults_to_the_last_hour_of_the_source_clock(
    running_client, spy, replay_settings
):
    await spy.write([tags(point(7, "E", "t", 1.0, T0))])
    params = {"asset": ASSET, "tags": "t"}
    async with running_client(replay_settings, store=spy) as (c, _):
        r = await c.get(SERIES, params=params, headers=_auth(replay_settings))
    _, _, start, end, step = spy.series_calls[0]
    assert end - start == timedelta(hours=1) and start < T0 < end and step == 10
    assert r.json()[0]["points"][0][1] == 1.0  # the event stamped exactly "now" is inside


# --- /alarms ------------------------------------------------------------------------------------

BAD_WINDOWS = [
    ("/v1/alarms", {"hours": 0}),
    ("/v1/alarms", {"hours": 169}),
    ("/v1/alarms", {"limit": 0}),
    ("/v1/alarms", {"limit": 1001}),
    ("/v1/alarms", {"type": "fatal"}),
    ("/v1/alarms/per-stacker", {"hours": 0}),
    ("/v1/alarms/per-stacker", {"hours": 169}),
    ("/v1/alarms/top", {"buckets": 0}),
    ("/v1/alarms/top", {"buckets": 97}),
    ("/v1/alarms/top", {"limit": 0}),
    ("/v1/alarms/top", {"limit": 21}),
    ("/v1/alarms/top", {"hours": 0}),
    ("/v1/alarms/top", {"hours": 169}),
]


@pytest.mark.parametrize(("path", "params"), BAD_WINDOWS)
async def test_alarm_endpoints_validate_inputs(client, auth, path, params):
    assert (await client.get(path, params=params, headers=auth)).status_code == 422


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/v1/alarms", {"hours": 168, "limit": 1000}),
        ("/v1/alarms/per-stacker", {"hours": 168}),
        ("/v1/alarms/top", {"hours": 168, "limit": 20, "buckets": 96}),
        ("/v1/alarms/top", {"hours": 1, "limit": 1, "buckets": 1}),
    ],
)
async def test_alarm_endpoints_accept_the_limits(client, auth, path, params):
    assert (await client.get(path, params=params, headers=auth)).status_code == 200


@pytest.fixture
async def alarm_store(store):
    await store.write(
        [
            alarm(10, T0 - timedelta(hours=2)),
            alarm(10, T0 - timedelta(hours=1)),
            alarm(11, T0 - timedelta(minutes=30), alert_type="warning"),
            alarm(12, T0, stacker=3),
            alarm(10, T0 - timedelta(hours=30)),
        ]
    )
    return store


async def test_alarms_filters_and_orders(alarm_store, running_client, replay_settings):
    async with running_client(replay_settings) as (c, _):
        h = _auth(replay_settings)
        everything = (await c.get("/v1/alarms", headers=h)).json()
        stacker7 = (await c.get("/v1/alarms", params={"stacker": 7}, headers=h)).json()
        warnings = (await c.get("/v1/alarms", params={"type": "warning"}, headers=h)).json()
        limited = (await c.get("/v1/alarms", params={"limit": 1}, headers=h)).json()
        wide = (await c.get("/v1/alarms", params={"hours": 48}, headers=h)).json()
    assert [a["alert_number"] for a in everything] == [12, 11, 10, 10]  # 24 h, newest first
    assert [a["alert_number"] for a in stacker7] == [11, 10, 10]
    assert [a["alert_number"] for a in warnings] == [11]
    assert [a["alert_number"] for a in limited] == [12]
    assert len(wide) == 5


async def test_alarms_per_stacker_has_one_entry_per_overview_stacker(
    alarm_store, running_client, replay_settings
):
    async with running_client(replay_settings) as (c, _):
        r = await c.get("/v1/alarms/per-stacker", headers=_auth(replay_settings))
    counts = {row["stacker"]: row["count"] for row in r.json()}
    assert len(r.json()) == 32 and counts[7] == 3 and counts[3] == 1 and counts[1] == 0


async def test_top_alarms_window_uses_source_clock(alarm_store, running_client, replay_settings):
    async with running_client(replay_settings) as (c, _):
        r = await c.get(
            "/v1/alarms/top",
            params={"stacker": 7, "hours": 24, "limit": 5, "buckets": 24},
            headers=_auth(replay_settings),
        )
        default_stacker = await c.get("/v1/alarms/top", headers=_auth(replay_settings))
    top = r.json()
    assert [(a["alert_number"], a["count"]) for a in top] == [(10, 2), (11, 1)]
    assert len(top[0]["buckets"]) == 24 and sum(top[0]["buckets"]) == 2
    assert default_stacker.json() == top


async def test_live_mode_windows_use_the_wall_clock(alarm_store, running_client, test_settings):
    async with running_client(test_settings) as (c, _):
        r = await c.get("/v1/alarms/top", params={"stacker": 7}, headers=_auth(test_settings))
        listed = await c.get("/v1/alarms", headers=_auth(test_settings))
    assert r.json() == [] and listed.json() == []


# --- bus -> tracker -----------------------------------------------------------------------------


async def test_bus_events_update_the_state_served_by_assets(running_client, bus, replay_settings):
    async with running_client(replay_settings) as (c, app):
        await bus.push(tags(point(7, "M", "machine_packml_state", 6, T0)))
        await eventually(lambda: app.state.runtime.tracker.snapshot()[6].status == "running")
        body = (await c.get("/v1/assets", headers=_auth(replay_settings))).json()
    assert body["stackers"][6]["state"]["status"] == "running"


# --- app factory --------------------------------------------------------------------------------


def test_module_level_app_is_built_lazily_from_the_environment(monkeypatch):
    from rca.api import app as app_module
    from rca.core.settings import get_settings

    monkeypatch.setenv("RCA_DATABASE_URL", "postgresql+asyncpg://u:p@localhost/twin")
    monkeypatch.setenv("RCA_SHARED_SECRET", "z" * 32)
    monkeypatch.setenv("TEMPLATE_PATH", str(ROOT / "config" / "stacker.yaml"))
    monkeypatch.setattr(app_module, "_app", None)
    get_settings.cache_clear()
    try:
        assert app_module.app is app_module.app
        assert (
            app_module.app.state.runtime.settings.RCA_SHARED_SECRET.get_secret_value() == "z" * 32
        )
    finally:
        get_settings.cache_clear()


async def test_a_failed_startup_warm_recovers_once_the_store_answers(
    running_client, replay_settings, store, monkeypatch
):
    monkeypatch.setattr("rca.workers.bus_consumer.WARM_RETRY_S", 0.01)
    await store.write([tags(point(7, "M", "machine_packml_state", 6, T0))])
    real, calls = store.latest_state_inputs, []

    async def flaky(stacker):
        calls.append(stacker)
        if len(calls) <= 2:
            raise ConnectionError("database is starting")
        return await real(stacker)

    store.latest_state_inputs = flaky
    async with running_client(replay_settings) as (c, _):

        async def seven():
            body = (await c.get("/v1/assets", headers=_auth(replay_settings))).json()
            return body["stackers"][6]["state"]["status"]

        deadline = asyncio.get_running_loop().time() + 2
        while await seven() != "running":
            assert asyncio.get_running_loop().time() < deadline, "warm never recovered"
            await asyncio.sleep(0.01)

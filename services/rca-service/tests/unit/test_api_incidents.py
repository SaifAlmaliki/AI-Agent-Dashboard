import asyncio
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
from tests.conftest import make_stream_token, session_principal
from tests.fixtures.builders import T0, alarm, anomaly, batch, incident, point
from tests.helpers import StaticPrincipals

from rca.api.routers import incidents as incidents_router
from rca.core.models import Anomaly, Incident, ModeEvent, Stop, incident_id, stop_id
from rca.ingest.hub import IncidentMessage, StreamFilter

STATE = "machine_packml_state"
INCIDENT = incident(ended_at=T0 + timedelta(seconds=45), status="resolved", downtime_s=45.0)
NOW = T0 + timedelta(hours=12)
PROTECTED_GET = [
    "/v1/stops",
    "/v1/incidents",
    f"/v1/incidents/{INCIDENT.id}",
    "/v1/anomalies",
]


def stop(seconds: float = 0, duration: float = 45.0, **over) -> Stop:
    started = T0 + timedelta(seconds=seconds)
    fields = {
        "id": stop_id(7, started),
        "stacker": 7,
        "started_at": started,
        "ended_at": started + timedelta(seconds=duration),
        "duration_s": duration,
        "packml_state": 2,
        "packml_mode": 1,
        "short": duration < 30,
        "source": "replay",
    }
    return Stop(**{**fields, **over})


def closed(a: Anomaly, started_at=None) -> Anomaly:
    """An anomaly that has ended: an open one overlaps every later window."""
    started_at = started_at or a.started_at
    return a.model_copy(
        update={"started_at": started_at, "ended_at": started_at + timedelta(minutes=1)}
    )


@pytest.fixture
async def api(running_client, replay_settings, store):
    """Replay-mode API whose source clock reads NOW (set by the stored PackML point)."""
    await store.write([batch(point(STATE, 6, NOW))])
    async with running_client(replay_settings) as (c, app):
        yield c, app


@pytest.fixture
async def seeded(derived, store):
    await derived.upsert_incident(INCIDENT)
    await derived.upsert_stop(stop(incident_id=INCIDENT.id))
    await derived.upsert_anomaly(anomaly())
    await store.write(
        [
            batch(point(STATE, 6, T0 - timedelta(seconds=60))),
            batch(point(STATE, 6, T0 - timedelta(seconds=30))),
            batch(point(STATE, 2, T0)),
            batch(point(STATE, 6, T0 + timedelta(seconds=45))),
            alarm(51176, T0 - timedelta(seconds=5)),
            alarm(60000, T0 - timedelta(seconds=4), alert_type="info"),
            alarm(60001, T0 - timedelta(seconds=3)).model_copy(
                update={"text": "Duplex detection not enabled"}
            ),
            alarm(51176, T0 + timedelta(seconds=20), state="reset"),
            ModeEvent(
                asset_path="de.sz/cp/stacking/7/M",
                stacker=7,
                mode="Manual",
                state="activated",
                timestamp=T0 + timedelta(seconds=5),
                source="replay",
            ),
        ]
    )


# --- auth and validation ------------------------------------------------------------------------


@pytest.mark.parametrize("path", PROTECTED_GET)
async def test_reads_require_a_token(client, path):
    assert (await client.get(path)).status_code == 401


async def test_dismiss_requires_a_token(client):
    r = await client.post(f"/v1/incidents/{INCIDENT.id}/dismiss", json={"reason": "noise"})
    assert r.status_code == 401


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/v1/stops", {"hours": 0}),
        ("/v1/stops", {"hours": 721}),
        ("/v1/stops", {"limit": 1001}),
        ("/v1/stops", {"stacker": 0}),
        ("/v1/incidents", {"hours": 721}),
        ("/v1/incidents", {"limit": 501}),
        ("/v1/incidents", {"status": "closed"}),
        ("/v1/anomalies", {"hours": 0}),
        ("/v1/anomalies", {"limit": 1001}),
        ("/v1/incidents/not-a-uuid", {}),
    ],
)
async def test_reads_reject_out_of_range_parameters(client, auth, path, params):
    assert (await client.get(path, params=params, headers=auth)).status_code == 422


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/v1/stops", {"hours": 720, "limit": 1000}),
        ("/v1/incidents", {"hours": 720, "limit": 500}),
        ("/v1/anomalies", {"hours": 720, "limit": 1000}),
    ],
)
async def test_reads_accept_the_limits(client, auth, path, params):
    assert (await client.get(path, params=params, headers=auth)).status_code == 200


# --- stops --------------------------------------------------------------------------------------


async def test_stops_hide_short_by_default(api, auth, derived):
    c, _ = api
    await derived.upsert_stop(stop(0))
    await derived.upsert_stop(stop(100, duration=10))

    default = (await c.get("/v1/stops", headers=auth)).json()
    everything = (await c.get("/v1/stops", params={"includeShort": True}, headers=auth)).json()
    other = (await c.get("/v1/stops", params={"stacker": 3}, headers=auth)).json()

    assert [s["short"] for s in default] == [False]
    assert [s["short"] for s in everything] == [True, False]  # newest first
    assert other == []


# --- incidents ----------------------------------------------------------------------------------


async def test_incidents_window_uses_source_clock(api, auth, derived):
    c, _ = api
    await derived.upsert_incident(INCIDENT)  # 12 h before the clock, weeks before the wall clock

    wide = (await c.get("/v1/incidents", params={"hours": 168}, headers=auth)).json()
    narrow = (await c.get("/v1/incidents", params={"hours": 6}, headers=auth)).json()

    assert [i["id"] for i in wide] == [str(INCIDENT.id)] and narrow == []


async def test_incidents_filter_by_stacker_and_status(api, auth, derived):
    c, _ = api
    other = incident(
        id=incident_id(3, T0), stacker=3, started_at=T0 + timedelta(minutes=5), status="open"
    )
    await derived.upsert_incident(INCIDENT)
    await derived.upsert_incident(other)

    async def ids(**params) -> list[str]:
        r = await c.get("/v1/incidents", params={"hours": 168, **params}, headers=auth)
        return [i["id"] for i in r.json()]

    assert await ids() == [str(other.id), str(INCIDENT.id)]
    assert await ids(stacker=7) == [str(INCIDENT.id)]
    assert await ids(status="open") == [str(other.id)]
    assert await ids(limit=1) == [str(other.id)]


async def test_incident_detail_404(client, auth):
    r = await client.get(f"/v1/incidents/{INCIDENT.id}", headers=auth)
    assert r.status_code == 404


async def alarm_codes(c, auth, **params) -> list[int]:
    r = await c.get(f"/v1/incidents/{INCIDENT.id}", params=params, headers=auth)
    return [i["code"] for i in r.json()["timeline"] if i["kind"] == "alarm"]


async def test_incident_detail_collects_the_stops_anomalies_and_timeline(api, auth, seeded):
    c, _ = api

    body = (await c.get(f"/v1/incidents/{INCIDENT.id}", headers=auth)).json()

    assert body["incident"]["id"] == str(INCIDENT.id)
    assert [s["startedAt"] for s in body["stops"]] == ["2026-11-19T12:00:00Z"]
    assert [a["tag"] for a in body["anomalies"]] == ["c_stacking_separator_tension"]
    assert body["windowStart"] == "2026-11-19T11:50:00Z"
    assert body["windowEnd"] == "2026-11-19T12:02:45Z"
    assert body["truncated"] is False
    kinds = [(i["kind"], i["code"]) for i in body["timeline"]]
    assert kinds == [
        ("packml", 6),
        ("alarm", 51176),
        ("packml", 2),
        ("stop", 2),
        ("anomaly", None),
        ("mode", None),
        ("alarm", 51176),
        ("packml", 6),
    ]


async def test_incident_detail_keeps_the_lead_up_alarms_and_says_when_it_cut_the_rest(
    api, auth, seeded, monkeypatch
):
    c, _ = api
    everything = {"showInfo": True, "showIgnored": True}

    monkeypatch.setattr(incidents_router, "DETAIL_ALARM_LIMIT", 4)
    exact = (await c.get(f"/v1/incidents/{INCIDENT.id}", params=everything, headers=auth)).json()
    monkeypatch.setattr(incidents_router, "DETAIL_ALARM_LIMIT", 3)
    cut = (await c.get(f"/v1/incidents/{INCIDENT.id}", params=everything, headers=auth)).json()

    assert exact["truncated"] is False
    assert cut["truncated"] is True
    codes = [(i["code"], i["alarmState"]) for i in cut["timeline"] if i["kind"] == "alarm"]
    assert codes == [(51176, "active"), (60000, "active"), (60001, "active")]


async def test_incident_detail_cuts_anomalies_from_the_end_and_flags_it(
    api, auth, seeded, derived, monkeypatch
):
    c, _ = api
    await derived.upsert_anomaly(
        anomaly().model_copy(
            update={"tag": "later_tag", "id": uuid4(), "started_at": T0 + timedelta(seconds=30)}
        )
    )
    monkeypatch.setattr(incidents_router, "DETAIL_ANOMALY_LIMIT", 1)

    body = (await c.get(f"/v1/incidents/{INCIDENT.id}", headers=auth)).json()

    assert body["truncated"] is True
    assert [a["tag"] for a in body["anomalies"]] == ["c_stacking_separator_tension"]


async def test_incident_detail_packml_lane_ends_on_the_last_state_past_the_default_read_cap(
    api, auth, seeded, store
):
    c, _ = api
    flaps = 10_005
    await store.write(
        [
            batch(point(STATE, 2 if i % 2 else 6, T0 + timedelta(seconds=46, milliseconds=i)))
            for i in range(flaps)
        ]
    )

    body = (await c.get(f"/v1/incidents/{INCIDENT.id}", headers=auth)).json()

    lane = [i for i in body["timeline"] if i["kind"] == "packml"]
    assert lane[-1]["code"] == (2 if (flaps - 1) % 2 else 6)
    assert lane[-1]["until"] == body["windowEnd"]
    assert body["truncated"] is False


async def test_incident_detail_starts_the_packml_lane_with_the_state_from_before_the_window(
    api, auth, seeded, store
):
    c, _ = api
    await store.write([batch(point(STATE, 6, T0 - timedelta(hours=5)))])

    body = (await c.get(f"/v1/incidents/{INCIDENT.id}", headers=auth)).json()

    first = body["timeline"][0]
    assert (first["kind"], first["code"], first["at"]) == ("packml", 6, body["windowStart"])
    assert first["until"] == "2026-11-19T12:00:00Z"  # the stop; the later 6s are no change
    assert [(i["kind"], i["code"]) for i in body["timeline"] if i["kind"] == "packml"] == [
        ("packml", 6),
        ("packml", 2),
        ("packml", 6),
    ]


async def test_incident_detail_finds_a_state_that_has_not_changed_for_the_whole_retention(
    api, auth, seeded, store
):
    c, app = api
    retention = timedelta(days=app.state.runtime.settings.RETENTION_DAYS)
    await store.write([batch(point(STATE, 6, T0 - retention + timedelta(days=1)))])

    body = (await c.get(f"/v1/incidents/{INCIDENT.id}", headers=auth)).json()

    first = body["timeline"][0]
    assert (first["kind"], first["code"], first["at"]) == ("packml", 6, body["windowStart"])


async def test_incident_detail_shows_ignored_and_info_alarms_on_request(api, auth, seeded):
    c, _ = api

    assert await alarm_codes(c, auth) == [51176, 51176]
    assert await alarm_codes(c, auth, showInfo=True) == [51176, 60000, 51176]
    ignored = await alarm_codes(c, auth, showIgnored=True)
    assert ignored == [51176, 60001, 51176]


async def test_incident_detail_show_ignored_alone_includes_ignored_info_alarms(
    api, auth, seeded, store
):
    c, _ = api
    await store.write(
        [
            alarm(60002, T0 - timedelta(seconds=2), alert_type="info").model_copy(
                update={"text": "Duplex detection not enabled"}
            )
        ]
    )

    assert 60002 not in await alarm_codes(c, auth)
    assert 60002 in await alarm_codes(c, auth, showIgnored=True)
    assert 60002 not in await alarm_codes(c, auth, showInfo=True)


async def test_incident_detail_packml_items_carry_the_status_in_the_mode_in_effect(
    api, auth, seeded, store
):
    c, _ = api
    mode = "machine_packml_mode"
    await store.write(
        [
            batch(point(mode, 1, T0 - timedelta(hours=5))),
            batch(point(mode, 3, T0 - timedelta(seconds=40))),
        ]
    )

    body = (await c.get(f"/v1/incidents/{INCIDENT.id}", headers=auth)).json()

    packml = [(i["code"], i["status"]) for i in body["timeline"] if i["kind"] == "packml"]
    # 6 -> manual from -40 s (suspended); the stop is stopped; the final 6 is manual too
    assert packml == [(6, "running"), (6, "suspended"), (2, "stopped"), (6, "suspended")]
    assert all(i.get("status") is None for i in body["timeline"] if i["kind"] != "packml")


async def test_an_open_incident_window_runs_to_the_source_clock(api, auth, derived):
    c, _ = api
    await derived.upsert_incident(INCIDENT.model_copy(update={"ended_at": None, "status": "open"}))

    body = (await c.get(f"/v1/incidents/{INCIDENT.id}", headers=auth)).json()

    assert body["windowEnd"] == "2026-11-20T00:02:00Z"  # NOW + 2 min


# --- dismiss ------------------------------------------------------------------------------------


async def test_dismiss_stores_who_and_409_on_repeat(client, auth, derived):
    await derived.upsert_incident(INCIDENT)
    url = f"/v1/incidents/{INCIDENT.id}/dismiss"

    first = await client.post(url, json={"reason": "  Planned changeover  "}, headers=auth)
    again = await client.post(url, json={"reason": "again"}, headers=auth)

    assert first.status_code == 200
    body = first.json()
    assert body["status"] == "dismissed" and body["dismissReason"] == "Planned changeover"
    assert body["dismissedBy"] == "Test operator" and body["dismissedBySub"] == "user-operator"
    assert body["dismissedAt"] is not None
    assert again.status_code == 409
    assert again.json() == {
        "detail": "incident is already dismissed",
        "code": "incident_already_dismissed",
    }
    stored = await derived.get_incident(INCIDENT.id)
    assert isinstance(stored, Incident) and stored.dismissed_by == "Test operator"
    assert stored.dismissed_by_sub == "user-operator"


async def test_dismiss_unknown_incident_is_404(client, auth):
    r = await client.post(
        f"/v1/incidents/{INCIDENT.id}/dismiss", json={"reason": "x"}, headers=auth
    )
    assert r.status_code == 404


@pytest.mark.parametrize("reason", ["   ", "", "x" * 501])
async def test_dismiss_rejects_blank_reason(client, auth, derived, reason):
    await derived.upsert_incident(INCIDENT)
    url = f"/v1/incidents/{INCIDENT.id}/dismiss"

    assert (await client.post(url, json={"reason": reason}, headers=auth)).status_code == 422
    assert (await client.post(url, json={}, headers=auth)).status_code == 422
    assert (await derived.get_incident(INCIDENT.id)).status == "resolved"


async def test_dismiss_accepts_500_characters(client, auth, derived):
    await derived.upsert_incident(INCIDENT)
    url = f"/v1/incidents/{INCIDENT.id}/dismiss"

    r = await client.post(url, json={"reason": "x" * 500}, headers=auth)

    assert r.status_code == 200


async def test_dismiss_is_broadcast_on_the_stream(api, auth, derived):
    c, app = api
    await derived.upsert_incident(INCIDENT)
    queue = app.state.runtime.hub.register(StreamFilter(assets=["de.sz/cp/stacking/7"]))

    await c.post(f"/v1/incidents/{INCIDENT.id}/dismiss", json={"reason": "noise"}, headers=auth)

    message = await asyncio.wait_for(queue.get(), timeout=2)
    assert isinstance(message, IncidentMessage)
    assert message.item.id == INCIDENT.id and message.item.status == "dismissed"


async def test_a_rejected_dismiss_is_not_broadcast(api, auth, derived):
    c, app = api
    await derived.upsert_incident(INCIDENT)
    url = f"/v1/incidents/{INCIDENT.id}/dismiss"
    await c.post(url, json={"reason": "noise"}, headers=auth)
    queue = app.state.runtime.hub.register(StreamFilter(assets=["de.sz/cp/stacking/7"]))

    await c.post(url, json={"reason": "again"}, headers=auth)

    assert queue.qsize() == 0


# --- anomalies ----------------------------------------------------------------------------------


async def test_anomalies_default_to_the_last_24_hours_of_the_source_clock(api, auth, derived):
    c, _ = api
    await derived.upsert_anomaly(anomaly().model_copy(update={"started_at": NOW}))
    await derived.upsert_anomaly(closed(anomaly()))  # 12 h before the clock: inside 24 h

    default = (await c.get("/v1/anomalies", headers=auth)).json()
    narrow = (await c.get("/v1/anomalies", params={"hours": 6}, headers=auth)).json()

    assert len(default) == 2 and len(narrow) == 1
    assert (await c.get("/v1/anomalies", params={"stacker": 3}, headers=auth)).json() == []


async def test_anomalies_fixed_window(api, auth, derived):
    c, _ = api
    old = closed(anomaly(), NOW - timedelta(days=10))
    await derived.upsert_anomaly(old)
    window = {
        "start": (NOW - timedelta(days=11)).isoformat(),
        "end": (NOW - timedelta(days=9)).isoformat(),
    }

    fixed = await c.get("/v1/anomalies", params=window, headers=auth)
    default = await c.get("/v1/anomalies", headers=auth)

    assert [a["tag"] for a in fixed.json()] == ["c_stacking_separator_tension"]
    assert default.json() == []
    only_start = await c.get("/v1/anomalies", params={"start": window["start"]}, headers=auth)
    only_end = await c.get("/v1/anomalies", params={"end": window["end"]}, headers=auth)
    assert only_start.status_code == 422 and only_end.status_code == 422


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (timedelta(days=0), timedelta(days=0)),
        (timedelta(days=0), timedelta(days=1)),
        (timedelta(days=31), timedelta(days=0)),
    ],
)
async def test_anomalies_fixed_window_must_be_ordered_and_at_most_30_days(api, auth, start, end):
    c, _ = api
    params = {"start": (NOW - start).isoformat(), "end": (NOW - end).isoformat()}
    assert (await c.get("/v1/anomalies", params=params, headers=auth)).status_code == 422


async def test_anomalies_accept_a_30_day_window(api, auth):
    c, _ = api
    params = {"start": (NOW - timedelta(days=30)).isoformat(), "end": NOW.isoformat()}
    assert (await c.get("/v1/anomalies", params=params, headers=auth)).status_code == 200


async def test_operator_can_dismiss(client, session_auth, derived):
    await derived.upsert_incident(INCIDENT)
    r = await client.post(
        f"/v1/incidents/{INCIDENT.id}/dismiss", json={"reason": "noise"}, headers=session_auth()
    )
    assert r.status_code == 200 and r.json()["status"] == "dismissed"


async def test_dismiss_stores_name_and_sub(build_app, derived):
    """Who dismissed comes from the session principal, never from the request."""
    grace = session_principal("engineer", sub="sub-42", name="Grace Engineer")
    app = build_app(principals=StaticPrincipals({"grace-token": grace}))
    await derived.upsert_incident(INCIDENT)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post(
            f"/v1/incidents/{INCIDENT.id}/dismiss",
            json={"reason": "noise", "dismissedBy": "Mallory"},
            headers={"Authorization": "Bearer grace-token"},
        )
    assert r.status_code == 200
    stored = await derived.get_incident(INCIDENT.id)
    assert (stored.dismissed_by, stored.dismissed_by_sub) == ("Grace Engineer", "sub-42")


async def test_a_stream_token_is_refused_as_a_bearer(client, test_settings, derived):
    await derived.upsert_incident(INCIDENT)
    stream = make_stream_token(test_settings, role="admin")
    r = await client.post(
        f"/v1/incidents/{INCIDENT.id}/dismiss",
        json={"reason": "noise"},
        headers={"Authorization": f"Bearer {stream}"},
    )
    assert (r.status_code, r.json()["code"]) == (401, "unauthorized")
    assert (await derived.get_incident(INCIDENT.id)).status == "resolved"
    listed = await client.get("/v1/incidents", headers={"Authorization": f"Bearer {stream}"})
    assert listed.status_code == 401

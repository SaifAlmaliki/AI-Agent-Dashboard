import json
import time
from datetime import timedelta

import jwt
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from tests.conftest import make_stream_token
from tests.fixtures.builders import T0, alarm, anomaly, batch, incident, point

from rca.core.models import AnomalyEvent, HeartbeatEvent, IncidentEvent

E7 = "de.sz/cp/stacking/7/E"


@pytest.fixture
def app(build_app, replay_settings):
    return build_app(replay_settings)


@pytest.fixture
def ws_client(app):
    with TestClient(app) as client:
        yield client


def url(settings, assets: str = "", token: str | None = None) -> str:
    token = make_stream_token(settings) if token is None else token
    return f"/v1/stream?token={token}&assets={assets}"


def push(client: TestClient, bus, event) -> None:
    client.portal.call(bus.push, event)


def receive(ws) -> dict:
    return json.loads(ws.receive_text())


def test_stream_sends_hello_then_state(ws_client, bus, replay_settings):
    with ws_client.websocket_connect(url(replay_settings)) as ws:
        hello = receive(ws)
        assert hello["type"] == "hello" and hello["sourceMode"] == "replay"
        assert [s["stacker"] for s in hello["states"]] == list(range(1, 33))

        push(ws_client, bus, alarm(10, T0))
        assert receive(ws)["type"] == "alarm"
        state = receive(ws)
        assert state["type"] == "state"
        assert state["item"]["stacker"] == 7 and state["item"]["activeAlarms"] == 1


def test_stream_forwards_only_the_requested_assets(ws_client, bus, replay_settings):
    with ws_client.websocket_connect(
        url(replay_settings, assets=f"{E7},de.sz/cp/stacking/9")
    ) as ws:
        assert receive(ws)["type"] == "hello"
        push(
            ws_client,
            bus,
            batch(
                point("kept", 1.0, T0, 7, "E"),
                point("dropped", 2.0, T0, 7, "A"),
                point("also_kept", 3.0, T0, 9, "M"),
            ),
        )
        push(ws_client, bus, alarm(10, T0 + timedelta(seconds=1)))
        message = receive(ws)
        assert message["type"] == "tags"
        assert [p["tag"] for p in message["items"]] == ["kept", "also_kept"]
        assert receive(ws)["type"] == "alarm"


def test_stream_without_assets_skips_tag_messages(ws_client, bus, replay_settings):
    with ws_client.websocket_connect(url(replay_settings)) as ws:
        receive(ws)
        push(ws_client, bus, batch(point("x", 1.0, T0, 7, "E")))
        push(ws_client, bus, alarm(10, T0))
        assert receive(ws)["type"] == "alarm"


def test_stream_forwards_incident_and_anomaly_without_assets_filter(
    ws_client, bus, replay_settings
):
    with ws_client.websocket_connect(url(replay_settings)) as ws:
        receive(ws)
        push(ws_client, bus, IncidentEvent(asset_path="de.sz/cp/stacking/7", item=incident()))
        push(ws_client, bus, AnomalyEvent(item=anomaly()))
        first, second = receive(ws), receive(ws)
        assert first["type"] == "incident" and first["item"]["stacker"] == 7
        assert first["item"]["status"] == "open"
        assert second["type"] == "anomaly" and second["item"]["detector"] == "zscore"


def test_stream_does_not_forward_heartbeats(ws_client, bus, replay_settings):
    with ws_client.websocket_connect(url(replay_settings)) as ws:
        receive(ws)
        push(ws_client, bus, HeartbeatEvent(sent_at=T0))
        push(ws_client, bus, alarm(10, T0))
        assert receive(ws)["type"] == "alarm"


def test_stream_sends_state_when_packml_changes(ws_client, bus, replay_settings):
    with ws_client.websocket_connect(url(replay_settings)) as ws:
        receive(ws)
        push(ws_client, bus, batch(point("machine_packml_state", 6, T0)))
        state = receive(ws)
        assert state["type"] == "state"
        assert state["item"]["status"] == "running" and state["item"]["packmlState"] == 6


def test_stream_rejects_bad_token(ws_client, replay_settings):
    expired = make_stream_token(replay_settings, now=1_700_000_000)
    foreign = make_stream_token(replay_settings, secret="y" * 32)
    for token in ("not-a-jwt", expired, foreign, ""):
        with pytest.raises(WebSocketDisconnect) as exc:
            with ws_client.websocket_connect(url(replay_settings, token=token)):
                pass
        assert exc.value.code == 1008


def test_stream_rejects_missing_token(ws_client):
    with pytest.raises(WebSocketDisconnect) as exc:
        with ws_client.websocket_connect("/v1/stream"):
            pass
    assert exc.value.code == 1008


def test_stream_origin_check(ws_client, replay_settings):
    path = url(replay_settings)
    with pytest.raises(WebSocketDisconnect) as exc:
        with ws_client.websocket_connect(path, headers={"origin": "https://evil.example"}):
            pass
    assert exc.value.code == 1008
    for origin in ("http://localhost:3000", "http://127.0.0.1:3000/"):
        with ws_client.websocket_connect(path, headers={"origin": origin}) as ws:
            assert receive(ws)["type"] == "hello"
    with ws_client.websocket_connect(path) as ws:  # no Origin header (non-browser client)
        assert receive(ws)["type"] == "hello"


def test_stream_origin_list_comes_from_settings(build_app, replay_settings):
    settings = replay_settings.model_copy(
        update={"RCA_ALLOWED_ORIGINS": "https://twin.example, http://localhost:3000"}
    )
    with TestClient(build_app(settings)) as client:
        headers = {"origin": "https://twin.example"}
        with client.websocket_connect(url(settings), headers=headers) as ws:
            assert receive(ws)["type"] == "hello"


def test_stream_unregisters_the_client_on_disconnect(ws_client, app, replay_settings):
    hub = app.state.runtime.hub
    with ws_client.websocket_connect(url(replay_settings)) as ws:
        receive(ws)
        assert hub.client_count == 1
    deadline = time.monotonic() + 2
    while hub.client_count and time.monotonic() < deadline:
        time.sleep(0.01)
    assert hub.client_count == 0


def test_app_shutdown_stops_the_bus_consumer(build_app, replay_settings):
    app = build_app(replay_settings)
    with TestClient(app) as client:
        with client.websocket_connect(url(replay_settings)) as ws:
            receive(ws)
    assert app.state.runtime.consumer.connected is False


# --- the stream token ---------------------------------------------------------------------------


def test_stream_token_works_on_the_websocket(ws_client, replay_settings, session_auth):
    r = ws_client.post("/v1/auth/stream-token", headers=session_auth("operator"))
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"token", "expiresIn"} and body["expiresIn"] == 60
    with ws_client.websocket_connect(url(replay_settings, token=body["token"])) as ws:
        assert receive(ws)["type"] == "hello"


def test_the_stream_token_is_made_for_the_signed_in_role(ws_client, replay_settings, session_auth):
    for role in ("operator", "engineer", "admin"):
        token = ws_client.post("/v1/auth/stream-token", headers=session_auth(role)).json()["token"]
        claims = jwt.decode(token, options={"verify_signature": False})
        assert (claims["role"], claims["use"], claims["aud"]) == (role, "stream", "blyzk-stream")


def test_the_stream_token_needs_a_session(ws_client, test_settings):
    assert ws_client.post("/v1/auth/stream-token").status_code == 401
    stream = make_stream_token(test_settings)  # a stream token can't mint another one
    again = ws_client.post("/v1/auth/stream-token", headers={"Authorization": f"Bearer {stream}"})
    assert (again.status_code, again.json()["code"]) == (401, "unauthorized")


def test_a_session_token_is_not_a_stream_token(ws_client, replay_settings):
    with pytest.raises(WebSocketDisconnect) as exc:
        with ws_client.websocket_connect(url(replay_settings, token="session-token-operator")):
            pass
    assert exc.value.code == 1008


def test_stream_frames_use_camel_case_keys(ws_client, bus, replay_settings):
    with ws_client.websocket_connect(url(replay_settings, assets=E7)) as ws:
        receive(ws)
        push(ws_client, bus, batch(point("kept", 1.0, T0, 7, "E")))
        push(ws_client, bus, IncidentEvent(asset_path="de.sz/cp/stacking/7", item=incident()))
        tags, incident_frame = receive(ws), receive(ws)
    assert {"assetPath", "gatewayTs", "rawKey", "clockSkew"} <= set(tags["items"][0])
    assert {"startedAt", "downtimeS", "stopCount", "dismissedBy"} <= set(incident_frame["item"])
    for frame in (tags["items"][0], incident_frame["item"]):
        assert not any("_" in key for key in frame)

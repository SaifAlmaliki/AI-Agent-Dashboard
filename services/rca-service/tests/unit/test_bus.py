from datetime import UTC, datetime

import aiomqtt
import pytest

from rca.core.models import (
    AlarmEvent,
    Anomaly,
    AnomalyEvent,
    HeartbeatEvent,
    Incident,
    IncidentEvent,
    ModeEvent,
    TagBatch,
    TagPoint,
    anomaly_id,
    incident_id,
)
from rca.core.settings import Settings
from rca.ingest import bus
from rca.ingest.bus import BusPublisher, bus_subscribe, bus_topic

TS = datetime(2026, 1, 1, tzinfo=UTC)


def settings(**kw) -> Settings:
    return Settings(
        _env_file=None,
        RCA_DATABASE_URL="postgresql+asyncpg://u:p@localhost/twin",
        RCA_SHARED_SECRET="x" * 32,
        **kw,
    )


def point(asset_path: str) -> TagPoint:
    return TagPoint(
        asset_path=asset_path,
        tag="x",
        value=1.0,
        unit=None,
        quality="good",
        timestamp=TS,
        gateway_ts=TS,
        source="mqtt",
        raw_key="x",
    )


def alarm() -> AlarmEvent:
    return AlarmEvent(
        asset_path="de.sz/cp/stacking/7/E",
        stacker=7,
        station="E",
        alert_number=1,
        alert_type="alarm",
        text="t",
        state="active",
        timestamp=TS,
        event_id="e1",
        source="mqtt",
    )


def test_bus_topic_for_each_kind():
    batch = TagBatch(items=[point("de.sz/cp/stacking/7/E/Cut/Blade"), point("de.sz/cp/stacking/7")])
    assert bus_topic(batch) == "twin/v1/de.sz/cp/stacking/7/tags"
    assert bus_topic(alarm()) == "twin/v1/de.sz/cp/stacking/7/E/alarm"
    mode = ModeEvent(
        asset_path="de.sz/cp/stacking/7",
        stacker=7,
        mode="automatic",
        state="activated",
        timestamp=TS,
        source="mqtt",
    )
    assert bus_topic(mode) == "twin/v1/de.sz/cp/stacking/7/mode"


def test_bus_topic_for_derived_kinds():
    incident = Incident(
        id=incident_id(7, TS),
        stacker=7,
        title="Stop on stacker 07",
        started_at=TS,
        ended_at=None,
        downtime_s=0.0,
        stop_count=1,
        manual=False,
        status="open",
        source="live",
    )
    anomaly = Anomaly(
        id=anomaly_id(7, "tension", "zscore", TS),
        stacker=7,
        asset_path="de.sz/cp/stacking/7/E",
        tag="tension",
        detector="zscore",
        started_at=TS,
        peak=1.0,
        score=5.0,
        direction="high",
        source="live",
    )
    assert (
        bus_topic(IncidentEvent(asset_path="de.sz/cp/stacking/7", item=incident))
        == "twin/v1/de.sz/cp/stacking/7/incident"
    )
    assert bus_topic(AnomalyEvent(item=anomaly)) == "twin/v1/de.sz/cp/stacking/7/E/anomaly"
    assert bus_topic(HeartbeatEvent(sent_at=TS)) == "twin/v1/detect/heartbeat"


async def test_subscribe_yields_derived_messages(monkeypatch):
    heartbeat = HeartbeatEvent(sent_at=TS)
    _FakeClient.connects = 0
    _FakeClient.script = [[heartbeat.model_dump_json().encode()]]
    monkeypatch.setattr(bus.aiomqtt, "Client", _FakeClient)
    events = bus_subscribe(settings())
    assert await anext(events) == heartbeat
    await events.aclose()


def test_publisher_refuses_the_source_broker_in_live_mode():
    with pytest.raises(ValueError, match="source broker"):
        BusPublisher(
            settings(TWIN_SOURCE_MODE="live", MQTT_HOST="Plant.Example", BUS_HOST="plant.example")
        )


def test_publisher_allows_same_local_host_in_replay_mode_and_distinct_hosts():
    BusPublisher(settings(TWIN_SOURCE_MODE="replay", MQTT_HOST="localhost", BUS_HOST="localhost"))
    BusPublisher(settings(TWIN_SOURCE_MODE="live", MQTT_HOST="plant.example", BUS_HOST="mosquitto"))
    BusPublisher(settings(TWIN_SOURCE_MODE="live", BUS_HOST="mosquitto"))


@pytest.mark.parametrize(
    "host", ["mosquitto", "Mosquitto", "localhost", "127.0.0.1", "::1", "[::1]"]
)
def test_publisher_accepts_local_hosts(host):
    BusPublisher(settings(BUS_HOST=host))


@pytest.mark.parametrize(
    "host", ["plant.example", "10.0.0.5", "broker.mosquitto.example", "0.0.0.0"]
)
def test_publisher_refuses_a_non_local_bus_host(host):
    with pytest.raises(ValueError, match="not a local broker"):
        BusPublisher(settings(TWIN_SOURCE_MODE="replay", BUS_HOST=host))


def test_publisher_allows_a_non_local_host_only_with_the_process_override(monkeypatch):
    monkeypatch.setenv("TWIN_ALLOW_NONLOCAL_BUS", "1")
    BusPublisher(settings(BUS_HOST="bus.lab.example"))
    with pytest.raises(ValueError, match="source broker"):  # the source check still applies
        BusPublisher(settings(MQTT_HOST="bus.lab.example", BUS_HOST="bus.lab.example"))


def test_the_override_is_not_read_from_a_dotenv_file(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("TWIN_ALLOW_NONLOCAL_BUS=1\nBUS_HOST=bus.lab.example\n")
    monkeypatch.setenv("RCA_DATABASE_URL", "postgresql+asyncpg://u:p@localhost/twin")
    monkeypatch.setenv("RCA_SHARED_SECRET", "x" * 32)
    with pytest.raises(ValueError, match="not a local broker"):
        BusPublisher(Settings(_env_file=env_file))


class _Message:
    def __init__(self, payload: bytes):
        self.payload = payload
        self.topic = "twin/v1/x"


class _FakeClient:
    """Stands in for aiomqtt.Client; each connection follows the next scripted step."""

    script: list = []
    connects = 0

    def __init__(self, **_kw):
        pass

    async def __aenter__(self):
        step = _FakeClient.script[_FakeClient.connects]
        _FakeClient.connects += 1
        if isinstance(step, Exception):
            raise step
        self._payloads = step
        return self

    async def __aexit__(self, *_exc):
        return None

    async def subscribe(self, _topic):
        return None

    @property
    def messages(self):
        async def gen():
            for p in self._payloads:
                yield _Message(p)

        return gen()


async def test_subscribe_backs_off_exponentially_then_skips_bad_payloads(monkeypatch):
    good = alarm().model_dump_json().encode()
    _FakeClient.connects = 0
    _FakeClient.script = [aiomqtt.MqttError("down")] * 7 + [
        [b"not json", b'{"kind":"unknown"}', b"", good]
    ]
    monkeypatch.setattr(bus.aiomqtt, "Client", _FakeClient)
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    events = []
    async for event in bus_subscribe(settings(), sleep=fake_sleep):
        events.append(event)
        break

    assert sleeps == [1, 2, 4, 8, 16, 30, 30]
    assert events == [alarm()]


async def test_subscribe_reports_connection_status(monkeypatch):
    _FakeClient.connects = 0
    _FakeClient.script = [aiomqtt.MqttError("down"), [alarm().model_dump_json().encode()]]
    monkeypatch.setattr(bus.aiomqtt, "Client", _FakeClient)
    statuses: list[bool | str] = []

    async def fake_sleep(_delay: float) -> None:
        statuses.append("backoff")

    events = bus_subscribe(settings(), sleep=fake_sleep, on_status=statuses.append)
    assert await anext(events) == alarm()
    assert statuses == [
        False,
        "backoff",
        False,
        True,
    ]  # down before the backoff, up once subscribed
    await events.aclose()
    assert statuses[-1] is False


async def test_publisher_skips_empty_batches(monkeypatch):
    published: list[tuple[str, bytes]] = []

    class _Pub(_FakeClient):
        async def publish(self, topic, payload, qos=0):
            published.append((topic, payload))

    _FakeClient.connects = 0
    _FakeClient.script = [[]]
    monkeypatch.setattr(bus.aiomqtt, "Client", _Pub)
    async with BusPublisher(settings()) as pub:
        await pub.send([TagBatch(items=[]), alarm()])
    assert [t for t, _ in published] == ["twin/v1/de.sz/cp/stacking/7/E/alarm"]

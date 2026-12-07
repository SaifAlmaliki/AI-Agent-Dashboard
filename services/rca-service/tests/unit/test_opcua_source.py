import asyncio
from collections import Counter
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from asyncua import ua
from structlog.testing import capture_logs

from rca.connectors.opcua import NodeMap, OpcuaPointParser, OpcuaSource
from rca.core.models import TagBatch
from rca.core.settings import Settings
from rca.ingest.memory import InMemoryStore
from rca.workers import collector_opcua
from rca.workers.ingest_mqtt import IngestWorker

ROOT = Path(__file__).resolve().parents[2]
NODES = NodeMap.load(ROOT / "config" / "opcua-nodes.sim.yaml")
ENDPOINT = "opc.tcp://127.0.0.1:4840/freeopcua/server/"
SOURCE_TS = datetime(2026, 5, 1, 12, 0, 0, tzinfo=UTC)
SERVER_TS = datetime(2026, 5, 1, 12, 0, 1, tzinfo=UTC)


def make_settings(**overrides) -> Settings:
    values = {
        "RCA_DATABASE_URL": "postgresql+asyncpg://x",
        "RCA_SHARED_SECRET": "x" * 32,
        "OPCUA_ENABLED": True,
        "OPCUA_ENDPOINT": ENDPOINT,
        **overrides,
    }
    return Settings(_env_file=None, **values)


def notification(node_id, value, *, status=None, source_ts=SOURCE_TS, server_ts=SERVER_TS):
    status = ua.StatusCode(ua.StatusCodes.Good) if status is None else ua.StatusCode(status)
    data_value = ua.DataValue(
        ua.Variant(value), status, SourceTimestamp=source_ts, ServerTimestamp=server_ts
    )
    node = SimpleNamespace(nodeid=ua.NodeId.from_string(node_id))
    data = SimpleNamespace(monitored_item=SimpleNamespace(Value=data_value))
    return node, value, data


class FakeSubscription:
    def __init__(self, client):
        self.client = client

    async def subscribe_data_change(self, nodes):
        self.client.subscribed = [n.nodeid.to_string() for n in nodes]
        for args in self.client.script:
            self.client.handler.datachange_notification(*args)
        return [ua.StatusCode() for _ in nodes]


class FakeClient:
    def __init__(self, script=(), *, connect_error=None, check_error=None):
        self.script = list(script)
        self.connect_error = connect_error
        self.check_error = check_error
        self.calls: list[tuple] = []
        self.handler = None
        self.period = None
        self.subscribed: list[str] = []
        self.checks = 0

    async def __aenter__(self):
        if self.connect_error:
            raise self.connect_error
        self.calls.append(("connect",))
        return self

    async def __aexit__(self, *exc):
        self.calls.append(("disconnect",))

    async def set_security_string(self, string):
        self.calls.append(("security", string))

    def set_user(self, user):
        self.calls.append(("user", user))

    def set_password(self, password):
        self.calls.append(("password", password))

    def get_node(self, node_id):
        return SimpleNamespace(nodeid=ua.NodeId.from_string(node_id))

    async def create_subscription(self, period, handler):
        self.period, self.handler = period, handler
        return FakeSubscription(self)

    async def check_connection(self):
        self.checks += 1
        if self.check_error:
            raise self.check_error


def make_source(clients, settings=None, **kwargs):
    queue = list(clients)
    sleeps: list[float] = []

    async def sleep(seconds):
        sleeps.append(seconds)

    source = OpcuaSource(
        settings or make_settings(),
        NODES,
        client_factory=lambda: queue.pop(0),
        sleep=sleep,
        health_check_s=kwargs.pop("health_check_s", 0.01),
    )
    return source, sleeps


async def first_batches(source, count):
    batches = []
    async for batch in source.batches():
        batches.append(batch)
        if len(batches) == count:
            break
    return batches


async def test_notification_becomes_tag_point():
    client = FakeClient([notification("ns=2;i=3", 21.5)])
    source, _ = make_source([client])

    [batch] = await first_batches(source, 1)

    [point] = batch
    assert (point.asset_path, point.tag, point.unit) == ("sim/plant/1/M", "temperature", "degC")
    assert point.value == 21.5 and point.quality == "good" and point.source == "opcua"
    assert point.timestamp == SOURCE_TS and point.gateway_ts == SOURCE_TS
    assert point.raw_key == "ns=2;i=3" and point.clock_skew is False
    assert client.period == 500
    assert client.subscribed == NODES.node_ids


async def test_burst_is_grouped_and_values_keep_their_types():
    client = FakeClient(
        [
            notification("ns=2;i=3", 1.5),
            notification("ns=2;i=10", 1500),
            notification("ns=2;i=19", "AUTO"),
        ]
    )
    source, _ = make_source([client])

    [batch] = await first_batches(source, 1)

    assert [(p.tag, p.value) for p in batch] == [
        ("temperature", 1.5),
        ("motor_speed", 1500),
        ("system_mode", "AUTO"),
    ]


async def _take(stream, count):
    items = []
    async for item in stream:
        items.append(item)
        if len(items) == count:
            break
    return items


async def test_points_flattens_batches():
    source, _ = make_source(
        [FakeClient([notification("ns=2;i=3", 1.0), notification("ns=2;i=4", 2.0)])]
    )
    points = await _take(source.points(), 2)
    assert [p.tag for p in points] == ["temperature", "pressure"]


@pytest.mark.parametrize(
    ("status", "quality"),
    [
        (ua.StatusCodes.Good, "good"),
        (ua.StatusCodes.UncertainInitialValue, "uncertain"),
        (ua.StatusCodes.BadNoCommunication, "bad"),
    ],
)
async def test_quality_follows_status_code(status, quality):
    source, _ = make_source([FakeClient([notification("ns=2;i=3", 1.0, status=status)])])
    [[point]] = await first_batches(source, 1)
    assert point.quality == quality


@pytest.mark.parametrize(
    ("source_ts", "server_ts", "expected"),
    [
        (SOURCE_TS, SERVER_TS, SOURCE_TS),
        (None, SERVER_TS, SERVER_TS),
        (datetime(2026, 5, 1, 12, 0, 0), None, SOURCE_TS),
        (
            datetime(2026, 5, 1, 14, 0, 0, tzinfo=timezone(timedelta(hours=2))),
            None,
            SOURCE_TS,
        ),
    ],
)
async def test_timestamp_is_utc_source_then_server(source_ts, server_ts, expected):
    notif = notification("ns=2;i=3", 1.0, source_ts=source_ts, server_ts=server_ts)
    source, _ = make_source([FakeClient([notif])])
    [[point]] = await first_batches(source, 1)
    assert point.timestamp == expected
    assert point.timestamp.utcoffset() == timedelta(0)
    assert point.gateway_ts == point.timestamp


async def test_timestamp_falls_back_to_now():
    before = datetime.now(UTC)
    notif = notification("ns=2;i=3", 1.0, source_ts=None, server_ts=None)
    source, _ = make_source([FakeClient([notif])])
    [[point]] = await first_batches(source, 1)
    assert before <= point.timestamp <= datetime.now(UTC)


async def test_unsupported_values_are_skipped_and_counted():
    client = FakeClient(
        [
            notification("ns=2;i=3", [1, 2, 3]),
            notification("ns=2;i=4", float("nan")),
            notification("ns=2;i=5", None),
            notification("ns=2;i=10", 7),
        ]
    )
    source, _ = make_source([client])

    [batch] = await first_batches(source, 1)

    assert [p.tag for p in batch] == ["motor_speed"]
    assert source.stats == Counter(unsupported_type=2, non_finite_value=1)


async def test_unknown_node_is_counted_not_fatal():
    source, _ = make_source(
        [FakeClient([notification("ns=2;i=99", 1.0), notification("ns=2;i=3", 2.0)])]
    )
    [batch] = await first_batches(source, 1)
    assert [p.tag for p in batch] == ["temperature"]
    assert source.stats["unknown_node"] == 1


async def test_anonymous_unsecured_connection_sets_nothing():
    client = FakeClient([notification("ns=2;i=3", 1.0)])
    source, _ = make_source([client])
    await first_batches(source, 1)
    assert client.calls[0] == ("connect",)
    assert not [c for c in client.calls if c[0] in ("security", "user", "password")]


async def test_security_string_and_credentials():
    settings = make_settings(
        OPCUA_SECURITY_POLICY="Basic256Sha256",
        OPCUA_SECURITY_MODE="SignAndEncrypt",
        OPCUA_CLIENT_CERT="/certs/c.pem",
        OPCUA_CLIENT_KEY="/certs/c.key",
        OPCUA_SERVER_CERT="/certs/s.pem",
        OPCUA_USERNAME="reader",
        OPCUA_PASSWORD="secret",
    )
    client = FakeClient([notification("ns=2;i=3", 1.0)])
    source, _ = make_source([client], settings)
    await first_batches(source, 1)
    assert client.calls[:4] == [
        ("security", "Basic256Sha256,SignAndEncrypt,/certs/c.pem,/certs/c.key,/certs/s.pem"),
        ("user", "reader"),
        ("password", "secret"),
        ("connect",),
    ]


async def test_security_string_without_server_cert():
    settings = make_settings(
        OPCUA_SECURITY_POLICY="Basic256Sha256",
        OPCUA_SECURITY_MODE="Sign",
        OPCUA_CLIENT_CERT="c.pem",
        OPCUA_CLIENT_KEY="c.key",
    )
    client = FakeClient([notification("ns=2;i=3", 1.0)])
    source, _ = make_source([client], settings)
    await first_batches(source, 1)
    assert ("security", "Basic256Sha256,Sign,c.pem,c.key") in client.calls


def test_source_requires_endpoint_and_certs():
    with pytest.raises(ValueError, match="OPCUA_ENDPOINT"):
        OpcuaSource(make_settings(OPCUA_ENDPOINT=None), NODES)
    with pytest.raises(ValueError, match="OPCUA_CLIENT_CERT"):
        OpcuaSource(make_settings(OPCUA_SECURITY_POLICY="Basic256Sha256"), NODES)


async def test_reconnects_with_backoff_and_resets_after_success():
    clients = [
        FakeClient(connect_error=ConnectionRefusedError("down")),
        FakeClient(connect_error=OSError("still down")),
        FakeClient([notification("ns=2;i=3", 1.0)], check_error=ConnectionError("lost")),
        FakeClient(connect_error=OSError("down again")),
        FakeClient([notification("ns=2;i=4", 2.0)]),
    ]
    source, sleeps = make_source(clients)

    with capture_logs() as logs:
        batches = await first_batches(source, 2)

    assert [b[0].tag for b in batches] == ["temperature", "pressure"]
    # 1 -> 2 while the plant is down; reset to 1 after the successful third connect,
    # whose link then drops; the next attempt fails and doubles from there
    assert sleeps == [1, 2, 1, 2]
    reconnects = [e for e in logs if e["event"] == "opcua_reconnect"]
    assert len(reconnects) == 4
    assert "ConnectionRefusedError" in reconnects[0]["error"]
    assert clients[2].calls[-1] == ("disconnect",)


async def test_backoff_is_capped_at_30_seconds():
    clients = [FakeClient(connect_error=OSError("down")) for _ in range(8)]
    clients.append(FakeClient([notification("ns=2;i=3", 1.0)]))
    source, sleeps = make_source(clients)
    await first_batches(source, 1)
    assert sleeps == [1, 2, 4, 8, 16, 30, 30, 30]


async def test_ua_errors_trigger_reconnect():
    clients = [
        FakeClient(connect_error=ua.UaStatusCodeError(ua.StatusCodes.BadSessionClosed)),
        FakeClient([notification("ns=2;i=3", 1.0)]),
    ]
    source, sleeps = make_source(clients)
    await first_batches(source, 1)
    assert sleeps == [1]


async def test_idle_connection_is_health_checked():
    client = FakeClient([])
    source, _ = make_source([client], health_check_s=0.01)

    async def consume():
        async for _ in source.batches():
            pass

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert client.checks >= 2
    assert client.calls[-1] == ("disconnect",)


def test_point_parser_wraps_a_burst_in_one_tag_batch():
    parser = OpcuaPointParser()
    source, _ = make_source([])
    notif = notification("ns=2;i=3", 1.0)
    point = source.to_point(notif[0].nodeid.to_string(), notif[1], notif[2])
    assert parser.parse([]).events == []
    [event] = parser.parse([point, point]).events
    assert isinstance(event, TagBatch) and event.items == [point, point]
    assert parser.stats == Counter()


async def test_worker_ingests_opcua_points_through_the_shared_pipeline():
    client = FakeClient(
        [
            notification("ns=2;i=3", 21.5),
            notification("ns=2;i=19", "AUTO"),
            notification("ns=2;i=3", [1]),
        ]
    )
    source, _ = make_source([client])
    store = InMemoryStore()
    published = []

    class Bus:
        async def publish(self, events):
            published.extend(events)

    class Opened:
        async def __aenter__(self):
            return Bus()

        async def __aexit__(self, *exc):
            return None

    async def stream():
        async for batch in source.batches():
            yield batch
            return

    worker = IngestWorker(
        stream(), OpcuaPointParser(source.stats), store, lambda: Opened(), flush_s=0.01
    )
    await worker.run()

    tags = {t.tag: t.last_value for t in await store.list_tags("sim/plant/1/M")}
    assert tags == {"temperature": 21.5, "system_mode": "AUTO"}
    assert worker.stats["received"] == 1
    assert worker.stats["written"] == 1
    assert worker.stats["skipped"]["unsupported_type"] == 1
    assert [type(e) for e in published] == [TagBatch]


async def test_collector_exits_cleanly_when_disabled():
    settings = make_settings(OPCUA_ENABLED=False, OPCUA_ENDPOINT=None)
    with capture_logs() as logs:
        assert await collector_opcua.run(settings) == 0
    assert [e["event"] for e in logs] == ["opcua_disabled"]

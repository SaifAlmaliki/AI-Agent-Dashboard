import pyarrow.parquet as pq
import pytest
from tests.fixtures.mini_bronze import KEPT_ROWS, write_mini_bronze

from rca.connectors import replay
from rca.connectors.replay import RawPublisher, ReplayTargetError, play, prepare
from rca.core.settings import Settings


def settings(**kw) -> Settings:
    kw.setdefault("TWIN_SOURCE_MODE", "replay")
    return Settings(
        _env_file=None,
        RCA_DATABASE_URL="postgresql+asyncpg://u:p@localhost/twin",
        RCA_SHARED_SECRET="x" * 32,
        **kw,
    )


class FakePublisher:
    def __init__(self) -> None:
        self.sent: list[tuple[str, bytes]] = []

    async def publish(self, topic: str, payload: bytes) -> None:
        self.sent.append((topic, payload))


@pytest.fixture
def parquet(tmp_path):
    csv_path = tmp_path / "bronze.csv"
    write_mini_bronze(csv_path)
    out = tmp_path / "out" / "stacking.parquet"
    assert prepare(csv_path, out) == KEPT_ROWS
    return out


def write_parquet(path, rows: list[tuple[int, str, str]]) -> None:
    import pyarrow as pa

    table = pa.table(
        {
            "gateway_ts": pa.array([r[0] for r in rows], pa.int64()),
            "msg_source": [r[1] for r in rows],
            "value": [r[2] for r in rows],
        }
    )
    pq.write_table(table, path)


def test_prepare_sorts_and_filters(tmp_path):
    csv_path = tmp_path / "bronze.csv"
    write_mini_bronze(csv_path)
    out = tmp_path / "nested" / "stacking.parquet"

    n = prepare(csv_path, out)

    table = pq.read_table(out)
    times = table.column("gateway_ts").to_pylist()
    sources = set(table.column("msg_source").to_pylist())
    assert n == 18 and table.num_rows == 18
    assert times == sorted(times)
    assert str(table.schema.field("gateway_ts").type) == "int64"
    assert "de.sz.fa:1.final-seal:1.machine" not in sources
    assert sources == {
        "de.sz.cp:1.stacking:7.machine",
        "de.sz.cp:1.stacking:8.machine",
        "mes",
    }
    assert table.column("value")[0].as_py().startswith('{"meta"')


async def test_play_publishes_in_order_to_maa_topics(parquet):
    pub = FakePublisher()

    async def no_sleep(_: float) -> None:
        pass

    sent = await play(parquet, pub, sleep=no_sleep)

    assert sent == 18 == len(pub.sent)
    assert {t for t, _ in pub.sent} == {
        "maa/de.sz.cp:1.stacking:7.machine",
        "maa/de.sz.cp:1.stacking:8.machine",
        "maa/mes",
    }
    assert all(isinstance(p, bytes) and p.startswith(b'{"meta"') for _, p in pub.sent)


async def test_play_respects_speed(tmp_path):
    path = tmp_path / "gaps.parquet"
    write_parquet(
        path,
        [(0, "a", "{}"), (10_000, "a", "{}"), (10_000, "a", "{}"), (610_000, "a", "{}")],
    )
    slept: list[float] = []

    async def fake_sleep(s: float) -> None:
        slept.append(s)

    sent = await play(path, FakePublisher(), speed=10, sleep=fake_sleep)

    # 10 s at 10x = 1.0; equal timestamps do not sleep; 600 s at 10x = 60 s, capped at 5 s
    assert sent == 4 and slept == [1.0, 5.0]


async def test_play_start_ms_skips_earlier_rows(tmp_path):
    path = tmp_path / "rows.parquet"
    write_parquet(path, [(1, "a", "x"), (2, "b", "y"), (3, "c", "z")])
    pub = FakePublisher()

    async def no_sleep(_: float) -> None:
        pass

    sent = await play(path, pub, start_ms=2, sleep=no_sleep)

    assert sent == 2 and pub.sent == [("maa/b", b"y"), ("maa/c", b"z")]


async def test_play_streams_in_batches(tmp_path, monkeypatch):
    path = tmp_path / "rows.parquet"
    write_parquet(path, [(i, "a", "{}") for i in range(25)])
    monkeypatch.setattr(replay, "BATCH_SIZE", 10)
    pub = FakePublisher()

    async def no_sleep(_: float) -> None:
        pass

    assert await play(path, pub, sleep=no_sleep) == 25


@pytest.mark.parametrize("speed", [0, -1.0])
async def test_play_rejects_non_positive_speed(tmp_path, speed):
    path = tmp_path / "rows.parquet"
    write_parquet(path, [(1, "a", "x")])
    with pytest.raises(ValueError):
        await play(path, FakePublisher(), speed=speed)


def test_replay_refuses_live_broker():
    with pytest.raises(ReplayTargetError):
        RawPublisher(
            settings(
                REPLAY_BROKER_HOST="Broker.Plant.Example", MQTT_LIVE_HOST="broker.plant.example"
            )
        )


def test_replay_refuses_non_replay_mode():
    with pytest.raises(ReplayTargetError):
        RawPublisher(settings(TWIN_SOURCE_MODE="live"))


def test_replay_accepts_local_broker():
    RawPublisher(settings(REPLAY_BROKER_HOST="localhost", MQTT_LIVE_HOST="broker.plant.example"))
    RawPublisher(settings())
    for host in ("mosquitto", "LOCALHOST", "127.0.0.1", "::1"):
        RawPublisher(settings(REPLAY_BROKER_HOST=host))


@pytest.mark.parametrize("host", ["broker.plant.example", "10.20.30.40", "mosquitto.example"])
def test_replay_refuses_a_non_local_broker_even_without_a_live_host(host):
    with pytest.raises(ReplayTargetError, match="not a local broker"):
        RawPublisher(settings(REPLAY_BROKER_HOST=host))


def test_replay_allows_a_non_local_broker_only_with_the_process_override(monkeypatch):
    monkeypatch.setenv("TWIN_ALLOW_NONLOCAL_BUS", "1")
    RawPublisher(settings(REPLAY_BROKER_HOST="broker.lab.example"))
    with pytest.raises(ReplayTargetError, match="live broker"):
        RawPublisher(
            settings(REPLAY_BROKER_HOST="broker.lab.example", MQTT_LIVE_HOST="broker.lab.example")
        )

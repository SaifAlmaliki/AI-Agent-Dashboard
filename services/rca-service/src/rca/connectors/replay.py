"""Replay the bronze CSV export into the local dev broker.

``prepare`` filters and time-sorts the export once into Parquet; ``play`` publishes the MAA JSON
at N× speed. The target is always the local dev broker, never the plant.
"""

import argparse
import asyncio
import sys
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol, Self

import aiomqtt
import duckdb
import pyarrow.parquet as pq
import structlog

from rca.core.local_only import require_local_broker
from rca.core.settings import Settings, get_settings

DEFAULT_SOURCE_LIKE = "de.sz.cp:1.stacking:%"
BATCH_SIZE = 10_000
MAX_GAP_S = 5.0
PROGRESS_EVERY = 50_000
YIELD_EVERY = 1_000
TOPIC_PREFIX = "maa"

log = structlog.get_logger()


class ReplayTargetError(RuntimeError):
    pass


class Publisher(Protocol):
    async def publish(self, topic: str, payload: bytes) -> None: ...


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def prepare(csv_path: Path, out_path: Path, source_like: str = DEFAULT_SOURCE_LIKE) -> int:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    temp_dir = out_path.parent / "duckdb_tmp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    try:
        con.execute("SET memory_limit='4GB'")
        con.execute(f"SET temp_directory={_sql_literal(temp_dir.resolve().as_posix())}")
        # COPY ... TO does not take a bound parameter for the file name
        target = _sql_literal(out_path.resolve().as_posix())
        row = con.execute(
            "COPY (SELECT CAST(gateway_ts AS BIGINT) AS gateway_ts, msg_source, value "
            "FROM read_csv(?, header=true, all_varchar=true, max_line_size=20000000) "
            "WHERE msg_source LIKE ? OR msg_destination LIKE ? ORDER BY gateway_ts) "
            f"TO {target} (FORMAT parquet)",
            [Path(csv_path).resolve().as_posix(), source_like, source_like],
        ).fetchone()
    finally:
        con.close()
    return int(row[0]) if row else 0


class RawPublisher:
    """Publishes raw MAA payloads to the replay broker. Only local brokers are accepted
    (core/local_only.py); MQTT_LIVE_HOST is a second check on top of that."""

    def __init__(self, settings: Settings) -> None:
        if settings.TWIN_SOURCE_MODE != "replay":
            raise ReplayTargetError("replay needs TWIN_SOURCE_MODE=replay")
        host = settings.REPLAY_BROKER_HOST.strip().lower()
        live = (settings.MQTT_LIVE_HOST or "").strip().lower()
        if live and host == live:
            raise ReplayTargetError(
                "REPLAY_BROKER_HOST must not be the live broker (MQTT_LIVE_HOST)"
            )
        try:
            require_local_broker(settings.REPLAY_BROKER_HOST, "REPLAY_BROKER_HOST")
        except ValueError as exc:
            raise ReplayTargetError(str(exc)) from exc
        self._settings = settings
        self._client: aiomqtt.Client | None = None

    async def __aenter__(self) -> Self:
        s = self._settings
        password = s.REPLAY_BROKER_PASSWORD.get_secret_value() if s.REPLAY_BROKER_PASSWORD else None
        self._client = aiomqtt.Client(
            hostname=s.REPLAY_BROKER_HOST,
            port=s.REPLAY_BROKER_PORT,
            username=s.REPLAY_BROKER_USERNAME,
            password=password,
            identifier=f"twin-replay-{uuid.uuid4().hex[:8]}",
        )
        await self._client.__aenter__()
        return self

    async def __aexit__(self, *exc_info) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.__aexit__(*exc_info)

    async def publish(self, topic: str, payload: bytes) -> None:
        if self._client is None:
            raise RuntimeError("RawPublisher must be used as an async context manager")
        await self._client.publish(topic, payload, qos=0)


def _iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).isoformat(timespec="milliseconds")


async def play(
    parquet: Path,
    publisher: Publisher,
    speed: float = 1.0,
    start_ms: int | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> int:
    if speed <= 0:
        raise ValueError("speed must be > 0")
    sent = 0
    previous: int | None = None
    pf = pq.ParquetFile(parquet)
    for batch in pf.iter_batches(
        batch_size=BATCH_SIZE, columns=["gateway_ts", "msg_source", "value"]
    ):
        times = batch.column("gateway_ts").to_pylist()
        sources = batch.column("msg_source").to_pylist()
        values = batch.column("value").to_pylist()
        for ts, source, value in zip(times, sources, values, strict=True):
            if start_ms is not None and ts < start_ms:
                continue
            if previous is not None:
                delay = min(((ts - previous) / 1000) / speed, MAX_GAP_S)
                if delay > 0:
                    await sleep(delay)
            previous = ts
            await publisher.publish(f"{TOPIC_PREFIX}/{source}", value.encode())
            sent += 1
            if sent % YIELD_EVERY == 0:
                await asyncio.sleep(0)  # QoS 0 publishes do not yield on their own
            if sent % PROGRESS_EVERY == 0:
                log.info("replay_progress", sent=sent, gateway_time=_iso(ts))
    log.info("replay_done", sent=sent)
    return sent


async def _play_cli(args: argparse.Namespace) -> int:
    settings = get_settings()
    async with RawPublisher(settings) as publisher:
        return await play(Path(args.file), publisher, args.speed, args.start_ms)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m rca.connectors.replay")
    sub = parser.add_subparsers(dest="command", required=True)
    p_prepare = sub.add_parser("prepare", help="filter and time-sort the bronze CSV into Parquet")
    p_prepare.add_argument("--csv", required=True)
    p_prepare.add_argument("--out", required=True)
    p_prepare.add_argument("--source-like", default=DEFAULT_SOURCE_LIKE)
    p_play = sub.add_parser("play", help="publish a prepared Parquet file to the replay broker")
    p_play.add_argument("--file", required=True)
    p_play.add_argument("--speed", type=float, default=1.0)
    p_play.add_argument("--start-ms", type=int, default=None)
    args = parser.parse_args(argv)

    if args.command == "prepare":
        rows = prepare(Path(args.csv), Path(args.out), args.source_like)
        print(f"{rows} rows written to {args.out}")
        return 0

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    try:
        sent = asyncio.run(_play_cli(args))
    except KeyboardInterrupt:
        print("replay interrupted", file=sys.stderr)
        return 130
    except ReplayTargetError as exc:
        print(f"refusing to replay: {exc}", file=sys.stderr)
        return 2
    print(f"{sent} messages sent")
    return 0


if __name__ == "__main__":
    sys.exit(main())


__all__ = ["RawPublisher", "ReplayTargetError", "play", "prepare"]

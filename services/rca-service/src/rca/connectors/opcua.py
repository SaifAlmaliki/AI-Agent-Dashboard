import asyncio
import math
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog
import yaml
from asyncua import Client, ua

from rca.connectors.maa import ParseResult
from rca.core.models import TagBatch, TagPoint
from rca.core.settings import Settings

BACKOFF_START_S = 1
BACKOFF_MAX_S = 30
PUBLISHING_INTERVAL_MS = 500
HEALTH_CHECK_S = 10.0
MAX_QUEUED_POINTS = 50_000

log = structlog.get_logger()

_RECONNECT_ERRORS = (OSError, EOFError, TimeoutError, ua.UaError)


@dataclass(frozen=True)
class NodeSpec:
    node_id: str
    asset_path: str
    tag: str
    unit: str | None


def _normalise_node_id(raw: Any) -> str:
    try:
        return ua.NodeId.from_string(str(raw)).to_string()
    except (ua.UaError, ValueError, TypeError) as exc:
        raise ValueError(f"invalid OPC UA node id {raw!r}") from exc


class NodeMap:
    def __init__(self, specs: Sequence[NodeSpec]) -> None:
        if not specs:
            raise ValueError("the OPC UA node map is empty")
        self._by_id: dict[str, NodeSpec] = {}
        seen_tags: set[tuple[str, str]] = set()
        for spec in specs:
            if spec.node_id in self._by_id:
                raise ValueError(f"duplicate node id {spec.node_id}")
            if (spec.asset_path, spec.tag) in seen_tags:
                raise ValueError(f"duplicate tag {spec.asset_path}/{spec.tag}")
            self._by_id[spec.node_id] = spec
            seen_tags.add((spec.asset_path, spec.tag))

    @classmethod
    def load(cls, path: str | Path) -> "NodeMap":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        entries = data.get("nodes") if isinstance(data, dict) else None
        if not isinstance(entries, list):
            raise ValueError(f"{path}: expected a top-level 'nodes' list")
        specs = []
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                raise ValueError(f"{path}: nodes[{index}] is not a mapping")
            missing = [k for k in ("node_id", "asset_path", "tag") if not entry.get(k)]
            if missing:
                raise ValueError(f"{path}: nodes[{index}] is missing {', '.join(missing)}")
            unit = entry.get("unit")
            specs.append(
                NodeSpec(
                    node_id=_normalise_node_id(entry["node_id"]),
                    asset_path=str(entry["asset_path"]),
                    tag=str(entry["tag"]),
                    unit=None if unit is None else str(unit),
                )
            )
        return cls(specs)

    @property
    def node_ids(self) -> list[str]:
        return list(self._by_id)

    def by_id(self, node_id: str) -> NodeSpec:
        try:
            return self._by_id[_normalise_node_id(node_id)]
        except KeyError:
            raise ValueError(f"unknown node id {node_id}") from None


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _quality(status: ua.StatusCode | None) -> str:
    if status is None or status.is_good():
        return "good"
    if status.is_uncertain():
        return "uncertain"
    return "bad"


class _Handler:
    def __init__(self, source: "OpcuaSource") -> None:
        self._source = source

    def datachange_notification(self, node: Any, val: Any, data: Any) -> None:
        self._source._on_datachange(node, val, data)


class OpcuaSource:
    """Read-only OPC UA view of the plant: it subscribes to data changes and nothing else."""

    def __init__(
        self,
        settings: Settings,
        node_map: NodeMap,
        *,
        client_factory: Callable[[], Any] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        health_check_s: float = HEALTH_CHECK_S,
    ) -> None:
        if not settings.OPCUA_ENDPOINT:
            raise ValueError("OPCUA_ENDPOINT is required for the OPC UA source")
        if settings.OPCUA_SECURITY_POLICY != "None" and not (
            settings.OPCUA_CLIENT_CERT and settings.OPCUA_CLIENT_KEY
        ):
            raise ValueError(
                "OPCUA_CLIENT_CERT and OPCUA_CLIENT_KEY are required when "
                "OPCUA_SECURITY_POLICY is not None"
            )
        self._settings = settings
        self._node_map = node_map
        self._client_factory = client_factory or self._build_client
        self._sleep = sleep
        self._health_check_s = health_check_s
        self._queue: asyncio.Queue[TagPoint] = asyncio.Queue(maxsize=MAX_QUEUED_POINTS)
        self.stats: Counter[str] = Counter()

    def _build_client(self) -> Client:
        return Client(url=self._settings.OPCUA_ENDPOINT)

    @property
    def security_string(self) -> str | None:
        s = self._settings
        if s.OPCUA_SECURITY_POLICY == "None":
            return None
        parts = [s.OPCUA_SECURITY_POLICY, s.OPCUA_SECURITY_MODE, s.OPCUA_CLIENT_CERT]
        parts.append(s.OPCUA_CLIENT_KEY)
        if s.OPCUA_SERVER_CERT:
            parts.append(s.OPCUA_SERVER_CERT)
        return ",".join(parts)

    async def _configure(self, client: Any) -> None:
        security = self.security_string
        if security is not None:
            await client.set_security_string(security)
        if self._settings.OPCUA_USERNAME:
            client.set_user(self._settings.OPCUA_USERNAME)
        if self._settings.OPCUA_PASSWORD:
            client.set_password(self._settings.OPCUA_PASSWORD.get_secret_value())

    def _on_datachange(self, node: Any, val: Any, data: Any) -> None:
        point = self.to_point(node.nodeid.to_string(), val, data)
        if point is None:
            return
        try:
            self._queue.put_nowait(point)
        except asyncio.QueueFull:
            self.stats["queue_full"] += 1

    def to_point(self, node_id: str, val: Any, data: Any) -> TagPoint | None:
        try:
            spec = self._node_map.by_id(node_id)
        except ValueError:
            self.stats["unknown_node"] += 1
            return None
        if not isinstance(val, bool | int | float | str):
            self.stats["unsupported_type"] += 1
            return None
        if isinstance(val, float) and not math.isfinite(val):
            self.stats["non_finite_value"] += 1
            return None
        data_value = data.monitored_item.Value
        when = data_value.SourceTimestamp or data_value.ServerTimestamp
        when = _to_utc(when) if when else datetime.now(UTC)
        return TagPoint(
            asset_path=spec.asset_path,
            tag=spec.tag,
            value=val,
            unit=spec.unit,
            quality=_quality(data_value.StatusCode),
            timestamp=when,
            gateway_ts=when,
            source="opcua",
            raw_key=spec.node_id,
        )

    async def _subscribe(self, client: Any) -> None:
        subscription = await client.create_subscription(PUBLISHING_INTERVAL_MS, _Handler(self))
        nodes = [client.get_node(node_id) for node_id in self._node_map.node_ids]
        results = await subscription.subscribe_data_change(nodes)
        for node_id, result in zip(self._node_map.node_ids, results, strict=True):
            if isinstance(result, ua.StatusCode):
                log.warning("opcua_node_not_monitored", node_id=node_id, status=str(result))

    async def batches(self) -> AsyncIterator[list[TagPoint]]:
        """Points grouped by data-change burst, reconnecting with backoff when the link drops."""
        delay = BACKOFF_START_S
        while True:
            try:
                client = self._client_factory()
                await self._configure(client)
                async with client:
                    await self._subscribe(client)
                    delay = BACKOFF_START_S
                    log.info(
                        "opcua_subscribed",
                        endpoint=self._settings.OPCUA_ENDPOINT,
                        nodes=len(self._node_map.node_ids),
                    )
                    while True:
                        try:
                            first = await asyncio.wait_for(self._queue.get(), self._health_check_s)
                        except TimeoutError:
                            await client.check_connection()
                            continue
                        batch = [first]
                        while not self._queue.empty():
                            batch.append(self._queue.get_nowait())
                        yield batch
            except _RECONNECT_ERRORS as exc:
                reason = repr(exc)
            log.warning("opcua_reconnect", error=reason, retry_in_s=delay)
            await self._sleep(delay)
            delay = min(delay * 2, BACKOFF_MAX_S)

    async def points(self) -> AsyncIterator[TagPoint]:
        async for batch in self.batches():
            for point in batch:
                yield point


class OpcuaPointParser:
    """Wraps a burst of points as one TagBatch so IngestWorker can take it unchanged."""

    def __init__(self, stats: Counter[str] | None = None) -> None:
        self.stats: Counter[str] = stats if stats is not None else Counter()

    def parse(self, points: Sequence[TagPoint]) -> ParseResult:
        if not points:
            return ParseResult(events=[])
        return ParseResult(events=[TagBatch(items=list(points))])


__all__ = ["NodeMap", "NodeSpec", "OpcuaPointParser", "OpcuaSource"]

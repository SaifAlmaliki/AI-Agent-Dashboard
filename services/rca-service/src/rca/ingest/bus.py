import asyncio
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from typing import Self

import aiomqtt
import structlog
from pydantic import TypeAdapter, ValidationError

from rca.core.local_only import require_local_broker
from rca.core.models import AnomalyEvent, BusMessage, HeartbeatEvent, TagBatch
from rca.core.settings import Settings

TOPIC_ROOT = "twin/v1"
SUBSCRIPTION = f"{TOPIC_ROOT}/#"
HEARTBEAT_TOPIC = f"{TOPIC_ROOT}/detect/heartbeat"
BACKOFF_START_S = 1
BACKOFF_MAX_S = 30

log = structlog.get_logger()
_event_adapter: TypeAdapter[BusMessage] = TypeAdapter(BusMessage)


def bus_topic(event: BusMessage) -> str:
    if isinstance(event, TagBatch):
        if not event.items:
            raise ValueError("an empty TagBatch has no topic")
        stacker_path = "/".join(event.items[0].asset_path.split("/")[:4])
        return f"{TOPIC_ROOT}/{stacker_path}/tags"
    if isinstance(event, HeartbeatEvent):
        return HEARTBEAT_TOPIC
    if isinstance(event, AnomalyEvent):
        return f"{TOPIC_ROOT}/{event.item.asset_path}/{event.kind}"
    return f"{TOPIC_ROOT}/{event.asset_path}/{event.kind}"


def _client(settings: Settings, role: str) -> aiomqtt.Client:
    password = settings.BUS_PASSWORD.get_secret_value() if settings.BUS_PASSWORD else None
    return aiomqtt.Client(
        hostname=settings.BUS_HOST,
        port=settings.BUS_PORT,
        username=settings.BUS_USERNAME,
        password=password,
        identifier=f"twin-bus-{role}-{uuid.uuid4().hex[:8]}",
    )


class BusPublisher:
    def __init__(self, settings: Settings) -> None:
        mqtt_host = (settings.MQTT_HOST or "").strip().lower()
        bus_host = settings.BUS_HOST.strip().lower()
        if settings.TWIN_SOURCE_MODE == "live" and mqtt_host and mqtt_host == bus_host:
            raise ValueError("BUS_HOST must not be the plant source broker (MQTT_HOST)")
        require_local_broker(settings.BUS_HOST, "BUS_HOST")
        self._settings = settings
        self._client: aiomqtt.Client | None = None

    async def __aenter__(self) -> Self:
        self._client = _client(self._settings, "pub")
        await self._client.__aenter__()
        return self

    async def __aexit__(self, *exc_info) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.__aexit__(*exc_info)

    async def send(self, events: Sequence[BusMessage]) -> None:
        if self._client is None:
            raise RuntimeError("BusPublisher must be used as an async context manager")
        for event in events:
            if isinstance(event, TagBatch) and not event.items:
                continue
            await self._client.publish(bus_topic(event), event.model_dump_json(), qos=0)


async def bus_subscribe(
    settings: Settings,
    *,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    on_status: Callable[[bool], None] | None = None,
) -> AsyncIterator[BusMessage]:
    """Yield bus messages forever; `on_status(True/False)` reports subscribed / not connected."""

    def report(connected: bool) -> None:
        if on_status is not None:
            on_status(connected)

    delay = BACKOFF_START_S
    while True:
        try:
            async with _client(settings, "sub") as client:
                await client.subscribe(SUBSCRIPTION)
                delay = BACKOFF_START_S
                report(True)
                async for message in client.messages:
                    try:
                        event = _event_adapter.validate_json(message.payload)
                    except ValidationError as exc:
                        log.warning("bus_invalid_payload", topic=str(message.topic), error=str(exc))
                        continue
                    yield event
        except aiomqtt.MqttError as exc:
            report(False)
            log.warning("bus_reconnect", error=str(exc), retry_in_s=delay)
            await sleep(delay)
            delay = min(delay * 2, BACKOFF_MAX_S)
        finally:
            report(False)


__all__ = ["BusPublisher", "bus_subscribe", "bus_topic"]

import asyncio
import ssl
from collections.abc import AsyncIterator, Awaitable, Callable

import aiomqtt
import structlog
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties

from rca.core.settings import Settings

BACKOFF_START_S = 1
BACKOFF_MAX_S = 30
SESSION_EXPIRY_S = 3600
SUBSCRIBE_QOS = 1

log = structlog.get_logger()


def build_tls_context(ca: str | None, cert: str | None, key: str | None) -> ssl.SSLContext | None:
    if bool(cert) != bool(key):
        raise ValueError("MQTT_TLS_CERT and MQTT_TLS_KEY must be set together")
    if not ca and not cert:
        return None
    context = ssl.create_default_context(cafile=ca or None)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    if cert and key:
        context.load_cert_chain(certfile=cert, keyfile=key)
    return context


def _payload_bytes(payload: object) -> bytes:
    if isinstance(payload, bytes | bytearray):
        return bytes(payload)
    if isinstance(payload, str):
        return payload.encode()
    return b""


class MqttSource:
    """Subscribe-only view of the plant broker. It never publishes."""

    def __init__(
        self,
        settings: Settings,
        *,
        client_factory: Callable[[], aiomqtt.Client] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if not settings.MQTT_HOST:
            raise ValueError("MQTT_HOST is required for the MQTT source")
        self._settings = settings
        self._topics = settings.mqtt_topics
        self._tls = build_tls_context(
            settings.MQTT_TLS_CA, settings.MQTT_TLS_CERT, settings.MQTT_TLS_KEY
        )
        self._client_factory = client_factory or self._build_client
        self._sleep = sleep

    def _build_client(self) -> aiomqtt.Client:
        settings = self._settings
        properties = Properties(PacketTypes.CONNECT)
        properties.SessionExpiryInterval = SESSION_EXPIRY_S
        return aiomqtt.Client(
            hostname=settings.MQTT_HOST,
            port=settings.MQTT_PORT,
            identifier=settings.MQTT_CLIENT_ID,
            username=settings.MQTT_USERNAME,
            password=settings.MQTT_PASSWORD.get_secret_value() if settings.MQTT_PASSWORD else None,
            tls_context=self._tls,
            # clean_start and session expiry exist only in MQTT v5; aiomqtt takes the
            # session expiry as a CONNECT property rather than a keyword argument
            protocol=aiomqtt.ProtocolVersion.V5,
            clean_start=False,
            properties=properties,
        )

    async def messages(self) -> AsyncIterator[bytes]:
        delay = BACKOFF_START_S
        while True:
            try:
                async with self._client_factory() as client:
                    for topic in self._topics:
                        await client.subscribe(topic, qos=SUBSCRIBE_QOS)
                    delay = BACKOFF_START_S
                    log.info("mqtt_subscribed", topics=self._topics)
                    async for message in client.messages:
                        yield _payload_bytes(message.payload)
                reason = "message stream ended"
            except (aiomqtt.MqttError, OSError) as exc:
                reason = str(exc)
            log.warning("mqtt_reconnect", error=reason, retry_in_s=delay)
            await self._sleep(delay)
            delay = min(delay * 2, BACKOFF_MAX_S)


__all__ = ["MqttSource", "build_tls_context"]

import ssl
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import aiomqtt
import certifi
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from rca.connectors.mqtt import MqttSource, build_tls_context
from rca.core.settings import Settings


def _write_cert_pair(directory, name: str) -> tuple[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    cert_path = directory / f"{name}.crt"
    key_path = directory / f"{name}.key"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return str(cert_path), str(key_path)


def test_tls_none_is_plain():
    assert build_tls_context(None, None, None) is None


def test_tls_ca_only_verifies_server():
    ctx = build_tls_context(certifi.where(), None, None)
    assert ctx is not None
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True
    assert ctx.minimum_version >= ssl.TLSVersion.TLSv1_2


def test_tls_cert_and_key_is_mutual(tmp_path):
    cert, key = _write_cert_pair(tmp_path, "client")
    ctx = build_tls_context(certifi.where(), cert, key)
    assert ctx is not None
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True
    assert ctx.minimum_version >= ssl.TLSVersion.TLSv1_2
    without_ca = build_tls_context(None, cert, key)
    assert without_ca is not None
    assert without_ca.verify_mode == ssl.CERT_REQUIRED


def test_tls_cert_without_key_or_key_without_cert_is_rejected(tmp_path):
    cert, key = _write_cert_pair(tmp_path, "client")
    with pytest.raises(ValueError):
        build_tls_context(None, cert, None)
    with pytest.raises(ValueError):
        build_tls_context(certifi.where(), None, key)


def test_mqtt_source_has_no_publish():
    assert not hasattr(MqttSource, "publish")
    assert not hasattr(MqttSource, "publish_async")


def _settings(**overrides) -> Settings:
    values = {
        "_env_file": None,
        "RCA_DATABASE_URL": "postgresql+asyncpg://u:p@localhost/twin",
        "RCA_SHARED_SECRET": "x" * 32,
        "MQTT_HOST": "plant.example",
        "MQTT_TOPICS": "maa/#, other/+",
    }
    values.update(overrides)
    return Settings(**values)


class FakeClient:
    """Stands in for aiomqtt.Client; `plan` is an exception for connect or (payloads, ending)."""

    instances: list["FakeClient"] = []

    def __init__(self, plan):
        self.plan = plan
        self.subscribed: list[tuple[str, int]] = []
        FakeClient.instances.append(self)

    async def __aenter__(self):
        if isinstance(self.plan, Exception):
            raise self.plan
        return self

    async def __aexit__(self, *exc_info):
        return None

    async def subscribe(self, topic, qos=0):
        self.subscribed.append((topic, qos))

    @property
    def messages(self):
        return self._messages()

    async def _messages(self):
        payloads, ending = self.plan
        for payload in payloads:
            yield SimpleNamespace(topic="maa/x", payload=payload)
        if ending is not None:
            raise ending


async def _collect(source: MqttSource, count: int) -> list[bytes]:
    got: list[bytes] = []
    async for payload in source.messages():
        got.append(payload)
        if len(got) == count:
            break
    return got


@pytest.fixture(autouse=True)
def _reset_instances():
    FakeClient.instances = []


def _source(plans, sleeps, **settings):
    queue = list(plans)

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)

    return MqttSource(
        _settings(**settings),
        client_factory=lambda: FakeClient(queue.pop(0)),
        sleep=sleep,
    )


async def test_source_subscribes_qos1_to_every_topic_and_yields_bytes():
    sleeps: list[float] = []
    source = _source([([b"a", "b", b"c"], None)], sleeps)
    assert await _collect(source, 3) == [b"a", b"b", b"c"]
    assert FakeClient.instances[0].subscribed == [("maa/#", 1), ("other/+", 1)]
    assert sleeps == []


async def test_source_reconnects_with_backoff_and_resets_after_success():
    sleeps: list[float] = []
    lost = aiomqtt.MqttError("connection lost")
    plans = [
        aiomqtt.MqttError("refused"),
        aiomqtt.MqttError("refused"),
        aiomqtt.MqttError("refused"),
        ([b"a", b"b"], lost),
        ([b"c"], None),
    ]
    source = _source(plans, sleeps)
    assert await _collect(source, 3) == [b"a", b"b", b"c"]
    assert sleeps == [1, 2, 4, 1]


async def test_source_backoff_is_capped_at_30_seconds():
    sleeps: list[float] = []
    plans = [aiomqtt.MqttError("down")] * 7 + [([b"x"], None)]
    source = _source(plans, sleeps)
    assert await _collect(source, 1) == [b"x"]
    assert sleeps == [1, 2, 4, 8, 16, 30, 30]


async def test_source_treats_os_errors_as_connection_loss():
    sleeps: list[float] = []
    source = _source([ConnectionResetError("reset"), ([b"x"], None)], sleeps)
    assert await _collect(source, 1) == [b"x"]
    assert sleeps == [1]


async def test_source_requires_a_host():
    with pytest.raises(ValueError):
        MqttSource(_settings(MQTT_HOST=None))


async def test_default_client_uses_a_persistent_mqtt5_session():
    source = MqttSource(_settings(MQTT_PASSWORD="secret", MQTT_USERNAME="u"))
    client = source._build_client()
    assert client.identifier == "blyzk-twin-ingest"
    assert client._clean_start is False
    assert client._properties.SessionExpiryInterval == 3600
    assert client._client._protocol == aiomqtt.ProtocolVersion.V5.value

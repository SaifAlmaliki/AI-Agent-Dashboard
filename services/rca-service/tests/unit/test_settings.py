import pytest
from pydantic import ValidationError

from rca.core.settings import Settings, get_settings


def test_settings_reads_env(monkeypatch):
    monkeypatch.setenv("RCA_DATABASE_URL", "postgresql+asyncpg://u:p@h/twin")
    monkeypatch.setenv("RCA_SHARED_SECRET", "x" * 32)
    s = Settings(_env_file=None)
    assert s.TWIN_RCA_SCOPE == "stacking:7" and s.RETENTION_DAYS == 30 and s.OPCUA_ENABLED is False


def test_settings_rejects_short_secret(monkeypatch):
    monkeypatch.setenv("RCA_DATABASE_URL", "postgresql+asyncpg://u:p@h/twin")
    monkeypatch.setenv("RCA_SHARED_SECRET", "short")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_defaults_and_secret_masking(monkeypatch):
    monkeypatch.setenv("RCA_DATABASE_URL", "postgresql+asyncpg://u:p@h/twin")
    monkeypatch.setenv("RCA_SHARED_SECRET", "s" * 32)
    monkeypatch.setenv("MQTT_TOPICS", "maa/#, other/+/x")
    s = Settings(_env_file=None)
    assert s.TWIN_SOURCE_MODE == "live" and s.MQTT_HOST is None and s.MQTT_PORT == 1883
    assert s.mqtt_topics == ["maa/#", "other/+/x"]
    assert "s" * 32 not in repr(s)


def test_get_settings_is_cached(monkeypatch):
    monkeypatch.setenv("RCA_DATABASE_URL", "postgresql+asyncpg://u:p@h/twin")
    monkeypatch.setenv("RCA_SHARED_SECRET", "x" * 32)
    get_settings.cache_clear()
    try:
        assert get_settings() is get_settings()
    finally:
        get_settings.cache_clear()

import pytest
from pydantic import ValidationError
from sqlalchemy.engine import make_url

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


def test_database_url_is_built_from_the_api_password(monkeypatch):
    monkeypatch.delenv("RCA_DATABASE_URL", raising=False)
    monkeypatch.delenv("DB_HOST", raising=False)
    monkeypatch.setenv("RCA_SHARED_SECRET", "x" * 32)
    monkeypatch.setenv("BLYZK_API_PASSWORD", "pw")
    assert (
        Settings(_env_file=None).RCA_DATABASE_URL
        == "postgresql+asyncpg://blyzk_api:pw@db:5432/blyzk"
    )
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    assert (
        Settings(_env_file=None).RCA_DATABASE_URL
        == "postgresql+asyncpg://blyzk_api:pw@127.0.0.1:5432/blyzk"
    )


def test_a_password_with_url_characters_survives_the_built_url(monkeypatch):
    monkeypatch.delenv("RCA_DATABASE_URL", raising=False)
    monkeypatch.setenv("RCA_SHARED_SECRET", "x" * 32)
    monkeypatch.setenv("BLYZK_API_PASSWORD", "p@ss/w:rd#?%")
    url = make_url(Settings(_env_file=None).RCA_DATABASE_URL)
    assert (url.username, url.password, url.host, url.database) == (
        "blyzk_api",
        "p@ss/w:rd#?%",
        "db",
        "blyzk",
    )


def test_a_poll_interval_below_three_seconds_is_refused(monkeypatch):
    monkeypatch.setenv("RCA_DATABASE_URL", "postgresql+asyncpg://u:p@h/twin")
    monkeypatch.setenv("RCA_SHARED_SECRET", "x" * 32)
    monkeypatch.setenv("JOBS_POLL_SECONDS", "2")
    with pytest.raises(ValidationError, match="JOBS_POLL_SECONDS"):
        Settings(_env_file=None)
    monkeypatch.setenv("JOBS_POLL_SECONDS", "3")
    assert Settings(_env_file=None).JOBS_POLL_SECONDS == 3


def test_explicit_database_url_wins(monkeypatch):
    monkeypatch.setenv("RCA_DATABASE_URL", "postgresql+asyncpg://u:p@h/twin")
    monkeypatch.setenv("RCA_SHARED_SECRET", "x" * 32)
    monkeypatch.setenv("BLYZK_API_PASSWORD", "pw")
    assert Settings(_env_file=None).RCA_DATABASE_URL == "postgresql+asyncpg://u:p@h/twin"


def test_missing_url_and_password_fails(monkeypatch):
    monkeypatch.delenv("RCA_DATABASE_URL", raising=False)
    monkeypatch.delenv("BLYZK_API_PASSWORD", raising=False)
    monkeypatch.setenv("RCA_SHARED_SECRET", "x" * 32)
    with pytest.raises(ValidationError, match="BLYZK_API_PASSWORD"):
        Settings(_env_file=None)


def test_twin_is_enabled_unless_switched_off(monkeypatch):
    monkeypatch.setenv("RCA_DATABASE_URL", "postgresql+asyncpg://u:p@h/twin")
    monkeypatch.setenv("RCA_SHARED_SECRET", "x" * 32)
    monkeypatch.delenv("TWIN_ENABLED", raising=False)
    assert Settings(_env_file=None).TWIN_ENABLED is True
    monkeypatch.setenv("TWIN_ENABLED", "false")
    assert Settings(_env_file=None).TWIN_ENABLED is False


def test_get_settings_is_cached(monkeypatch):
    monkeypatch.setenv("RCA_DATABASE_URL", "postgresql+asyncpg://u:p@h/twin")
    monkeypatch.setenv("RCA_SHARED_SECRET", "x" * 32)
    get_settings.cache_clear()
    try:
        assert get_settings() is get_settings()
    finally:
        get_settings.cache_clear()

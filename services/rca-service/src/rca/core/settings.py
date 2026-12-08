from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Built from DB_HOST and BLYZK_API_PASSWORD (login blyzk_api) when not set explicitly.
    RCA_DATABASE_URL: str = ""
    DB_HOST: str = "db"
    BLYZK_API_PASSWORD: SecretStr | None = None
    RCA_SHARED_SECRET: SecretStr = Field(min_length=32)

    # False: rca-api serves the app domains only (no plant routes, stores, tracker or bus consumer).
    TWIN_ENABLED: bool = True
    TWIN_SOURCE_MODE: Literal["live", "replay"] = "live"
    TWIN_OVERVIEW_SCOPE: str = "stacking:*"
    TWIN_RCA_SCOPE: str = "stacking:7"
    RETENTION_DAYS: int = 30
    FRESHNESS_S: int = 300

    MQTT_HOST: str | None = None
    MQTT_PORT: int = 1883
    MQTT_USERNAME: str | None = None
    MQTT_PASSWORD: SecretStr | None = None
    MQTT_CLIENT_ID: str = "blyzk-twin-ingest"
    MQTT_TOPICS: str = "maa/#"
    MQTT_TLS_CA: str | None = None
    MQTT_TLS_CERT: str | None = None
    MQTT_TLS_KEY: str | None = None

    BUS_HOST: str = "mosquitto"
    BUS_PORT: int = 1883
    BUS_USERNAME: str | None = None
    BUS_PASSWORD: SecretStr | None = None

    REPLAY_BROKER_HOST: str = "mosquitto"
    REPLAY_BROKER_PORT: int = 1883
    REPLAY_BROKER_USERNAME: str | None = None
    REPLAY_BROKER_PASSWORD: SecretStr | None = None
    MQTT_LIVE_HOST: str | None = None

    OPCUA_ENABLED: bool = False
    OPCUA_ENDPOINT: str | None = None
    OPCUA_SECURITY_POLICY: str = "None"
    OPCUA_SECURITY_MODE: str = "None"
    OPCUA_CLIENT_CERT: str | None = None
    OPCUA_CLIENT_KEY: str | None = None
    OPCUA_SERVER_CERT: str | None = None
    OPCUA_USERNAME: str | None = None
    OPCUA_PASSWORD: SecretStr | None = None
    OPCUA_NODES_FILE: str | None = None

    RCA_ALLOWED_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    TEMPLATE_PATH: str = "config/stacker.yaml"
    LOG_LEVEL: str = "INFO"

    @model_validator(mode="after")
    def _build_database_url(self) -> Self:
        if not self.RCA_DATABASE_URL:
            if self.BLYZK_API_PASSWORD is None:
                raise ValueError("set RCA_DATABASE_URL or BLYZK_API_PASSWORD")
            password = self.BLYZK_API_PASSWORD.get_secret_value()
            self.RCA_DATABASE_URL = (
                f"postgresql+asyncpg://blyzk_api:{password}@{self.DB_HOST}:5432/blyzk"
            )
        return self

    @property
    def allowed_origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.RCA_ALLOWED_ORIGINS.split(",") if o.strip()]

    @property
    def mqtt_topics(self) -> list[str]:
        return [t.strip() for t in self.MQTT_TOPICS.split(",") if t.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

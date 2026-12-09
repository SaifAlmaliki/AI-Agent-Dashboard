from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Built from DB_HOST and BLYZK_API_PASSWORD (login blyzk_api) when not set explicitly.
    RCA_DATABASE_URL: str = ""
    DB_HOST: str = "db"
    BLYZK_API_PASSWORD: SecretStr | None = None
    RCA_SHARED_SECRET: SecretStr = Field(min_length=MIN_SECRET_LENGTH)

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

    # Background tasks: where the web app's run route is, and the secret that signs the calls to it
    # (infra/env/jobs.env). Without either one nothing is dispatched.
    JOBS_TARGET_URL: str | None = None
    JOBS_SIGNING_SECRET: SecretStr | None = None
    # The longest a background run may take; the web app reads the same variable
    JOBS_TIMEOUT_SECONDS: int = Field(300, ge=120, le=1800)
    # Not below 3: the tick's timeout has to outlast the dispatch HTTP call
    JOBS_POLL_SECONDS: int = Field(15, ge=3)
    # Runs that may be going at once
    JOBS_MAX_RUNNING: int = Field(3, ge=1)

    TEMPLATE_PATH: str = "config/stacker.yaml"
    LOG_LEVEL: str = "INFO"

    @model_validator(mode="after")
    def _check_signing_secret(self) -> Self:
        secret = self.JOBS_SIGNING_SECRET
        if secret is not None and len(secret.get_secret_value()) < MIN_SECRET_LENGTH:
            raise ValueError(f"JOBS_SIGNING_SECRET must be at least {MIN_SECRET_LENGTH} characters")
        return self

    @model_validator(mode="after")
    def _build_database_url(self) -> Self:
        if not self.RCA_DATABASE_URL:
            if self.BLYZK_API_PASSWORD is None:
                raise ValueError("set RCA_DATABASE_URL or BLYZK_API_PASSWORD")
            password = self.BLYZK_API_PASSWORD.get_secret_value()
            self.RCA_DATABASE_URL = URL.create(
                "postgresql+asyncpg",
                username="blyzk_api",
                password=password,
                host=self.DB_HOST,
                port=5432,
                database="blyzk",
            ).render_as_string(hide_password=False)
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

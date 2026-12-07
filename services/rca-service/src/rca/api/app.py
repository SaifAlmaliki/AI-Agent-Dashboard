from fastapi import FastAPI

from rca import __version__
from rca.api.routers import health
from rca.core.logging import configure_logging
from rca.core.settings import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.LOG_LEVEL)
    app = FastAPI(title="blyzk knowledge twin", version=__version__)
    app.state.settings = settings
    app.include_router(health.router, prefix="/v1")
    return app

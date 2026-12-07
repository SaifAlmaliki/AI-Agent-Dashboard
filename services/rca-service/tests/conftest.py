import asyncio
import sys
import warnings

import httpx
import pytest

from rca.api.app import create_app
from rca.core.settings import Settings

if sys.platform == "win32":
    with warnings.catch_warnings():
        # deprecated for removal in 3.16; aiomqtt still needs the selector loop on Windows
        warnings.simplefilter("ignore", DeprecationWarning)
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        RCA_DATABASE_URL="postgresql+asyncpg://u:p@localhost/twin",
        RCA_SHARED_SECRET="x" * 32,
    )


@pytest.fixture
async def client(test_settings: Settings):
    transport = httpx.ASGITransport(app=create_app(test_settings))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c

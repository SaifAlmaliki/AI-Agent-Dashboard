from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Annotated

import httpx
from fastapi import FastAPI

from rca.core.app_model import AppModel, query_alias


class Sample(AppModel):
    created_at: datetime
    display_name: str


def test_fields_are_camel_case_on_the_wire():
    sample = Sample(created_at=datetime(2026, 1, 1, tzinfo=UTC), display_name="Ada")
    assert set(sample.model_dump(by_alias=True)) == {"createdAt", "displayName"}


def test_models_accept_python_names_aliases_and_attributes():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    by_name = Sample(created_at=now, display_name="Ada")
    by_alias = Sample.model_validate({"createdAt": now, "displayName": "Ada"})
    row = SimpleNamespace(created_at=now, display_name="Ada")
    assert by_name == by_alias == Sample.model_validate(row)


async def test_query_alias_reads_the_camel_case_name_and_nothing_else():
    app = FastAPI()

    @app.get("/q")
    async def read(
        user_id: Annotated[str | None, query_alias("user_id")] = None,
        page_size: Annotated[int, query_alias("page_size", ge=1)] = 10,
    ):
        return {"userId": user_id, "pageSize": page_size}

    @app.get("/plain")
    async def plain(user_id: str | None = query_alias("user_id", None, max_length=5)):
        return {"userId": user_id}

    @app.get("/required")
    async def required(user_id: Annotated[str, query_alias("user_id")]):
        return {"userId": user_id}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        camel = await client.get("/q", params={"userId": "u1", "pageSize": 5})
        snake = await client.get("/q", params={"user_id": "u1", "page_size": 5})
        invalid = await client.get("/q", params={"pageSize": 0})
        with_default = await client.get("/plain", params={"userId": "u2"})
        too_long = await client.get("/plain", params={"userId": "abcdef"})
        required = await client.get("/required", params={"userId": "u3"})
        missing = await client.get("/required", params={"user_id": "u3"})
    assert camel.json() == {"userId": "u1", "pageSize": 5}
    assert snake.json() == {"userId": None, "pageSize": 10}
    assert invalid.status_code == 422
    assert with_default.json() == {"userId": "u2"} and too_long.status_code == 422
    assert required.json() == {"userId": "u3"}
    assert missing.status_code == 422  # no default given: the parameter is required
    parameters = app.openapi()["paths"]["/q"]["get"]["parameters"]
    assert [p["name"] for p in parameters] == ["userId", "pageSize"]

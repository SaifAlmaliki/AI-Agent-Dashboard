from datetime import UTC, datetime
from types import SimpleNamespace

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
        user_id: str | None = query_alias("user_id"),
        page_size: int = query_alias("page_size", 10, ge=1),
    ):
        return {"userId": user_id, "pageSize": page_size}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        camel = await client.get("/q", params={"userId": "u1", "pageSize": 5})
        snake = await client.get("/q", params={"user_id": "u1", "page_size": 5})
        invalid = await client.get("/q", params={"pageSize": 0})
    assert camel.json() == {"userId": "u1", "pageSize": 5}
    assert snake.json() == {"userId": None, "pageSize": 10}
    assert invalid.status_code == 422
    parameters = app.openapi()["paths"]["/q"]["get"]["parameters"]
    assert [p["name"] for p in parameters] == ["userId", "pageSize"]

import httpx
from fastapi import FastAPI

from rca.core.paging import keyset_page, limit_query


def test_keyset_page_with_more_rows_returns_the_last_kept_cursor():
    assert keyset_page([5, 4, 3], 2, lambda r: r) == ([5, 4], 4)


def test_keyset_page_without_more_rows_has_no_cursor():
    assert keyset_page([5, 4], 2, lambda r: r) == ([5, 4], None)
    assert keyset_page([], 2, lambda r: r) == ([], None)


def test_keyset_page_cursor_is_computed_from_the_row():
    rows = [{"id": 3}, {"id": 2}, {"id": 1}]
    assert keyset_page(rows, 2, lambda r: r["id"]) == (rows[:2], 2)


async def test_limit_query_default_and_bounds():
    app = FastAPI()

    @app.get("/n")
    async def n(limit: int = limit_query(20, 50)) -> int:
        return limit

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.get("/n")).json() == 20
        assert (await c.get("/n", params={"limit": 50})).json() == 50
        assert (await c.get("/n", params={"limit": 51})).status_code == 422
        assert (await c.get("/n", params={"limit": 0})).status_code == 422

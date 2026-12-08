import httpx
import pytest
from fastapi import FastAPI, HTTPException, Query
from structlog.testing import capture_logs

from rca.core.errors import (
    STATUS_CODES,
    Conflict,
    DomainError,
    Forbidden,
    Gone,
    LimitReached,
    Locked,
    NotFound,
    PasswordChangeRequired,
    Unauthorized,
    Unavailable,
    Validation,
    install_error_handlers,
)


def make_app() -> FastAPI:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/conflict")
    async def conflict():
        raise Conflict("You've already picked a design for this widget.")

    @app.get("/custom")
    async def custom():
        raise DomainError("Nope.", code="custom_code", status=418)

    @app.get("/missing")
    async def missing():
        raise HTTPException(404, detail="no such thing")

    @app.get("/teapot")
    async def teapot():
        raise HTTPException(418, detail="short and stout", headers={"X-Tea": "pot"})

    @app.get("/unauthorized")
    async def unauthorized():
        raise Unauthorized("Please sign in again.")

    @app.get("/typed")
    async def typed(n: int = Query()):
        return n

    @app.get("/boom")
    async def boom():
        raise RuntimeError("secret internals")

    return app


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=make_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_domain_error_body(client):
    r = await client.get("/conflict")
    assert r.status_code == 409
    assert r.json() == {
        "detail": "You've already picked a design for this widget.",
        "code": "conflict",
    }


async def test_domain_error_overrides_code_and_status(client):
    r = await client.get("/custom")
    assert (r.status_code, r.json()) == (418, {"detail": "Nope.", "code": "custom_code"})


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (DomainError, 400, "bad_request"),
        (NotFound, 404, "not_found"),
        (Unauthorized, 401, "unauthorized"),
        (Forbidden, 403, "forbidden"),
        (Conflict, 409, "conflict"),
        (Validation, 400, "invalid"),
        (LimitReached, 409, "limit_reached"),
        (Gone, 410, "gone"),
        (Locked, 423, "locked"),
        (PasswordChangeRequired, 403, "password_change_required"),
        (Unavailable, 503, "unavailable"),
    ],
)
def test_error_defaults(error, status, code):
    exc = error("Oops.")
    assert (exc.status, exc.code, exc.detail, str(exc)) == (status, code, "Oops.", "Oops.")


async def test_http_exception_gets_a_code(client):
    r = await client.get("/missing")
    assert r.status_code == 404
    assert r.json() == {"detail": "no such thing", "code": "not_found"}


async def test_http_exception_keeps_headers_and_falls_back_to_a_status_code(client):
    r = await client.get("/teapot")
    assert r.status_code == 418
    assert r.headers["x-tea"] == "pot"
    assert r.json()["code"] == "http_418"


async def test_unrouted_path_and_method_get_codes(client):
    assert (await client.get("/nowhere")).json()["code"] == "not_found"
    assert (await client.post("/missing")).json()["code"] == "method_not_allowed"


async def test_401_asks_for_a_bearer_token(client):
    r = await client.get("/unauthorized")
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


async def test_validation_error_body(client):
    r = await client.get("/typed", params={"n": "x"})
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "invalid_request"
    assert isinstance(body["detail"], str)
    assert body == {"detail": "The request isn't valid.", "code": "invalid_request"}


async def test_unhandled_error_is_one_generic_body_and_is_logged():
    # the server middleware re-raises after answering; the client must still get the body
    transport = httpx.ASGITransport(app=make_app(), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        with capture_logs() as logs:
            r = await c.get("/boom")
    assert r.status_code == 500
    assert r.json() == {"detail": "Something went wrong.", "code": "internal"}
    assert "secret" not in r.text and "Traceback" not in r.text
    assert [(e["event"], e["log_level"]) for e in logs] == [("unhandled_error", "error")]
    assert "secret internals" in logs[0]["error"]


def test_status_codes_table():
    assert STATUS_CODES[413] == "too_large" and STATUS_CODES[422] == "invalid_request"

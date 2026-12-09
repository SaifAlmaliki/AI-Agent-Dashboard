import asyncio
from datetime import UTC, datetime, timedelta
from typing import Annotated

import pytest
from fastapi import Depends
from sqlalchemy import text

from rca.api.deps import require
from rca.core.auth import Principal
from rca.core.permissions import Permission
from rca.core.security import dummy_password_hash, hash_token, sign_run_token
from rca.domains.auth import repository, service

pytestmark = pytest.mark.integration

BAD_CREDENTIALS = {"detail": "Email or password is incorrect.", "code": "bad_credentials"}
LOCKED = {"detail": "Too many attempts. Try again in a few minutes.", "code": "locked"}
SECRET = "x" * 32


@pytest.fixture(autouse=True)
def _probe_routes(api_app):
    """Stand-ins for the domain routes that arrive later: one per need the tests exercise."""

    def who(p: Principal) -> dict:
        return {"sub": p.sub, "kind": p.kind, "taskId": p.task_id, "agentId": p.agent_id}

    @api_app.get("/t/agents")
    async def agents(p: Annotated[Principal, Depends(require(Permission.AGENTS_USE))]):
        return who(p)

    @api_app.get("/t/run")
    async def run(
        p: Annotated[Principal, Depends(require(Permission.AGENTS_USE, allow_run=True))],
    ):
        return who(p)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def sign_in(client, user: dict, password: str | None = None):
    body = {"email": user["email"], "password": password or user["password"]}
    return await client.post("/v1/auth/sign-in", json=body)


async def scalar(engine, sql: str, **params):
    async with engine.connect() as conn:
        return (await conn.execute(text(sql), params)).scalar()


async def column(engine, sql: str) -> list:
    async with engine.connect() as conn:
        return [row[0] for row in await conn.execute(text(sql))]


async def execute(engine, sql: str, **params) -> None:
    async with engine.begin() as conn:
        await conn.execute(text(sql), params)


def close_to(moment: datetime, expected: datetime, seconds: float = 30) -> bool:
    return abs((moment - expected).total_seconds()) < seconds


async def test_sign_in_returns_a_token_and_stores_only_its_hash(api_client, api_engine, make_user):
    user = await make_user()
    r = await sign_in(api_client, user)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"token", "expiresAt", "mustChangePassword"}
    assert body["mustChangePassword"] is False
    expires = datetime.fromisoformat(body["expiresAt"])
    assert close_to(expires, datetime.now(UTC) + timedelta(days=7))

    stored = await scalar(api_engine, "SELECT id FROM sessions WHERE user_id = :u", u=user["id"])
    assert stored == hash_token(body["token"]) and stored != body["token"]
    assert await scalar(api_engine, "SELECT last_sign_in_at IS NOT NULL FROM users") is True


async def test_sign_in_is_case_and_space_insensitive(api_client, make_user):
    user = await make_user(email="ada@example.com")
    r = await api_client.post(
        "/v1/auth/sign-in", json={"email": "  ADA@Example.COM ", "password": user["password"]}
    )
    assert r.status_code == 200


async def test_unknown_email_and_wrong_password_give_the_same_error(api_client, make_user):
    user = await make_user()
    unknown = await api_client.post(
        "/v1/auth/sign-in", json={"email": "nobody@example.com", "password": "whatever 1"}
    )
    wrong = await sign_in(api_client, user, "not the password")
    for r in (unknown, wrong):
        assert (r.status_code, r.json()) == (401, BAD_CREDENTIALS)


async def test_five_failures_lock_for_15_minutes(api_client, api_engine, make_user):
    user = await make_user()
    for _ in range(4):
        assert (await sign_in(api_client, user, "wrong one")).status_code == 401
    fifth = await sign_in(api_client, user, "wrong one")
    assert (fifth.status_code, fifth.json()) == (423, LOCKED)

    right = await sign_in(api_client, user)
    assert (right.status_code, right.json()) == (423, LOCKED)
    locked_until = await scalar(api_engine, "SELECT locked_until FROM users")
    assert close_to(locked_until, datetime.now(UTC) + timedelta(minutes=15))
    assert await scalar(api_engine, "SELECT count(*) FROM sessions") == 0


async def test_a_correct_password_signs_in_again_once_the_lock_has_passed(
    api_client, api_engine, make_user
):
    user = await make_user()
    await execute(api_engine, "UPDATE users SET locked_until = now() - interval '1 minute'")
    assert (await sign_in(api_client, user)).status_code == 200
    assert await scalar(api_engine, "SELECT locked_until FROM users") is None


async def test_concurrent_failures_count_atomically(api_client, api_engine, make_user):
    user = await make_user()
    results = await asyncio.gather(*(sign_in(api_client, user, "wrong one") for _ in range(5)))
    assert {r.status_code for r in results} <= {401, 423}
    assert any(r.status_code == 423 for r in results)
    assert await scalar(api_engine, "SELECT failed_sign_ins FROM users") == 0
    assert await scalar(api_engine, "SELECT locked_until > now() FROM users") is True


async def test_disabled_user_gets_bad_credentials(api_client, api_engine, make_user):
    user = await make_user(disabled=True)
    r = await sign_in(api_client, user)
    assert (r.status_code, r.json()) == (401, BAD_CREDENTIALS)
    assert await scalar(api_engine, "SELECT count(*) FROM sessions") == 0


async def test_sign_in_deletes_expired_sessions(api_client, api_engine, make_user):
    user, other = await make_user(), await make_user()
    for owner, name in ((user, "old-own"), (other, "old-other")):
        await execute(
            api_engine,
            "INSERT INTO sessions (id, user_id, expires_at) "
            "VALUES (:id, :u, now() - interval '1 day')",
            id=name,
            u=owner["id"],
        )
    assert (await sign_in(api_client, user)).status_code == 200
    ids = await column(api_engine, "SELECT id FROM sessions")
    assert "old-own" not in ids and "old-other" in ids and len(ids) == 2


async def test_session_endpoint_returns_the_user_and_permissions(api_client, make_user, login):
    user = await make_user(role="engineer")
    r = await api_client.get("/v1/auth/session", headers=await login(user))
    assert r.status_code == 200
    body = r.json()
    assert body["user"] == {
        "id": user["id"],
        "email": user["email"],
        "name": user["name"],
        "image": None,
        "role": "engineer",
        "mustChangePassword": False,
    }
    assert "plant.configure" in body["permissions"] and "users.manage" not in body["permissions"]
    expires = datetime.fromisoformat(body["expiresAt"])
    assert close_to(expires, datetime.now(UTC) + timedelta(days=7))


async def test_session_endpoint_slides_when_less_than_half_left(
    api_client, api_engine, make_user, login
):
    headers = await login(await make_user())
    await execute(api_engine, "UPDATE sessions SET expires_at = now() + interval '3 days'")
    r = await api_client.get("/v1/auth/session", headers=headers)
    assert r.status_code == 200
    stored = await scalar(api_engine, "SELECT expires_at FROM sessions")
    assert close_to(stored, datetime.now(UTC) + timedelta(days=7))
    assert close_to(datetime.fromisoformat(r.json()["expiresAt"]), stored, seconds=1)


async def test_session_endpoint_leaves_a_young_session_alone(
    api_client, api_engine, make_user, login
):
    headers = await login(await make_user())
    await execute(api_engine, "UPDATE sessions SET expires_at = now() + interval '5 days'")
    before = await scalar(api_engine, "SELECT expires_at FROM sessions")
    assert (await api_client.get("/v1/auth/session", headers=headers)).status_code == 200
    assert await scalar(api_engine, "SELECT expires_at FROM sessions") == before


async def test_expired_or_disabled_session_is_401(api_client, api_engine, make_user, login):
    headers = await login(await make_user())
    await execute(api_engine, "UPDATE users SET disabled_at = now()")
    disabled = await api_client.get("/v1/auth/session", headers=headers)
    assert (disabled.status_code, disabled.json()["code"]) == (401, "unauthorized")

    await execute(api_engine, "UPDATE users SET disabled_at = NULL")
    assert (await api_client.get("/v1/auth/session", headers=headers)).status_code == 200
    await execute(api_engine, "UPDATE sessions SET expires_at = now() - interval '1 second'")
    expired = await api_client.get("/v1/auth/session", headers=headers)
    assert (expired.status_code, expired.json()["code"]) == (401, "unauthorized")


async def test_session_routes_need_a_signed_in_user(api_client):
    for method, path in (
        ("GET", "/v1/auth/session"),
        ("POST", "/v1/auth/sign-out"),
        ("POST", "/v1/auth/change-password"),
    ):
        r = await api_client.request(method, path)
        assert r.status_code == 401, path


async def test_must_change_password_is_limited(api_client, make_user):
    user = await make_user(must_change_password=True)
    r = await sign_in(api_client, user)
    assert r.json()["mustChangePassword"] is True
    headers = bearer(r.json()["token"])
    session = await api_client.get("/v1/auth/session", headers=headers)
    assert session.status_code == 200 and session.json()["user"]["mustChangePassword"] is True
    blocked = await api_client.get("/t/agents", headers=headers)
    assert blocked.status_code == 403
    assert blocked.json() == {
        "detail": "Change your password first.",
        "code": "password_change_required",
    }


async def test_change_password_revokes_other_sessions_only(api_client, make_user, login):
    user, other = await make_user(must_change_password=True), await make_user()
    here, elsewhere, theirs = await login(user), await login(user), await login(other)
    r = await api_client.post(
        "/v1/auth/change-password",
        headers=here,
        json={"current": user["password"], "next": "a brand new one"},
    )
    assert r.status_code == 204 and r.content == b""
    assert (await api_client.get("/v1/auth/session", headers=elsewhere)).status_code == 401
    assert (await api_client.get("/v1/auth/session", headers=theirs)).status_code == 200

    session = await api_client.get("/v1/auth/session", headers=here)
    assert session.status_code == 200 and session.json()["user"]["mustChangePassword"] is False
    assert (await sign_in(api_client, user)).status_code == 401
    assert (await sign_in(api_client, user, "a brand new one")).status_code == 200


async def test_change_password_errors(api_client, make_user, login):
    user = await make_user()
    headers = await login(user)

    async def change(current: str, new: str):
        r = await api_client.post(
            "/v1/auth/change-password", headers=headers, json={"current": current, "next": new}
        )
        return r.status_code, r.json()

    assert await change("nope nope", "short") == (
        400,
        {"detail": "Your current password is incorrect.", "code": "wrong_password"},
    )
    assert await change(user["password"], "short") == (
        400,
        {"detail": "Use at least 8 characters.", "code": "weak_password"},
    )
    assert await change(user["password"], "x" * 129) == (
        400,
        {"detail": "Use at most 128 characters.", "code": "weak_password"},
    )
    assert await change(user["password"], user["password"]) == (
        400,
        {"detail": "Choose a password you haven't used here.", "code": "same_password"},
    )


async def test_sign_out_deletes_the_session(api_client, api_engine, make_user, login):
    user = await make_user()
    here, elsewhere = await login(user), await login(user)
    r = await api_client.post("/v1/auth/sign-out", headers=here)
    assert r.status_code == 204
    assert (await api_client.get("/v1/auth/session", headers=here)).status_code == 401
    assert (await api_client.get("/v1/auth/session", headers=elsewhere)).status_code == 200
    assert await scalar(api_engine, "SELECT count(*) FROM sessions") == 1


async def test_run_token_for_an_active_user_is_a_run_principal(api_client, make_user):
    user = await make_user()
    token = sign_run_token(
        user_id=user["id"], agent_id="agent-1", task_id="task-1", secret=SECRET, ttl_s=60
    )
    r = await api_client.get("/t/run", headers=bearer(token))
    assert r.status_code == 200
    assert r.json() == {"sub": user["id"], "kind": "run", "taskId": "task-1", "agentId": "agent-1"}
    refused = await api_client.get("/t/agents", headers=bearer(token))
    assert (refused.status_code, refused.json()["code"]) == (403, "run_not_allowed")


async def test_run_token_for_disabled_user_is_401(api_client, make_user):
    user = await make_user(disabled=True)
    disabled = sign_run_token(
        user_id=user["id"], agent_id="a", task_id="t", secret=SECRET, ttl_s=60
    )
    unknown = sign_run_token(
        user_id="no-such-user", agent_id="a", task_id="t", secret=SECRET, ttl_s=60
    )
    for token in (disabled, unknown):
        assert (await api_client.get("/t/run", headers=bearer(token))).status_code == 401


async def test_repository_tells_active_from_disabled_users(api_engine, make_user):
    active, gone = await make_user(), await make_user(disabled=True)
    async with api_engine.connect() as conn:
        assert await repository.is_user_active(conn, active["id"]) is True
        assert await repository.is_user_active(conn, gone["id"]) is False
        assert await repository.is_user_active(conn, "no-such-user") is False
        assert (await repository.user_principal_row(conn, active["id"])).email == active["email"]
        assert await repository.user_principal_row(conn, gone["id"]) is None


async def test_unknown_email_still_costs_one_password_verify_against_the_dummy_hash(
    api_client, make_user, monkeypatch
):
    user = await make_user()
    calls: list[str] = []
    real = service.verify_password

    def counting(plain: str, stored: str) -> bool:
        calls.append(stored)
        return real(plain, stored)

    monkeypatch.setattr(service, "verify_password", counting)
    unknown = await api_client.post(
        "/v1/auth/sign-in", json={"email": "nobody@example.com", "password": "whatever 1"}
    )
    assert unknown.status_code == 401 and calls == [dummy_password_hash()]

    calls.clear()
    assert (await sign_in(api_client, user, "not the password")).status_code == 401
    assert len(calls) == 1 and calls != [dummy_password_hash()]


async def test_sign_in_refuses_oversized_fields_before_hashing(api_client, monkeypatch):
    monkeypatch.setattr(service, "verify_password", lambda *_: pytest.fail("must not hash"))
    for body in (
        {"email": "a" * 250 + "@x.io", "password": "fine password"},
        {"email": "ada@example.com", "password": "p" * 129},
    ):
        r = await api_client.post("/v1/auth/sign-in", json=body)
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request")


async def test_stream_token_from_a_session_is_not_a_bearer_and_a_disabled_user_has_none(
    api_client, api_engine, make_user, login
):
    user = await make_user(role="operator")
    headers = await login(user)

    minted = await api_client.post("/v1/auth/stream-token", headers=headers)
    assert minted.status_code == 200, minted.text
    body = minted.json()
    assert body["expiresIn"] == 60 and body["token"].count(".") == 2

    # Its own audience: not a session, so no route takes it as a bearer
    for path in ("/v1/auth/session", "/t/agents"):
        r = await api_client.get(path, headers=bearer(body["token"]))
        assert (r.status_code, r.json()["code"]) == (401, "unauthorized"), path
    again = await api_client.post("/v1/auth/stream-token", headers=bearer(body["token"]))
    assert again.status_code == 401

    await execute(api_engine, "UPDATE users SET disabled_at = now() WHERE id = :id", id=user["id"])
    assert (await api_client.post("/v1/auth/stream-token", headers=headers)).status_code == 401

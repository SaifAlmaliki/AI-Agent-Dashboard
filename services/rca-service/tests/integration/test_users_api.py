import asyncio
import contextlib
from datetime import datetime

import pytest
from sqlalchemy import insert, text
from sqlalchemy.exc import IntegrityError
from tests.helpers import assert_not_found_for_bad_ids

from rca import cli
from rca.core.auth import Principal
from rca.core.errors import DomainError
from rca.core.security import PASSWORD_ALPHABET, hash_token, verify_password
from rca.db.app_tables import agent_browsers, agents
from rca.domains.users import repository, service

pytestmark = pytest.mark.integration

USER_FIELDS = {
    "id",
    "name",
    "email",
    "role",
    "disabled",
    "mustChangePassword",
    "createdAt",
    "lastSignInAt",
}


async def scalar(engine, sql: str, **params):
    async with engine.connect() as conn:
        return (await conn.execute(text(sql), params)).scalar()


async def execute(engine, sql: str, **params) -> None:
    async with engine.begin() as conn:
        await conn.execute(text(sql), params)


async def sessions_of(engine, user_id: str) -> int:
    return await scalar(engine, "SELECT count(*) FROM sessions WHERE user_id = :u", u=user_id)


@pytest.fixture
async def admin(make_user, login):
    user = await make_user(role="admin")
    return user, await login(user)


@pytest.fixture
async def other_admin(make_user):
    """A second active admin, so the last-admin rule doesn't get in the way."""
    return await make_user(role="admin")


def new_user(**over) -> dict:
    return {
        "name": "  Grace Hopper ",
        "email": " Grace@Example.COM ",
        "role": "operator",
        "password": "a first password",
        **over,
    }


async def test_admin_only(api_client, make_user, login):
    operator = await make_user(role="operator")
    engineer = await make_user(role="engineer")
    routes = [
        ("GET", "/v1/users", None),
        ("GET", "/v1/users/generated-password", None),
        ("POST", "/v1/users", new_user()),
        ("POST", f"/v1/users/{operator['id']}/reset-password", {"password": "another one 1"}),
        ("PATCH", f"/v1/users/{operator['id']}", {"role": "engineer"}),
        ("POST", f"/v1/users/{operator['id']}/disable", {"intent": "disable"}),
        ("POST", f"/v1/users/{operator['id']}/enable", None),
        ("DELETE", f"/v1/users/{operator['id']}", None),
    ]
    for user in (operator, engineer):
        headers = await login(user)
        for method, path, body in routes:
            r = await api_client.request(method, path, headers=headers, json=body)
            assert (r.status_code, r.json()["code"]) == (403, "forbidden"), (user["role"], path)
    for method, path, body in routes:
        assert (await api_client.request(method, path, json=body)).status_code == 401


async def test_create_list_reset_role_enable(api_client, api_engine, admin, make_user, login):
    _, headers = admin
    created = await api_client.post("/v1/users", headers=headers, json=new_user())
    assert created.status_code == 201
    body = created.json()
    assert set(body) == USER_FIELDS
    assert (body["name"], body["email"], body["role"]) == (
        "Grace Hopper",
        "grace@example.com",
        "operator",
    )
    assert (body["disabled"], body["mustChangePassword"], body["lastSignInAt"]) == (
        False,
        True,
        None,
    )
    datetime.fromisoformat(body["createdAt"])
    grace = {"email": body["email"], "password": "a first password"}

    listed = await api_client.get("/v1/users", headers=headers)
    assert listed.status_code == 200
    users = listed.json()
    assert [u["id"] for u in users][-1] == body["id"]  # oldest first
    assert all(set(u) == USER_FIELDS for u in users)

    first = await api_client.post("/v1/auth/sign-in", json=grace)
    assert first.status_code == 200 and first.json()["mustChangePassword"] is True

    reset = await api_client.post(
        f"/v1/users/{body['id']}/reset-password",
        headers=headers,
        json={"password": "a second password"},
    )
    assert (reset.status_code, reset.content) == (204, b"")
    assert await sessions_of(api_engine, body["id"]) == 0
    assert (await api_client.post("/v1/auth/sign-in", json=grace)).status_code == 401
    again = await api_client.post(
        "/v1/auth/sign-in", json={**grace, "password": "a second password"}
    )
    assert again.status_code == 200 and again.json()["mustChangePassword"] is True

    role = await api_client.patch(
        f"/v1/users/{body['id']}", headers=headers, json={"role": "engineer"}
    )
    assert (role.status_code, role.content) == (204, b"")
    assert await sessions_of(api_engine, body["id"]) == 0
    assert await scalar(api_engine, "SELECT role FROM users WHERE id = :i", i=body["id"]) == (
        "engineer"
    )

    disabled = await api_client.post(
        f"/v1/users/{body['id']}/disable", headers=headers, json={"intent": "disable"}
    )
    assert (disabled.status_code, disabled.json()) == (200, {"browsers": []})
    refused = await api_client.post(
        "/v1/auth/sign-in", json={**grace, "password": "a second password"}
    )
    assert refused.status_code == 401
    enabled = await api_client.post(f"/v1/users/{body['id']}/enable", headers=headers)
    assert (enabled.status_code, enabled.content) == (204, b"")
    assert (
        await api_client.post("/v1/auth/sign-in", json={**grace, "password": "a second password"})
    ).status_code == 200


async def test_reset_password_clears_a_lockout(api_client, api_engine, admin, make_user):
    _, headers = admin
    target = await make_user()
    await execute(
        api_engine,
        "UPDATE users SET failed_sign_ins = 3, locked_until = now() + interval '10 minutes' "
        "WHERE id = :i",
        i=target["id"],
    )
    r = await api_client.post(
        f"/v1/users/{target['id']}/reset-password",
        headers=headers,
        json={"password": "fresh password"},
    )
    assert r.status_code == 204
    row = (
        await api_client.post(
            "/v1/auth/sign-in", json={"email": target["email"], "password": "fresh password"}
        )
    ).status_code
    assert row == 200


async def test_input_problems_are_400_with_todays_messages(api_client, admin):
    _, headers = admin

    async def create(**over):
        r = await api_client.post("/v1/users", headers=headers, json=new_user(**over))
        return r.status_code, r.json()

    assert await create(name="   ") == (
        400,
        {"detail": "Enter a name.", "code": "name_required"},
    )
    assert await create(email="not an email") == (
        400,
        {"detail": "Enter a valid email address.", "code": "invalid_email"},
    )
    assert await create(password="short") == (
        400,
        {"detail": "Use at least 8 characters.", "code": "weak_password"},
    )
    assert (await create(password="x" * 129))[1]["detail"] == "Use at most 128 characters."
    target = await api_client.get("/v1/users", headers=headers)
    reset = await api_client.post(
        f"/v1/users/{target.json()[0]['id']}/reset-password",
        headers=headers,
        json={"password": "short"},
    )
    assert (reset.status_code, reset.json()["code"]) == (400, "weak_password")


async def test_email_taken_is_409(api_client, admin, make_user):
    _, headers = admin
    await make_user(email="taken@example.com")
    r = await api_client.post(
        "/v1/users", headers=headers, json=new_user(email=" TAKEN@example.com ")
    )
    assert (r.status_code, r.json()) == (
        409,
        {"detail": "An account with this email already exists.", "code": "email_taken"},
    )


async def test_member_role_is_rejected(api_client, api_engine, admin):
    _, headers = admin
    r = await api_client.post("/v1/users", headers=headers, json=new_user(role="member"))
    assert (r.status_code, r.json()["code"]) == (422, "invalid_request")
    target = (await api_client.get("/v1/users", headers=headers)).json()[0]
    patched = await api_client.patch(
        f"/v1/users/{target['id']}", headers=headers, json={"role": "member"}
    )
    assert patched.status_code == 422
    with pytest.raises(IntegrityError, match="users_role_check"):
        await execute(api_engine, "UPDATE users SET role = 'member'")


async def test_self_protection_messages(api_client, api_engine, admin, other_admin):
    me, headers = admin
    url = f"/v1/users/{me['id']}"
    attempts = {
        "You can't remove your own admin access.": api_client.patch(
            url, headers=headers, json={"role": "engineer"}
        ),
        "You can't disable your own account.": api_client.post(
            f"{url}/disable", headers=headers, json={"intent": "disable"}
        ),
        "You can't delete your own account.": api_client.post(
            f"{url}/disable", headers=headers, json={"intent": "delete"}
        ),
    }
    for message, attempt in attempts.items():
        response = await attempt
        assert (response.status_code, response.json()) == (
            400,
            {"detail": message, "code": "self_change"},
        )
    assert await scalar(api_engine, "SELECT role FROM users WHERE id = :i", i=me["id"]) == "admin"
    assert (
        await scalar(api_engine, "SELECT disabled_at FROM users WHERE id = :i", i=me["id"]) is None
    )
    deleting = await api_client.delete(url, headers=headers)
    assert (deleting.status_code, deleting.json()["code"]) == (400, "self_change")


@pytest.fixture
def interleave(monkeypatch):
    """Makes two requests meet right after they have counted the active admins, so a change that
    doesn't hold the admins locked (FOR UPDATE) lets both decide on the same stale count. With the
    lock the second request is stuck in the database and never arrives: the first gives up
    waiting."""
    arrived = 0
    both = asyncio.Event()
    locked = repository.lock_active_admin_ids

    async def lock_then_wait(conn):
        nonlocal arrived
        ids = await locked(conn)
        arrived += 1
        if arrived == 2:
            both.set()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(both.wait(), timeout=1.5)
        return ids

    monkeypatch.setattr(repository, "lock_active_admin_ids", lock_then_wait)


def stale_admin() -> Principal:
    """Someone whose admin session was valid when the request started: not the target."""
    return Principal(sub="someone-else", name="Gone", role="admin", kind="session")


async def test_last_active_admin_cannot_be_demoted_or_disabled(api_engine, make_user):
    """The API can't reach this rule with one actor and one target who are different active
    admins (that makes two); it is what a race looks like, so call the service as a stale actor."""
    last = await make_user(role="admin")
    await make_user(role="admin", disabled=True)  # a disabled admin doesn't count
    refusal = {"detail": "There must be at least one active admin.", "code": "last_admin"}
    attempts = {
        "demote": service.set_role(api_engine, stale_admin(), last["id"], "engineer"),
        "disable": service.disable(api_engine, stale_admin(), last["id"], "disable"),
        "delete": service.disable(api_engine, stale_admin(), last["id"], "delete"),
    }
    for change, attempt in attempts.items():
        with pytest.raises(DomainError) as refused:
            await attempt
        assert (refused.value.status, refused.value.detail, refused.value.code) == (
            400,
            refusal["detail"],
            refusal["code"],
        ), change
    row = await scalar(
        api_engine,
        "SELECT role || ':' || (disabled_at IS NULL) FROM users WHERE id = :i",
        i=last["id"],
    )
    assert row == "admin:true"


async def test_a_second_admin_makes_the_change_possible(api_client, api_engine, admin, make_user):
    _, headers = admin
    target = await make_user(role="admin")
    r = await api_client.patch(
        f"/v1/users/{target['id']}", headers=headers, json={"role": "operator"}
    )
    assert r.status_code == 204
    await api_client.patch(f"/v1/users/{target['id']}", headers=headers, json={"role": "admin"})
    again = await api_client.post(
        f"/v1/users/{target['id']}/disable", headers=headers, json={"intent": "disable"}
    )
    assert again.status_code == 200


async def test_concurrent_demotions_keep_one_admin(
    api_client, api_engine, make_user, login, interleave
):
    first, second = await make_user(role="admin"), await make_user(role="admin")
    headers = {"first": await login(first), "second": await login(second)}

    async def demote(actor: str, target: dict):
        return await api_client.patch(
            f"/v1/users/{target['id']}", headers=headers[actor], json={"role": "operator"}
        )

    results = await asyncio.gather(demote("first", second), demote("second", first))
    statuses = sorted(r.status_code for r in results)
    assert statuses.count(204) == 1, [(r.status_code, r.text) for r in results]
    assert (await scalar(api_engine, "SELECT count(*) FROM users WHERE role = 'admin'")) == 1


async def test_concurrent_disables_keep_one_active_admin(
    api_client, api_engine, make_user, login, interleave
):
    first, second = await make_user(role="admin"), await make_user(role="admin")
    headers = {"first": await login(first), "second": await login(second)}

    async def disable(actor: str, target: dict):
        return await api_client.post(
            f"/v1/users/{target['id']}/disable",
            headers=headers[actor],
            json={"intent": "disable"},
        )

    results = await asyncio.gather(disable("first", second), disable("second", first))
    assert sorted(r.status_code for r in results).count(200) == 1
    active = "SELECT count(*) FROM users WHERE role = 'admin' AND disabled_at IS NULL"
    assert await scalar(api_engine, active) == 1


async def seed_browser(engine, user_id: str, *, context: str, session: str | None) -> str:
    async with engine.begin() as conn:
        agent_id = (
            await conn.execute(
                insert(agents)
                .values(user_id=user_id, name="Scout", avatar="a", color="c")
                .returning(agents.c.id)
            )
        ).scalar_one()
        await conn.execute(
            insert(agent_browsers).values(
                agent_id=agent_id, user_id=user_id, context_id=context, session_id=session
            )
        )
    return str(agent_id)


async def test_delete_is_two_step(api_client, api_engine, admin, make_user, login):
    _, headers = admin
    victim = await make_user()
    victim_headers = await login(victim)
    agent_id = await seed_browser(api_engine, victim["id"], context="ctx-1", session="sess-1")
    url = f"/v1/users/{victim['id']}"

    early = await api_client.delete(url, headers=headers)
    assert (early.status_code, early.json()) == (
        409,
        {"detail": "Disable the account first.", "code": "not_disabled"},
    )

    disabled = await api_client.post(f"{url}/disable", headers=headers, json={"intent": "delete"})
    assert disabled.status_code == 200
    assert disabled.json() == {
        "browsers": [{"agentId": agent_id, "contextId": "ctx-1", "sessionId": "sess-1"}]
    }
    assert await sessions_of(api_engine, victim["id"]) == 0
    assert (await api_client.get("/v1/auth/session", headers=victim_headers)).status_code == 401

    gone = await api_client.delete(url, headers=headers)
    assert (gone.status_code, gone.content) == (204, b"")
    assert await scalar(api_engine, "SELECT count(*) FROM users WHERE id = :i", i=victim["id"]) == 0
    assert await scalar(api_engine, "SELECT count(*) FROM agents") == 0
    assert await scalar(api_engine, "SELECT count(*) FROM agent_browsers") == 0

    again = await api_client.delete(url, headers=headers)
    assert (again.status_code, again.json()["code"]) == (404, "not_found")


async def test_disable_with_the_disable_intent_keeps_the_browsers_unlisted(
    api_client, api_engine, admin, make_user
):
    _, headers = admin
    user = await make_user()
    await seed_browser(api_engine, user["id"], context="ctx", session=None)
    r = await api_client.post(
        f"/v1/users/{user['id']}/disable", headers=headers, json={"intent": "disable"}
    )
    assert r.json() == {"browsers": []}


async def test_disabling_twice_keeps_the_first_time(api_client, api_engine, admin, make_user):
    _, headers = admin
    user = await make_user()
    url = f"/v1/users/{user['id']}/disable"
    await api_client.post(url, headers=headers, json={"intent": "disable"})
    first = await scalar(api_engine, "SELECT disabled_at FROM users WHERE id = :i", i=user["id"])
    await api_client.post(url, headers=headers, json={"intent": "disable"})
    second = await scalar(api_engine, "SELECT disabled_at FROM users WHERE id = :i", i=user["id"])
    assert first is not None and first == second


async def test_malformed_and_foreign_ids_are_404(api_client, admin):
    _, headers = admin
    foreign = "00000000-0000-0000-0000-000000000000"
    for method, path, body in (
        ("POST", "/v1/users/{id}/reset-password", {"password": "another one 1"}),
        ("PATCH", "/v1/users/{id}", {"role": "engineer"}),
        ("POST", "/v1/users/{id}/disable", {"intent": "disable"}),
        ("POST", "/v1/users/{id}/enable", None),
        ("DELETE", "/v1/users/{id}", None),
    ):
        await assert_not_found_for_bad_ids(api_client, method, path, headers, foreign, json=body)
    missing = await api_client.delete("/v1/users/nobody", headers=headers)
    assert missing.json()["detail"] == "That user no longer exists."


async def test_setting_the_same_role_changes_nothing(
    api_client, api_engine, admin, make_user, login
):
    _, headers = admin
    user = await make_user(role="engineer")
    theirs = await login(user)
    r = await api_client.patch(
        f"/v1/users/{user['id']}", headers=headers, json={"role": "engineer"}
    )
    assert r.status_code == 204
    assert (await api_client.get("/v1/auth/session", headers=theirs)).status_code == 200


async def test_setup_status(api_client, api_engine, make_user):
    assert (await api_client.get("/v1/auth/setup-status")).json() == {"hasAdmin": False}
    await make_user(role="admin", disabled=True)
    await make_user(role="engineer")
    assert (await api_client.get("/v1/auth/setup-status")).json() == {"hasAdmin": False}
    await make_user(role="admin")
    r = await api_client.get("/v1/auth/setup-status")
    assert (r.status_code, r.json()) == (200, {"hasAdmin": True})


async def test_generated_password_shape(api_client, admin):
    _, headers = admin
    seen = set()
    for _ in range(3):
        r = await api_client.get("/v1/users/generated-password", headers=headers)
        assert r.status_code == 200
        password = r.json()["password"]
        assert len(password) == 16 and set(password) <= set(PASSWORD_ALPHABET)
        seen.add(password)
    assert len(seen) == 3


async def test_create_admin_and_promote_for_the_command_line(api_engine, make_user, login):
    created = await service.create_admin(
        api_engine, name="Ada", email=" Ada@X.dev ", password="a long enough one"
    )
    assert (created.email, created.role, created.must_change_password) == (
        "ada@x.dev",
        "admin",
        False,
    )
    with pytest.raises(DomainError) as taken:
        await service.create_admin(api_engine, name="Ada", email="ada@x.dev", password="whatever 1")
    assert taken.value.code == "email_taken"
    with pytest.raises(DomainError) as bad_email:
        await service.create_admin(api_engine, name="Ada", email="nope", password="whatever 1")
    assert bad_email.value.detail == "Enter a valid email address."

    sleeper = await make_user(role="operator", disabled=True)
    await execute(
        api_engine,
        "UPDATE users SET failed_sign_ins = 2, locked_until = now() + interval '5 minutes', "
        "must_change_password = true WHERE id = :i",
        i=sleeper["id"],
    )
    await execute(
        api_engine,
        "INSERT INTO sessions (id, user_id, expires_at) VALUES (:s, :u, now() + interval '1 day')",
        s=hash_token("t"),
        u=sleeper["id"],
    )
    await service.promote_to_admin(api_engine, email=sleeper["email"], password="promoted pass 1")
    row = await scalar(
        api_engine,
        "SELECT concat_ws(',', role, disabled_at IS NULL, must_change_password, failed_sign_ins, "
        "locked_until IS NULL) FROM users WHERE id = :i",
        i=sleeper["id"],
    )
    assert row == "admin,t,f,0,t"
    assert await sessions_of(api_engine, sleeper["id"]) == 0
    stored = await scalar(
        api_engine, "SELECT password_hash FROM users WHERE id = :i", i=sleeper["id"]
    )
    assert verify_password("promoted pass 1", stored)
    with pytest.raises(DomainError) as unknown:
        await service.promote_to_admin(api_engine, email="no@one.dev", password="whatever 1")
    assert unknown.value.status == 404


def test_check_user_change_is_the_port_of_the_ts_rules():
    target = service.Target(id="t", role="admin", disabled=False)
    check = service.check_user_change
    assert check("a", target, "demote", 2) is None
    assert check("a", target, "demote", 1) == "There must be at least one active admin."
    assert check("t", target, "demote", 2) == "You can't remove your own admin access."
    assert check("t", target, "disable", 2) == "You can't disable your own account."
    assert check("t", target, "delete", 2) == "You can't delete your own account."
    for change in ("promote", "enable", "reset-password"):
        assert check("t", target, change, 1) is None
    off = service.Target(id="t", role="admin", disabled=True)
    assert check("a", off, "delete", 1) is None
    member = service.Target(id="m", role="operator", disabled=False)
    assert check("a", member, "disable", 1) is None


async def test_the_cli_hashes_the_password_once_for_either_path(api_engine, make_user, monkeypatch):
    monkeypatch.setattr(cli, "_engine", lambda: api_engine)
    hashed: list[str] = []
    real = service.hash_password
    monkeypatch.setattr(service, "hash_password", lambda p: hashed.append(p) or real(p))
    existing = await make_user(role="operator")

    created = await cli._create_admin(
        "Ada", "ada@x.dev", "a long enough one", yes=False, ask=lambda _q: pytest.fail("asked")
    )
    assert created == "Created admin ada@x.dev." and len(hashed) == 1

    hashed.clear()
    promoted = await cli._create_admin(
        "Ada", existing["email"], "another long one", yes=True, ask=lambda _q: pytest.fail("asked")
    )
    assert promoted.startswith("Promoted") and len(hashed) == 1
    role = await scalar(api_engine, "SELECT role FROM users WHERE id = :i", i=existing["id"])
    assert role == "admin"

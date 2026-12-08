from typing import Annotated

import httpx
import pytest
from fastapi import Depends
from tests.conftest import make_token, session_principal, session_token
from tests.helpers import StaticPrincipals

from rca.api.deps import require
from rca.core.auth import Principal
from rca.core.permissions import Permission
from rca.core.security import sign_run_token

SECRET = "x" * 32  # the test settings' RCA_SHARED_SECRET
CHANGE_TOKEN = "session-token-must-change"
RUN_PRINCIPAL = Principal(
    sub="user-operator", name="Test operator", role="operator", kind="run", task_id="task-1"
)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def run_token(**overrides) -> str:
    args = {"user_id": "user-operator", "agent_id": "agent-1", "task_id": "task-1"}
    return sign_run_token(**{"secret": SECRET, "ttl_s": 300, **args, **overrides})


def add_routes(app) -> None:
    def who(principal: Principal) -> dict:
        return {
            "sub": principal.sub,
            "role": principal.role,
            "kind": principal.kind,
            "taskId": principal.task_id,
            "agentId": principal.agent_id,
        }

    @app.get("/t/agents")
    async def agents(p: Annotated[Principal, Depends(require(Permission.AGENTS_USE))]):
        return who(p)

    @app.get("/t/users")
    async def users(p: Annotated[Principal, Depends(require(Permission.USERS_MANAGE))]):
        return who(p)

    @app.get("/t/plant")
    async def plant(p: Annotated[Principal, Depends(require(Permission.PLANT_READ))]):
        return who(p)

    @app.get("/t/password")
    async def password(p: Annotated[Principal, Depends(require(allow_password_change=True))]):
        return who(p)

    @app.get("/t/run")
    async def run(
        p: Annotated[Principal, Depends(require(Permission.AGENTS_USE, allow_run=True))],
    ):
        return who(p)


@pytest.fixture
async def api(build_app):
    sessions = {
        session_token(role): session_principal(role) for role in ("operator", "engineer", "admin")
    }
    sessions[CHANGE_TOKEN] = session_principal("operator", must_change_password=True)
    app = build_app(principals=StaticPrincipals(sessions, {"task-1": RUN_PRINCIPAL}))
    add_routes(app)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c


class KindlessPrincipals:
    """A source that never sets `kind` (or sets the wrong one): the dependency must stamp it."""

    async def for_session(self, token: str) -> Principal | None:
        if token == "plain-session":
            return Principal(sub="u1", name="Ada", role="operator")
        if token == "lying-session":
            return Principal(sub="u1", name="Ada", role="operator", kind="run", task_id="x")
        return None

    async def for_run(self, claims) -> Principal | None:
        return Principal(sub=claims.sub, name="Ada", role="operator")


@pytest.fixture
async def kindless_api(build_app):
    app = build_app(principals=KindlessPrincipals())
    add_routes(app)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c


async def test_the_dependency_stamps_session_kind_whatever_the_source_says(kindless_api):
    for token in ("plain-session", "lying-session"):
        r = await kindless_api.get("/t/agents", headers=bearer(token))
        assert r.status_code == 200, token
        assert r.json()["kind"] == "session"
        assert r.json()["taskId"] is None


async def test_the_dependency_stamps_run_kind_and_ids_from_the_verified_claims(kindless_api):
    token = run_token(agent_id="agent-9", task_id="task-9")
    refused = await kindless_api.get("/t/agents", headers=bearer(token))
    assert (refused.status_code, refused.json()["code"]) == (403, "run_not_allowed")
    allowed = await kindless_api.get("/t/run", headers=bearer(token))
    assert allowed.status_code == 200
    assert allowed.json() == {
        "sub": "user-operator",
        "role": "operator",
        "kind": "run",
        "taskId": "task-9",
        "agentId": "agent-9",
    }


async def test_missing_bearer_is_401(api):
    r = await api.get("/t/agents")
    assert r.status_code == 401
    assert r.json() == {"detail": "Please sign in again.", "code": "unauthorized"}


async def test_unknown_session_token_is_401(api):
    for token in ("nope", "a.b.c", "not.a.jwt"):
        r = await api.get("/t/agents", headers=bearer(token))
        assert (r.status_code, r.json()["code"]) == (401, "unauthorized"), token


async def test_session_principal_reaches_a_permitted_route(api, session_auth):
    r = await api.get("/t/agents", headers=session_auth("operator"))
    assert r.status_code == 200
    assert r.json()["kind"] == "session" and r.json()["sub"] == "user-operator"


async def test_operator_cannot_manage_users_but_admin_can(api, session_auth):
    denied = await api.get("/t/users", headers=session_auth("operator"))
    assert denied.status_code == 403
    assert denied.json() == {"detail": "You don't have access to this.", "code": "forbidden"}
    assert (await api.get("/t/users", headers=session_auth("admin"))).status_code == 200


async def test_must_change_password_blocks_everything_but_the_change_route(api):
    blocked = await api.get("/t/agents", headers=bearer(CHANGE_TOKEN))
    assert blocked.status_code == 403
    assert blocked.json() == {
        "detail": "Change your password first.",
        "code": "password_change_required",
    }
    assert (await api.get("/t/password", headers=bearer(CHANGE_TOKEN))).status_code == 200


async def test_run_principal_is_refused_unless_the_route_allows_runs(api):
    refused = await api.get("/t/agents", headers=bearer(run_token()))
    assert refused.status_code == 403
    assert refused.json() == {
        "detail": "Not available to background runs.",
        "code": "run_not_allowed",
    }
    allowed = await api.get("/t/run", headers=bearer(run_token()))
    assert allowed.status_code == 200 and allowed.json()["kind"] == "run"


async def test_run_token_that_is_forged_or_unknown_is_401(api):
    forged = run_token(secret="y" * 32)
    unknown_task = run_token(task_id="task-2")
    for token in (forged, unknown_task):
        assert (await api.get("/t/run", headers=bearer(token))).status_code == 401


async def test_session_and_legacy_bearers_pass_a_run_route_only_by_their_own_rules(
    api, test_settings
):
    assert (await api.get("/t/run", headers=bearer(session_token("operator")))).status_code == 200
    legacy = make_token(test_settings)
    assert (await api.get("/t/run", headers=bearer(legacy))).status_code == 403


async def test_legacy_jwt_still_reaches_plant_routes(client, test_settings):
    r = await client.get("/v1/assets", headers=bearer(make_token(test_settings)))
    assert r.status_code == 200


async def test_legacy_jwt_is_a_stream_principal_for_plant_routes_only(api, test_settings):
    legacy = bearer(make_token(test_settings, role="operator"))
    assert (await api.get("/t/plant", headers=legacy)).json()["kind"] == "stream"
    assert (await api.get("/t/agents", headers=legacy)).status_code == 403
    admin = bearer(make_token(test_settings, role="admin"))
    assert (await api.get("/t/users", headers=admin)).status_code == 403


async def test_legacy_member_is_read_as_operator(api, test_settings):
    r = await api.get("/t/plant", headers=bearer(make_token(test_settings, role="member")))
    assert r.status_code == 200 and r.json()["role"] == "operator"


async def test_expired_legacy_jwt_is_401(api, test_settings):
    expired = make_token(test_settings, now=1_700_000_000)
    assert (await api.get("/t/plant", headers=bearer(expired))).status_code == 401


async def test_session_and_run_principals_reach_plant_routes_by_permission(api, session_auth):
    assert (await api.get("/v1/assets", headers=session_auth("operator"))).status_code == 200
    run = await api.get("/v1/assets", headers=bearer(run_token()))
    assert (run.status_code, run.json()["code"]) == (403, "run_not_allowed")


async def test_the_default_principal_source_without_a_database_answers_unavailable(build_app):
    """Unit apps are built from injected stores, so there is no engine to look sessions up in."""
    app = build_app(principals=None)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        for token in ("a-session-token", run_token()):
            r = await c.get("/v1/assets", headers=bearer(token))
            assert (r.status_code, r.json()["code"]) == (503, "unavailable"), token

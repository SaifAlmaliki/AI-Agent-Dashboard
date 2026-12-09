import asyncio
from datetime import datetime
from uuid import uuid4

import pytest
from sqlalchemy import insert, text
from tests.helpers import assert_not_found_for_bad_ids

from rca.core.security import sign_run_token
from rca.db.app_tables import (
    agent_approvals,
    agent_browsers,
    agent_messages,
    agent_schedules,
    agent_tasks,
    agents,
    ai_usage,
    dashboards,
    widgets,
)

pytestmark = pytest.mark.integration

AGENT_FIELDS = {
    "id",
    "userId",
    "name",
    "avatar",
    "color",
    "instructions",
    "createdAt",
    "updatedAt",
}
NEW = {"name": "  Ada  ", "avatar": "owl", "color": "blue", "instructions": "  Be brief.  "}
NO_NAME = "Please give your agent a name."
NAME_TOO_LONG = "Name must be 40 characters or fewer."
INSTRUCTIONS_TOO_LONG = "Instructions must be 4000 characters or fewer."
GONE = "This agent no longer exists."
SECRET = "x" * 32


@pytest.fixture
async def user(make_user, login):
    account = await make_user()
    return account, await login(account)


async def seed(engine, owner: dict, **over) -> str:
    async with engine.begin() as conn:
        result = await conn.execute(
            insert(agents)
            .values(
                user_id=owner["id"],
                **{"name": "Seeded", "avatar": "bot", "color": "red", **over},
            )
            .returning(agents.c.id)
        )
        return str(result.scalar_one())


async def stored(engine, agent_id: str):
    async with engine.connect() as conn:
        return (
            (await conn.execute(text("SELECT * FROM agents WHERE id = :i"), {"i": agent_id}))
            .mappings()
            .first()
        )


async def count(engine, table: str, agent_id: str, column: str = "agent_id") -> int:
    async with engine.connect() as conn:
        return (
            await conn.execute(
                text(f"SELECT count(*) FROM {table} WHERE {column} = :i"), {"i": agent_id}
            )
        ).scalar_one()


def run_token(user_id: str, agent_id: str) -> dict[str, str]:
    token = sign_run_token(
        user_id=user_id, agent_id=agent_id, task_id="task-1", secret=SECRET, ttl_s=300
    )
    return {"Authorization": f"Bearer {token}"}


async def test_every_route_needs_a_signed_in_user(api_client):
    one = "/v1/agents/3f2b8c1e-0000-4000-8000-000000000000"
    for method, path, body in (
        ("GET", "/v1/agents", None),
        ("GET", one, None),
        ("POST", "/v1/agents", NEW),
        ("PATCH", one, {"name": "x"}),
        ("DELETE", one, None),
    ):
        r = await api_client.request(method, path, json=body)
        assert (r.status_code, r.json()["code"]) == (401, "unauthorized"), (method, path)


async def test_list_newest_first_and_owner_scoped(api_client, api_engine, user, make_user):
    me, headers = user
    other = await make_user()
    assert (await api_client.get("/v1/agents", headers=headers)).json() == []
    older = await seed(api_engine, me, name="Older")
    await seed(api_engine, other, name="Not mine")
    newer = await seed(api_engine, me, name="Newer")
    async with api_engine.begin() as conn:
        await conn.execute(
            text("UPDATE agents SET created_at = now() - interval '1 day' WHERE id = :i"),
            {"i": older},
        )

    r = await api_client.get("/v1/agents", headers=headers)
    assert r.status_code == 200
    listed = r.json()
    assert [a["id"] for a in listed] == [newer, older]
    assert all(set(a) == AGENT_FIELDS and a["userId"] == me["id"] for a in listed)
    assert listed[0]["instructions"] is None
    datetime.fromisoformat(listed[0]["createdAt"])
    datetime.fromisoformat(listed[0]["updatedAt"])


async def test_get_returns_one_of_mine(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed(api_engine, me, instructions="Be kind.")
    r = await api_client.get(f"/v1/agents/{agent_id}", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == AGENT_FIELDS
    assert (body["id"], body["instructions"]) == (agent_id, "Be kind.")


async def test_create_returns_the_agent_trimmed(api_client, api_engine, user):
    me, headers = user
    r = await api_client.post("/v1/agents", headers=headers, json=NEW)
    assert r.status_code == 201
    body = r.json()
    assert set(body) == AGENT_FIELDS
    assert (body["name"], body["avatar"], body["color"], body["instructions"]) == (
        "Ada",
        "owl",
        "blue",
        "Be brief.",
    )
    assert body["userId"] == me["id"]
    assert (await stored(api_engine, body["id"]))["user_id"] == me["id"]

    plain = await api_client.post(
        "/v1/agents", headers=headers, json={"name": "Bo", "avatar": "bot", "color": "red"}
    )
    assert plain.status_code == 201 and plain.json()["instructions"] is None
    blank = await api_client.post(
        "/v1/agents",
        headers=headers,
        json={"name": "Cy", "avatar": "bot", "color": "red", "instructions": "   "},
    )
    assert blank.status_code == 201 and blank.json()["instructions"] is None


async def test_create_update_validation_messages(api_client, api_engine, user):
    me, headers = user
    created = (await api_client.post("/v1/agents", headers=headers, json=NEW)).json()
    path = f"/v1/agents/{created['id']}"

    async def post(**over):
        return await api_client.post("/v1/agents", headers=headers, json={**NEW, **over})

    for blank in ("", "   ", "\t\n"):
        r = await post(name=blank)
        assert (r.status_code, r.json()) == (400, {"detail": NO_NAME, "code": "name_required"})
        r = await api_client.patch(path, headers=headers, json={"name": blank})
        assert (r.status_code, r.json()) == (400, {"detail": NO_NAME, "code": "name_required"})
    r = await post(name="x" * 41)
    assert (r.status_code, r.json()) == (400, {"detail": NAME_TOO_LONG, "code": "name_too_long"})
    r = await api_client.patch(path, headers=headers, json={"name": "x" * 41})
    assert (r.status_code, r.json()["detail"]) == (400, NAME_TOO_LONG)
    too_long = {"detail": INSTRUCTIONS_TOO_LONG, "code": "instructions_too_long"}
    r = await post(instructions="y" * 4001)
    assert (r.status_code, r.json()) == (400, too_long)
    r = await api_client.patch(path, headers=headers, json={"instructions": "y" * 4001})
    assert (r.status_code, r.json()) == (400, too_long)

    # the limits are on the trimmed text
    assert (await post(name=f"  {'x' * 40}  ")).status_code == 201
    assert (await post(instructions=f"  {'y' * 4000}  ")).status_code == 201
    row = await stored(api_engine, created["id"])
    assert (row["name"], row["instructions"]) == ("Ada", "Be brief.")  # refusals changed nothing


async def test_create_has_hard_caps_far_above_the_published_limits(api_client, user):
    _, headers = user

    async def post(**over):
        return await api_client.post("/v1/agents", headers=headers, json={**NEW, **over})

    assert (await post(name="x" * 1000)).json()["code"] == "name_too_long"
    assert (await post(name="x" * 1001)).status_code == 422
    assert (await post(instructions="y" * 100_000)).json()["code"] == "instructions_too_long"
    assert (await post(instructions="y" * 100_001)).status_code == 422
    assert (await api_client.get("/v1/agents", headers=headers)).json() == []


async def test_create_refuses_keys_that_are_not_keys(api_client, user):
    _, headers = user
    for field, value in (
        ("avatar", "Owl"),
        ("avatar", ""),
        ("color", "blue; drop"),
        ("color", None),
    ):
        r = await api_client.post("/v1/agents", headers=headers, json={**NEW, field: value})
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request"), (field, value)
    assert (await api_client.get("/v1/agents", headers=headers)).json() == []


async def test_update_changes_only_what_is_sent(api_client, api_engine, user):
    _, headers = user
    created = (await api_client.post("/v1/agents", headers=headers, json=NEW)).json()
    path = f"/v1/agents/{created['id']}"

    r = await api_client.patch(path, headers=headers, json={"name": "  Grace  "})
    assert r.status_code == 200 and set(r.json()) == AGENT_FIELDS
    assert (r.json()["name"], r.json()["avatar"], r.json()["instructions"]) == (
        "Grace",
        "owl",
        "Be brief.",
    )
    assert datetime.fromisoformat(r.json()["updatedAt"]) > datetime.fromisoformat(
        created["updatedAt"]
    )

    r = await api_client.patch(path, headers=headers, json={"avatar": "cat"})
    assert (r.json()["name"], r.json()["avatar"]) == ("Grace", "cat")
    r = await api_client.patch(path, headers=headers, json={"instructions": "  New text  "})
    assert r.json()["instructions"] == "New text"
    r = await api_client.patch(path, headers=headers, json={"instructions": ""})
    assert r.json()["instructions"] is None
    assert (await stored(api_engine, created["id"]))["instructions"] is None

    nothing = await api_client.patch(path, headers=headers, json={})
    assert nothing.status_code == 200 and nothing.json()["name"] == "Grace"
    refused = await api_client.patch(path, headers=headers, json={"avatar": "Cat!"})
    assert (refused.status_code, refused.json()["code"]) == (422, "invalid_request")
    assert (await stored(api_engine, created["id"]))["avatar"] == "cat"


async def seed_everything(engine, owner: dict, agent_id: str) -> None:
    """One row of everything that belongs to an agent, plus a usage row that must outlive it."""
    async with engine.begin() as conn:
        dashboard = (
            await conn.execute(
                insert(dashboards)
                .values(user_id=owner["id"], name="D", icon="bot", color="red", template="blank")
                .returning(dashboards.c.id)
            )
        ).scalar_one()
        widget = (
            await conn.execute(
                insert(widgets)
                .values(
                    user_id=owner["id"],
                    agent_id=agent_id,
                    dashboard_id=dashboard,
                    title="W",
                    data={},
                )
                .returning(widgets.c.id)
            )
        ).scalar_one()
        await conn.execute(
            insert(agent_schedules).values(
                user_id=owner["id"],
                agent_id=agent_id,
                title="S",
                brief="b",
                rule={"kind": "interval", "everyMinutes": 60},
                timezone="UTC",
                widget_id=widget,
            )
        )
        await conn.execute(
            insert(agent_tasks).values(
                user_id=owner["id"], agent_id=agent_id, title="T", prompt="p", source="chat"
            )
        )
        await conn.execute(
            insert(agent_messages).values(
                user_id=owner["id"], agent_id=agent_id, role="user", content="hi"
            )
        )
        await conn.execute(
            insert(agent_approvals).values(
                id="3f2b8c1e-0000-4000-8000-0000000000aa",
                user_id=owner["id"],
                agent_id=agent_id,
                decision="approved",
            )
        )
        await conn.execute(
            insert(ai_usage).values(
                user_id=owner["id"],
                agent_id=agent_id,
                run_id=uuid4(),
                source="chat",
                kind="agent",
                model="m",
            )
        )


async def test_delete_returns_browser_and_cascades(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed(api_engine, me)
    await seed_everything(api_engine, me, agent_id)
    async with api_engine.begin() as conn:
        await conn.execute(
            insert(agent_browsers).values(
                agent_id=agent_id, user_id=me["id"], context_id="ctx-1", session_id="sess-1"
            )
        )

    r = await api_client.delete(f"/v1/agents/{agent_id}", headers=headers)
    assert r.status_code == 200
    assert r.json() == {"browser": {"contextId": "ctx-1", "sessionId": "sess-1"}}

    assert await stored(api_engine, agent_id) is None
    for table in (
        "agent_browsers",
        "agent_messages",
        "agent_approvals",
        "agent_schedules",
        "agent_tasks",
        "widgets",
    ):
        assert await count(api_engine, table, agent_id) == 0, table
    assert await count(api_engine, "ai_usage", agent_id) == 1  # the usage report still counts it

    again = await api_client.delete(f"/v1/agents/{agent_id}", headers=headers)
    assert (again.status_code, again.json()) == (404, {"detail": GONE, "code": "not_found"})


async def test_delete_without_a_browser_reports_none(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed(api_engine, me)
    r = await api_client.delete(f"/v1/agents/{agent_id}", headers=headers)
    assert (r.status_code, r.json()) == (200, {"browser": None})

    with_context = await seed(api_engine, me)
    async with api_engine.begin() as conn:
        await conn.execute(
            insert(agent_browsers).values(agent_id=with_context, user_id=me["id"], context_id="c2")
        )
    r = await api_client.delete(f"/v1/agents/{with_context}", headers=headers)
    assert r.json() == {"browser": {"contextId": "c2", "sessionId": None}}


async def test_two_deletes_at_once_hand_the_browser_to_exactly_one(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed(api_engine, me)
    async with api_engine.begin() as conn:
        await conn.execute(
            insert(agent_browsers).values(agent_id=agent_id, user_id=me["id"], context_id="c3")
        )
    first, second = await asyncio.gather(
        api_client.delete(f"/v1/agents/{agent_id}", headers=headers),
        api_client.delete(f"/v1/agents/{agent_id}", headers=headers),
    )
    assert sorted([first.status_code, second.status_code]) == [200, 404]
    winner = first if first.status_code == 200 else second
    assert winner.json() == {"browser": {"contextId": "c3", "sessionId": None}}


async def test_run_token_reads_only_its_agent(api_client, api_engine, user):
    me, _ = user
    mine = await seed(api_engine, me, name="Mine")
    sibling = await seed(api_engine, me, name="Sibling")

    own = await api_client.get(f"/v1/agents/{mine}", headers=run_token(me["id"], mine))
    assert own.status_code == 200 and own.json()["name"] == "Mine"
    other = await api_client.get(f"/v1/agents/{sibling}", headers=run_token(me["id"], mine))
    assert (other.status_code, other.json()["code"]) == (404, "not_found")

    # a run can read its agent and nothing else
    headers = run_token(me["id"], mine)
    for method, path, body in (
        ("GET", "/v1/agents", None),
        ("POST", "/v1/agents", NEW),
        ("PATCH", f"/v1/agents/{mine}", {"name": "x"}),
        ("DELETE", f"/v1/agents/{mine}", None),
    ):
        r = await api_client.request(method, path, headers=headers, json=body)
        assert (r.status_code, r.json()["code"]) == (403, "run_not_allowed"), (method, path)


async def test_malformed_and_foreign_ids_are_404(api_client, api_engine, user, make_user):
    _, headers = user
    other = await make_user()
    foreign = await seed(api_engine, other, name="Theirs", instructions="Secret")
    path = "/v1/agents/{id}"
    await assert_not_found_for_bad_ids(api_client, "GET", path, headers, foreign)
    await assert_not_found_for_bad_ids(
        api_client, "PATCH", path, headers, foreign, json={"name": "Taken"}
    )
    await assert_not_found_for_bad_ids(api_client, "DELETE", path, headers, foreign)
    r = await api_client.get(f"/v1/agents/{foreign}", headers=headers)
    assert r.json() == {"detail": GONE, "code": "not_found"}
    row = await stored(api_engine, foreign)
    assert (row["name"], row["instructions"]) == ("Theirs", "Secret")  # nothing of theirs changed
    unknown = "3f2b8c1e-0000-4000-8000-000000000000"
    assert (await api_client.get(f"/v1/agents/{unknown}", headers=headers)).status_code == 404

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import insert, text
from tests.helpers import assert_not_found_for_bad_ids

from rca.core.security import sign_run_token
from rca.db.app_tables import agent_browsers, agents
from rca.domains.browsers import service

pytestmark = pytest.mark.integration

SECRET = "x" * 32
BUSY = "This agent's browser is being used by another task. Try again when it finishes."
IN_USE = "The browser is in use. Try again when it finishes."
GONE = "This agent no longer exists."
SOON = timedelta(minutes=5)


@pytest.fixture
async def user(make_user, login):
    account = await make_user()
    return account, await login(account)


async def seed_agent(engine, owner: dict, name: str = "Seeded") -> str:
    async with engine.begin() as conn:
        result = await conn.execute(
            insert(agents)
            .values(user_id=owner["id"], name=name, avatar="bot", color="red")
            .returning(agents.c.id)
        )
        return str(result.scalar_one())


async def seed_browser(engine, owner: dict, agent_id: str, **over) -> None:
    row = {"agent_id": agent_id, "user_id": owner["id"], "context_id": "ctx-1", **over}
    async with engine.begin() as conn:
        await conn.execute(insert(agent_browsers).values(row))


async def stored(engine, agent_id: str):
    async with engine.connect() as conn:
        result = await conn.execute(
            agent_browsers.select().where(agent_browsers.c.agent_id == agent_id)
        )
        return result.first()


async def expire_lease(engine, agent_id: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE agent_browsers SET lease_expires_at = now() - interval '1 minute' "
                "WHERE agent_id = :a"
            ),
            {"a": agent_id},
        )


def run_token(user_id: str, agent_id: str) -> dict[str, str]:
    token = sign_run_token(
        user_id=user_id, agent_id=agent_id, task_id="task-1", secret=SECRET, ttl_s=300
    )
    return {"Authorization": f"Bearer {token}"}


def url(agent_id: str, tail: str = "") -> str:
    return f"/v1/agents/{agent_id}/browser{tail}"


async def lease(client, headers, agent_id: str, held: str | None = None, kind: str = "agent"):
    return await client.post(
        url(agent_id, "/lease"), headers=headers, json={"kind": kind, "held": held}
    )


async def confirm(client, headers, agent_id: str, session_id: str = "bb-1", seconds: int = 600):
    return await client.put(
        url(agent_id, "/lease"),
        headers=headers,
        json={
            "sessionId": session_id,
            "liveViewUrl": f"https://live.example/{session_id}",
            "timeoutSeconds": seconds,
        },
    )


def seconds_from_now(moment: datetime) -> float:
    return (moment - datetime.now(UTC)).total_seconds()


async def test_every_route_needs_a_signed_in_user(api_client):
    one = url("3f2b8c1e-0000-4000-8000-000000000000")
    for method, path, body in (
        ("GET", one, None),
        ("POST", one, {"contextId": "c"}),
        ("DELETE", one, None),
        ("POST", f"{one}/lease", {"kind": "agent", "held": None}),
        ("PUT", f"{one}/lease", {"sessionId": "s", "liveViewUrl": "u", "timeoutSeconds": 60}),
        ("POST", f"{one}/lease/abort", None),
        ("POST", f"{one}/lease/release", {"sessionId": "s"}),
        ("POST", f"{one}/current-url", {"sessionId": "s", "url": "u"}),
        ("POST", f"{one}/hosts", {"host": "example.com"}),
    ):
        r = await api_client.request(method, path, json=body)
        assert (r.status_code, r.json()["code"]) == (401, "unauthorized"), (method, path)


async def test_an_agent_without_a_browser_has_an_empty_state(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    r = await api_client.get(url(agent_id), headers=headers)
    assert r.status_code == 200
    assert r.json() == {
        "contextId": None,
        "signedInHosts": [],
        "sessionId": None,
        "sessionKind": None,
        "liveViewUrl": None,
        "currentUrl": None,
        "leaseExpiresAt": None,
        "lastSessionEndedAt": None,
        "open": False,
    }


async def test_state_shows_the_row_and_whether_a_session_is_open(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    ended = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
    expires = datetime.now(UTC) + SOON
    await seed_browser(
        api_engine,
        me,
        agent_id,
        signed_in_hosts=["example.com", "bank.test"],
        session_id="bb-1",
        session_kind="login",
        live_view_url="https://live.example/bb-1",
        current_url="https://example.com/a",
        lease_expires_at=expires,
        last_session_ended_at=ended,
    )
    state = (await api_client.get(url(agent_id), headers=headers)).json()
    assert state["contextId"] == "ctx-1"
    assert state["signedInHosts"] == ["example.com", "bank.test"]
    assert (state["sessionId"], state["sessionKind"]) == ("bb-1", "login")
    assert (state["liveViewUrl"], state["currentUrl"]) == (
        "https://live.example/bb-1",
        "https://example.com/a",
    )
    assert datetime.fromisoformat(state["leaseExpiresAt"]) == expires
    assert datetime.fromisoformat(state["lastSessionEndedAt"]) == ended
    assert state["open"] is True


@pytest.mark.parametrize(
    ("session_id", "lease_in", "is_open"),
    [
        ("bb-1", SOON, True),
        ("bb-1", -SOON, False),
        ("bb-1", None, False),
        ("starting", SOON, False),
        (None, None, False),
    ],
)
async def test_open_needs_a_real_session_and_a_live_lease(
    api_client, api_engine, user, session_id, lease_in, is_open
):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    expires = None if lease_in is None else datetime.now(UTC) + lease_in
    await seed_browser(api_engine, me, agent_id, session_id=session_id, lease_expires_at=expires)
    state = (await api_client.get(url(agent_id), headers=headers)).json()
    assert state["open"] is is_open


async def test_create_row_once(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)

    async def create(context_id: str):
        return await api_client.post(url(agent_id), headers=headers, json={"contextId": context_id})

    first, second = await asyncio.gather(create("ctx-a"), create("ctx-b"))
    assert first.status_code == second.status_code == 200
    assert sorted([first.json()["created"], second.json()["created"]]) == [False, True]
    winner = first if first.json()["created"] else second
    loser = second if winner is first else first
    assert winner.json()["state"]["contextId"] == loser.json()["state"]["contextId"]
    row = await stored(api_engine, agent_id)
    assert row.context_id == winner.json()["state"]["contextId"] and row.user_id == me["id"]
    assert row.signed_in_hosts == [] and row.session_id is None

    again = await create("ctx-c")
    assert again.json()["created"] is False
    assert again.json()["state"]["contextId"] == row.context_id


async def test_creating_a_row_for_an_agent_deleted_meanwhile_is_404(
    api_client, api_engine, user, monkeypatch
):
    """The agent exists when the path is checked and is gone when the row is inserted: the
    foreign key refuses it, which is the same 404 as any missing agent, not a 500."""
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    real = service.owned_agent

    async def checked_then_deleted(conn, principal, id_):
        row = await real(conn, principal, id_)
        async with api_engine.begin() as other:
            await other.execute(agents.delete().where(agents.c.id == row.id))
        return row

    monkeypatch.setattr(service, "owned_agent", checked_then_deleted)
    r = await api_client.post(url(agent_id), headers=headers, json={"contextId": "ctx-a"})
    assert (r.status_code, r.json()) == (404, {"detail": GONE, "code": "not_found"})
    assert await stored(api_engine, agent_id) is None


async def test_lease_cas_one_winner(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    await seed_browser(api_engine, me, agent_id)

    first, second = await asyncio.gather(
        lease(api_client, headers, agent_id), lease(api_client, headers, agent_id)
    )
    assert sorted([first.status_code, second.status_code]) == [204, 409]
    loser = first if first.status_code == 409 else second
    assert loser.json() == {"detail": BUSY, "code": "browser_busy"}

    row = await stored(api_engine, agent_id)
    assert (row.session_id, row.session_kind) == ("starting", "agent")
    assert 55 < seconds_from_now(row.lease_expires_at) <= 60


async def test_lease_cas_one_winner_over_a_held_session(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    await seed_browser(
        api_engine,
        me,
        agent_id,
        session_id="bb-old",
        session_kind="agent",
        live_view_url="https://live.example/old",
        current_url="https://example.com",
        lease_expires_at=datetime.now(UTC) - SOON,
    )

    stale = await lease(api_client, headers, agent_id, held="bb-other")
    assert (stale.status_code, stale.json()["code"]) == (409, "browser_busy")
    assert (await stored(api_engine, agent_id)).session_id == "bb-old"

    first, second = await asyncio.gather(
        lease(api_client, headers, agent_id, held="bb-old", kind="login"),
        lease(api_client, headers, agent_id, held="bb-old", kind="login"),
    )
    assert sorted([first.status_code, second.status_code]) == [204, 409]
    row = await stored(api_engine, agent_id)
    assert (row.session_id, row.session_kind) == ("starting", "login")
    assert (row.live_view_url, row.current_url) == (None, None)


async def test_lease_without_a_row_is_busy_not_a_crash(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    r = await lease(api_client, headers, agent_id)
    assert (r.status_code, r.json()["code"]) == (409, "browser_busy")


async def test_confirm_abort_release(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    await seed_browser(api_engine, me, agent_id)

    # nothing is starting yet, so there is nothing to confirm
    nothing = await confirm(api_client, headers, agent_id)
    assert (nothing.status_code, nothing.json()) == (409, {"detail": BUSY, "code": "lease_lost"})
    assert (await stored(api_engine, agent_id)).session_id is None

    await lease(api_client, headers, agent_id)
    assert (await confirm(api_client, headers, agent_id, "bb-1", 600)).status_code == 204
    row = await stored(api_engine, agent_id)
    assert (row.session_id, row.live_view_url) == ("bb-1", "https://live.example/bb-1")
    assert 595 < seconds_from_now(row.lease_expires_at) <= 600
    state = (await api_client.get(url(agent_id), headers=headers)).json()
    assert state["open"] is True

    # abort only clears a session that is still starting
    r = await api_client.post(url(agent_id, "/lease/abort"), headers=headers)
    assert (r.status_code, r.content) == (204, b"")
    assert (await stored(api_engine, agent_id)).session_id == "bb-1"

    # release needs the session's own id
    wrong = await api_client.post(
        url(agent_id, "/lease/release"), headers=headers, json={"sessionId": "bb-2"}
    )
    assert wrong.status_code == 204 and (await stored(api_engine, agent_id)).session_id == "bb-1"
    await api_client.post(
        url(agent_id, "/current-url"),
        headers=headers,
        json={"sessionId": "bb-1", "url": "https://example.com/page"},
    )
    assert (await stored(api_engine, agent_id)).current_url == "https://example.com/page"

    released = await api_client.post(
        url(agent_id, "/lease/release"), headers=headers, json={"sessionId": "bb-1"}
    )
    assert (released.status_code, released.content) == (204, b"")
    row = await stored(api_engine, agent_id)
    assert (row.session_id, row.session_kind, row.live_view_url, row.current_url) == (
        None,
        None,
        None,
        None,
    )
    assert row.lease_expires_at is None
    assert abs(seconds_from_now(row.last_session_ended_at)) < 60
    assert row.context_id == "ctx-1"  # the login context outlives every session

    await lease(api_client, headers, agent_id)
    aborted = await api_client.post(url(agent_id, "/lease/abort"), headers=headers)
    assert aborted.status_code == 204
    row = await stored(api_engine, agent_id)
    assert (row.session_id, row.session_kind, row.lease_expires_at) == (None, None, None)


async def test_confirm_after_the_lease_was_lost_is_409_and_changes_nothing(
    api_client, api_engine, user
):
    """The first run's 60-s lease ran out and a second run took the browser and opened its own
    session: the first run's late confirm must not overwrite it."""
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    await seed_browser(api_engine, me, agent_id)
    assert (await lease(api_client, headers, agent_id)).status_code == 204
    await expire_lease(api_engine, agent_id)
    assert (await lease(api_client, headers, agent_id, held="starting")).status_code == 204
    assert (await confirm(api_client, headers, agent_id, "bb-second", 600)).status_code == 204

    late = await confirm(api_client, headers, agent_id, "bb-first", 600)
    assert (late.status_code, late.json()) == (409, {"detail": BUSY, "code": "lease_lost"})
    row = await stored(api_engine, agent_id)
    assert (row.session_id, row.live_view_url) == ("bb-second", "https://live.example/bb-second")

    after_release = await api_client.post(
        url(agent_id, "/lease/release"), headers=headers, json={"sessionId": "bb-second"}
    )
    assert after_release.status_code == 204
    assert (await confirm(api_client, headers, agent_id, "bb-first")).status_code == 409


async def test_current_url_is_saved_only_for_the_open_session(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    await seed_browser(
        api_engine,
        me,
        agent_id,
        session_id="bb-1",
        session_kind="agent",
        lease_expires_at=datetime.now(UTC) + SOON,
    )
    other = await api_client.post(
        url(agent_id, "/current-url"),
        headers=headers,
        json={"sessionId": "bb-0", "url": "https://stale.example"},
    )
    assert other.status_code == 204 and (await stored(api_engine, agent_id)).current_url is None
    current = await api_client.post(
        url(agent_id, "/current-url"),
        headers=headers,
        json={"sessionId": "bb-1", "url": "https://example.com/x"},
    )
    assert (current.status_code, current.content) == (204, b"")
    assert (await stored(api_engine, agent_id)).current_url == "https://example.com/x"


async def test_hosts_are_not_duplicated(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    await seed_browser(api_engine, me, agent_id, signed_in_hosts=["bank.test"])

    async def add(host: str):
        return await api_client.post(url(agent_id, "/hosts"), headers=headers, json={"host": host})

    results = await asyncio.gather(*(add("example.com") for _ in range(6)), add("bank.test"))
    assert [r.status_code for r in results] == [204] * 7
    assert (await stored(api_engine, agent_id)).signed_in_hosts == ["bank.test", "example.com"]
    assert (await add("other.test")).status_code == 204
    state = (await api_client.get(url(agent_id), headers=headers)).json()
    assert state["signedInHosts"] == ["bank.test", "example.com", "other.test"]


async def test_adding_a_host_to_an_agent_without_a_browser_changes_nothing(
    api_client, api_engine, user
):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    r = await api_client.post(url(agent_id, "/hosts"), headers=headers, json={"host": "a.test"})
    assert r.status_code == 204 and await stored(api_engine, agent_id) is None


async def test_sign_out_refused_while_leased_and_allowed_after_expiry(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    await seed_browser(
        api_engine,
        me,
        agent_id,
        session_id="bb-1",
        session_kind="agent",
        lease_expires_at=datetime.now(UTC) + SOON,
    )

    refused = await api_client.delete(url(agent_id), headers=headers)
    assert (refused.status_code, refused.json()) == (
        409,
        {"detail": IN_USE, "code": "browser_in_use"},
    )
    assert await stored(api_engine, agent_id) is not None

    await expire_lease(api_engine, agent_id)
    allowed = await api_client.delete(url(agent_id), headers=headers)
    assert (allowed.status_code, allowed.json()) == (200, {"contextId": "ctx-1"})
    assert await stored(api_engine, agent_id) is None

    again = await api_client.delete(url(agent_id), headers=headers)
    assert (again.status_code, again.json()) == (200, {"contextId": None})


async def test_sign_out_without_a_session_removes_the_row(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    await seed_browser(api_engine, me, agent_id, signed_in_hosts=["example.com"])
    r = await api_client.delete(url(agent_id), headers=headers)
    assert (r.status_code, r.json()) == (200, {"contextId": "ctx-1"})
    assert await stored(api_engine, agent_id) is None


async def test_a_starting_lease_blocks_sign_out_until_it_expires(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    await seed_browser(api_engine, me, agent_id)
    await lease(api_client, headers, agent_id)
    assert (await api_client.delete(url(agent_id), headers=headers)).status_code == 409
    await expire_lease(api_engine, agent_id)
    assert (await api_client.delete(url(agent_id), headers=headers)).status_code == 200


async def test_a_users_browser_is_theirs_alone(api_client, api_engine, user, make_user, login):
    me, headers = user
    other = await make_user()
    theirs = await seed_agent(api_engine, other)
    await seed_browser(api_engine, other, theirs, signed_in_hosts=["secret.test"])

    for method, tail, body in (
        ("GET", "", None),
        ("POST", "/hosts", {"host": "mine.test"}),
        ("DELETE", "", None),
    ):
        r = await api_client.request(method, url(theirs, tail), headers=headers, json=body)
        assert (r.status_code, r.json()) == (404, {"detail": GONE, "code": "not_found"})
    row = await stored(api_engine, theirs)
    assert row.signed_in_hosts == ["secret.test"] and row.user_id == other["id"]
    assert (await api_client.get(url(theirs), headers=await login(other))).status_code == 200


async def test_run_token_only_its_agent(api_client, api_engine, user):
    me, _ = user
    mine = await seed_agent(api_engine, me, "Mine")
    sibling = await seed_agent(api_engine, me, "Sibling")
    await seed_browser(api_engine, me, sibling, signed_in_hosts=["sibling.test"])
    headers = run_token(me["id"], mine)

    created = await api_client.post(url(mine), headers=headers, json={"contextId": "ctx-run"})
    assert (created.status_code, created.json()["created"]) == (200, True)
    assert (await lease(api_client, headers, mine)).status_code == 204
    assert (await confirm(api_client, headers, mine, "bb-run", 120)).status_code == 204
    state = (await api_client.get(url(mine), headers=headers)).json()
    assert (state["sessionId"], state["open"]) == ("bb-run", True)
    saved = await api_client.post(
        url(mine, "/current-url"),
        headers=headers,
        json={"sessionId": "bb-run", "url": "https://a.b"},
    )
    assert saved.status_code == 204
    host = await api_client.post(url(mine, "/hosts"), headers=headers, json={"host": "a.b"})
    assert host.status_code == 204
    release = await api_client.post(
        url(mine, "/lease/release"), headers=headers, json={"sessionId": "bb-run"}
    )
    assert release.status_code == 204

    for method, tail, body in (
        ("GET", "", None),
        ("POST", "", {"contextId": "c"}),
        ("POST", "/lease", {"kind": "agent", "held": None}),
        ("PUT", "/lease", {"sessionId": "s", "liveViewUrl": "u", "timeoutSeconds": 60}),
        ("POST", "/lease/abort", None),
        ("POST", "/lease/release", {"sessionId": "s"}),
        ("POST", "/current-url", {"sessionId": "s", "url": "u"}),
        ("POST", "/hosts", {"host": "x.test"}),
    ):
        r = await api_client.request(method, url(sibling, tail), headers=headers, json=body)
        assert (r.status_code, r.json()) == (404, {"detail": GONE, "code": "not_found"}), (
            method,
            tail,
        )
    assert (await stored(api_engine, sibling)).signed_in_hosts == ["sibling.test"]

    out = await api_client.delete(url(mine), headers=headers)
    assert (out.status_code, out.json()["code"]) == (403, "run_not_allowed")
    assert await stored(api_engine, mine) is not None


async def test_malformed_and_foreign_ids_are_404(api_client, api_engine, user, make_user):
    me, headers = user
    other = await make_user()
    foreign = await seed_agent(api_engine, other)
    await seed_browser(api_engine, other, foreign)
    for method, tail, body in (
        ("GET", "", None),
        ("POST", "", {"contextId": "c"}),
        ("DELETE", "", None),
        ("POST", "/lease", {"kind": "agent", "held": None}),
        ("PUT", "/lease", {"sessionId": "s", "liveViewUrl": "u", "timeoutSeconds": 60}),
        ("POST", "/lease/abort", None),
        ("POST", "/lease/release", {"sessionId": "s"}),
        ("POST", "/current-url", {"sessionId": "s", "url": "u"}),
        ("POST", "/hosts", {"host": "x.test"}),
    ):
        await assert_not_found_for_bad_ids(
            api_client, method, "/v1/agents/{id}/browser" + tail, headers, foreign, json=body
        )
    row = await stored(api_engine, foreign)
    assert (row.session_id, row.signed_in_hosts, row.user_id) == (None, [], other["id"])


@pytest.mark.parametrize(
    ("method", "tail", "body"),
    [
        ("POST", "", {}),
        ("POST", "", {"contextId": ""}),
        ("POST", "/lease", {"kind": "other", "held": None}),
        ("POST", "/lease", {"held": None}),
        ("PUT", "/lease", {"sessionId": "s", "liveViewUrl": "u", "timeoutSeconds": 0}),
        ("PUT", "/lease", {"sessionId": "s", "liveViewUrl": "u"}),
        ("POST", "/lease/release", {}),
        ("POST", "/current-url", {"sessionId": "s"}),
        ("POST", "/hosts", {"host": ""}),
    ],
)
async def test_a_bad_body_is_422(api_client, api_engine, user, method, tail, body):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    r = await api_client.request(method, url(agent_id, tail), headers=headers, json=body)
    assert (r.status_code, r.json()["code"]) == (422, "invalid_request")

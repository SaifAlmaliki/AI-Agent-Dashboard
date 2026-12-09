from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import insert, text

from rca.core.security import sign_run_token
from rca.db.app_tables import (
    agent_messages,
    agent_schedules,
    agent_tasks,
    agents,
    ai_usage,
    widgets,
)
from rca.domains.usage import service

pytestmark = pytest.mark.integration

SECRET = "x" * 32
NOW = datetime(2026, 12, 9, 15, 30, tzinfo=UTC)
DELETED = "Deleted agent"
NO_ACCESS = "You don't have access to this."
GONE = "This agent no longer exists."
INT_MAX = 2**31 - 1
REPORT = "/v1/usage/report"


@pytest.fixture
async def user(make_user, login):
    account = await make_user()
    return account, await login(account)


@pytest.fixture
async def admin(make_user, login):
    account = await make_user(role="admin")
    return account, await login(account)


class Clock:
    now = NOW


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """The report's "now" is fixed, so no test depends on the wall clock crossing midnight."""
    frozen = Clock()
    monkeypatch.setattr(service, "utc_now", lambda: frozen.now)
    return frozen


def midnight(days_ago: int = 0) -> datetime:
    """Midnight UTC, `days_ago` days back from the frozen now: the day buckets start here."""
    today = NOW.replace(hour=0, minute=0, second=0, microsecond=0)
    return today - timedelta(days=days_ago)


def date_of(moment: datetime) -> str:
    return moment.date().isoformat()


async def seed_agent(engine, owner: dict, name: str = "Ada") -> str:
    async with engine.begin() as conn:
        result = await conn.execute(
            insert(agents)
            .values(user_id=owner["id"], name=name, avatar="bot", color="red")
            .returning(agents.c.id)
        )
        return str(result.scalar_one())


async def seed_usage(engine, owner: dict, at: datetime, **over) -> None:
    row = {
        "user_id": owner["id"],
        "agent_id": None,
        "run_id": uuid4(),
        "source": "chat",
        "kind": "agent",
        "model": "m-1",
        "requests": 1,
        "input_tokens": 0,
        "output_tokens": 0,
        "cached_tokens": 0,
        "reasoning_tokens": 0,
        "created_at": at,
        **over,
    }
    async with engine.begin() as conn:
        await conn.execute(insert(ai_usage).values(row))


async def stored_usage(engine, user_id: str) -> list[dict]:
    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT * FROM ai_usage WHERE user_id = :u ORDER BY id"), {"u": user_id}
        )
        return [dict(row) for row in result.mappings()]


def run_token(user_id: str, agent_id: str) -> dict[str, str]:
    token = sign_run_token(
        user_id=user_id, agent_id=agent_id, task_id="task-1", secret=SECRET, ttl_s=300
    )
    return {"Authorization": f"Bearer {token}"}


def entry(**over) -> dict:
    return {
        "kind": "agent",
        "model": "m-1",
        "requests": 2,
        "inputTokens": 100,
        "outputTokens": 40,
        "cachedTokens": 10,
        "reasoningTokens": 5,
        **over,
    }


def recording(agent_id: str, entries: list[dict], **over) -> dict:
    return {
        "runId": str(uuid4()),
        "agentId": agent_id,
        "source": "chat",
        "entries": entries,
        **over,
    }


async def test_every_route_needs_a_signed_in_user(api_client):
    for method, path, body in (
        ("POST", "/v1/usage", recording(str(uuid4()), [])),
        ("GET", REPORT, None),
    ):
        r = await api_client.request(method, path, json=body)
        assert (r.status_code, r.json()["code"]) == (401, "unauthorized"), (method, path)


async def test_report_totals_daily_and_breakdowns(api_client, api_engine, user, make_user):
    me, headers = user
    other = await make_user()
    ada = await seed_agent(api_engine, me, "Ada")
    bo = await seed_agent(api_engine, me, "Bo")
    run_a, run_b = uuid4(), uuid4()
    day0, day1, day2 = midnight(2), midnight(1), midnight(0)
    # one row at 23:59 UTC two days ago, one just after midnight yesterday, one today
    await seed_usage(
        api_engine,
        me,
        day0 + timedelta(hours=23, minutes=59),
        agent_id=ada,
        run_id=run_a,
        model="m-1",
        requests=2,
        input_tokens=100,
        output_tokens=50,
        cached_tokens=20,
        reasoning_tokens=7,
    )
    await seed_usage(
        api_engine,
        me,
        day1 + timedelta(seconds=1),
        agent_id=ada,
        run_id=run_a,
        kind="browser",
        model="m-2",
        requests=3,
        input_tokens=30,
        output_tokens=10,
        cached_tokens=5,
        reasoning_tokens=1,
    )
    await seed_usage(
        api_engine,
        me,
        day2 + timedelta(minutes=1),
        agent_id=bo,
        run_id=run_b,
        source="schedule",
        kind="web_search",
        model="m-1",
        requests=1,
        input_tokens=500,
        output_tokens=100,
    )
    await seed_usage(api_engine, me, midnight(8), agent_id=ada, input_tokens=9999)  # out of 7 days
    await seed_usage(api_engine, other, day2, input_tokens=7777, output_tokens=1)  # someone else's

    r = await api_client.get(REPORT, params={"days": 7}, headers=headers)
    assert r.status_code == 200
    report = r.json()

    assert report["days"] == 7
    assert report["from"] == date_of(midnight(6))
    assert report["totals"] == {
        "inputTokens": 630,
        "outputTokens": 160,
        "totalTokens": 790,
        "cachedTokens": 25,
        "reasoningTokens": 8,
        "requests": 6,
        "runs": 2,
    }
    assert [d["date"] for d in report["daily"]] == [date_of(midnight(n)) for n in range(6, -1, -1)]
    assert {d["date"]: d["tokens"] for d in report["daily"]} == {
        **{date_of(midnight(n)): 0 for n in range(6, -1, -1)},
        date_of(day0): 150,  # 23:59 UTC stays on its own UTC day
        date_of(day1): 40,
        date_of(day2): 600,
    }
    assert len(report["daily"]) == 7
    assert report["byAgent"] == [
        {"agentId": bo, "name": "Bo", "totalTokens": 600, "runs": 1},
        {"agentId": ada, "name": "Ada", "totalTokens": 190, "runs": 1},
    ]
    assert report["byModel"] == [
        {
            "model": "m-1",
            "inputTokens": 600,
            "outputTokens": 150,
            "totalTokens": 750,
            "requests": 3,
        },
        {"model": "m-2", "inputTokens": 30, "outputTokens": 10, "totalTokens": 40, "requests": 3},
    ]
    assert report["bySource"] == [
        {"source": "schedule", "totalTokens": 600, "runs": 1},
        {"source": "chat", "totalTokens": 190, "runs": 1},
    ]
    assert report["byKind"] == [
        {"kind": "web_search", "totalTokens": 600, "requests": 1},
        {"kind": "agent", "totalTokens": 150, "requests": 2},
        {"kind": "browser", "totalTokens": 40, "requests": 3},
    ]

    wide = (await api_client.get(REPORT, params={"days": 90}, headers=headers)).json()
    assert len(wide["daily"]) == 90 and wide["from"] == date_of(midnight(89))
    assert wide["totals"]["inputTokens"] == 630 + 9999


async def test_empty_report_is_all_zeros_with_a_gap_free_range(api_client, user):
    _, headers = user
    report = (await api_client.get(REPORT, params={"days": 30}, headers=headers)).json()
    assert report["totals"] == {
        "inputTokens": 0,
        "outputTokens": 0,
        "totalTokens": 0,
        "cachedTokens": 0,
        "reasoningTokens": 0,
        "requests": 0,
        "runs": 0,
    }
    assert len(report["daily"]) == 30 and all(d["tokens"] == 0 for d in report["daily"])
    assert report["byAgent"] == report["byModel"] == report["bySource"] == report["byKind"] == []
    assert report["activity"] == {
        "messagesSent": 0,
        "backgroundRuns": 0,
        "failedRuns": 0,
        "agents": 0,
        "activeWidgets": 0,
        "activeSchedules": 0,
    }


@pytest.mark.parametrize("days", [None, "", "abc", "5", "0", "-7", "365", "7.5"])
async def test_an_unknown_range_is_30_days(api_client, user, days):
    _, headers = user
    params = {} if days is None else {"days": days}
    report = (await api_client.get(REPORT, params=params, headers=headers)).json()
    assert report["days"] == 30 and len(report["daily"]) == 30


@pytest.mark.parametrize("days", [7, 30, 90])
async def test_the_three_ranges(api_client, user, days):
    _, headers = user
    report = (await api_client.get(REPORT, params={"days": days}, headers=headers)).json()
    assert report["days"] == days and len(report["daily"]) == days


async def test_deleted_agent_name(api_client, api_engine, user):
    me, headers = user
    ada = await seed_agent(api_engine, me, "Ada")
    doomed = await seed_agent(api_engine, me, "Doomed")
    await seed_usage(api_engine, me, midnight(0), agent_id=ada, input_tokens=10)
    await seed_usage(api_engine, me, midnight(0), agent_id=None, input_tokens=20)

    # the real sequence: an agent runs and records usage, then it is deleted
    recorded = await api_client.post(
        "/v1/usage",
        headers=headers,
        json=recording(doomed, [entry(inputTokens=25, outputTokens=5)]),
    )
    assert recorded.status_code == 204
    named = await api_client.get(REPORT, headers=headers)
    assert [a["name"] for a in named.json()["byAgent"]] == ["Doomed", DELETED, "Ada"]
    assert (await api_client.delete(f"/v1/agents/{doomed}", headers=headers)).status_code == 200

    report = (await api_client.get(REPORT, headers=headers)).json()
    assert report["byAgent"] == [
        {"agentId": doomed, "name": DELETED, "totalTokens": 30, "runs": 1},
        {"agentId": None, "name": DELETED, "totalTokens": 20, "runs": 1},
        {"agentId": ada, "name": "Ada", "totalTokens": 10, "runs": 1},
    ]


async def test_another_users_agent_name_is_never_shown(api_client, api_engine, user, make_user):
    me, headers = user
    other = await make_user()
    theirs = await seed_agent(api_engine, other, "Secret name")
    await seed_usage(api_engine, me, midnight(0), agent_id=theirs, input_tokens=10)

    report = (await api_client.get(REPORT, headers=headers)).json()
    assert report["byAgent"] == [{"agentId": theirs, "name": DELETED, "totalTokens": 10, "runs": 1}]


async def test_activity_counts(api_client, api_engine, user, make_user):
    me, headers = user
    other = await make_user()
    ada = await seed_agent(api_engine, me, "Ada")
    await seed_agent(api_engine, me, "Bo")
    theirs = await seed_agent(api_engine, other, "Theirs")
    old = midnight(40)
    async with api_engine.begin() as conn:
        for owner, agent, role, at in (
            (me, ada, "user", midnight(0)),
            (me, ada, "user", midnight(3)),
            (me, ada, "agent", midnight(0)),  # the agent's own replies aren't "sent"
            (me, ada, "user", old),
            (other, theirs, "user", midnight(0)),
        ):
            await conn.execute(
                insert(agent_messages).values(
                    user_id=owner["id"], agent_id=agent, role=role, content="hi", created_at=at
                )
            )
        for owner, agent, status, at in (
            (me, ada, "succeeded", midnight(0)),
            (me, ada, "failed", midnight(2)),
            (me, ada, "failed", midnight(1)),
            (me, ada, "failed", old),
            (other, theirs, "failed", midnight(0)),
        ):
            await conn.execute(
                insert(agent_tasks).values(
                    user_id=owner["id"],
                    agent_id=agent,
                    title="T",
                    prompt="p",
                    source="chat",
                    status=status,
                    created_at=at,
                )
            )
        for owner, agent, status in (
            (me, ada, "active"),
            (me, ada, "active"),
            (me, ada, "proposed"),
            (me, ada, "applied"),
            (other, theirs, "active"),
        ):
            await conn.execute(
                insert(widgets).values(
                    user_id=owner["id"], agent_id=agent, title="W", data={}, status=status
                )
            )
        for owner, agent, status, enabled in (
            (me, ada, "active", True),
            (me, ada, "active", False),
            (me, ada, "proposed", True),
            (me, ada, "finished", True),
            (other, theirs, "active", True),
        ):
            await conn.execute(
                insert(agent_schedules).values(
                    user_id=owner["id"],
                    agent_id=agent,
                    title="S",
                    brief="b",
                    rule={"kind": "interval", "everyMinutes": 60},
                    timezone="UTC",
                    status=status,
                    enabled=enabled,
                )
            )

    activity = (await api_client.get(REPORT, params={"days": 7}, headers=headers)).json()[
        "activity"
    ]
    assert activity == {
        "messagesSent": 2,
        "backgroundRuns": 3,
        "failedRuns": 2,
        "agents": 2,
        "activeWidgets": 2,
        "activeSchedules": 1,
    }
    wide = (await api_client.get(REPORT, params={"days": 90}, headers=headers)).json()["activity"]
    assert (wide["messagesSent"], wide["backgroundRuns"], wide["failedRuns"]) == (3, 4, 3)


async def test_other_user_needs_usage_read_all(api_client, api_engine, user, admin, make_user):
    me, headers = user
    boss, boss_headers = admin
    await seed_usage(api_engine, me, midnight(0), input_tokens=11, output_tokens=1)
    await seed_usage(api_engine, boss, midnight(0), input_tokens=500)

    own = await api_client.get(REPORT, params={"userId": me["id"]}, headers=headers)
    assert own.status_code == 200 and own.json()["totals"]["totalTokens"] == 12
    refused = await api_client.get(REPORT, params={"userId": boss["id"]}, headers=headers)
    assert (refused.status_code, refused.json()) == (
        403,
        {"detail": NO_ACCESS, "code": "forbidden"},
    )

    theirs = await api_client.get(REPORT, params={"userId": me["id"]}, headers=boss_headers)
    assert theirs.status_code == 200 and theirs.json()["totals"]["totalTokens"] == 12
    mine = await api_client.get(REPORT, headers=boss_headers)
    assert mine.json()["totals"]["totalTokens"] == 500
    nobody = await api_client.get(REPORT, params={"userId": "no-such-user"}, headers=boss_headers)
    assert nobody.status_code == 200 and nobody.json()["totals"]["totalTokens"] == 0


async def test_an_empty_user_id_is_the_same_as_none(api_client, api_engine, user, admin):
    me, headers = user
    boss, boss_headers = admin
    await seed_usage(api_engine, me, midnight(0), input_tokens=11, output_tokens=1)
    await seed_usage(api_engine, boss, midnight(0), input_tokens=500)

    for caller, expected in ((headers, 12), (boss_headers, 500)):
        r = await api_client.get(REPORT, params={"userId": ""}, headers=caller)
        assert r.status_code == 200 and r.json()["totals"]["totalTokens"] == expected


async def test_the_range_starts_at_utc_midnight_of_the_frozen_now(api_client, user, clock):
    _, headers = user
    clock.now = datetime(2026, 12, 9, 23, 59, 59, tzinfo=UTC)
    before = (await api_client.get(REPORT, params={"days": 7}, headers=headers)).json()
    clock.now = datetime(2026, 12, 10, 0, 0, 0, tzinfo=UTC)
    after = (await api_client.get(REPORT, params={"days": 7}, headers=headers)).json()
    assert (before["from"], before["daily"][-1]["date"]) == ("2026-12-03", "2026-12-09")
    assert (after["from"], after["daily"][-1]["date"]) == ("2026-12-04", "2026-12-10")


async def test_huge_counts_add_up_without_overflowing(api_client, api_engine, user):
    me, headers = user
    for _ in range(2):
        await seed_usage(
            api_engine, me, midnight(0), input_tokens=INT_MAX, output_tokens=INT_MAX, requests=1
        )
    r = await api_client.get(REPORT, params={"days": 7}, headers=headers)
    assert r.status_code == 200, r.text
    report = r.json()
    each = 2 * INT_MAX
    assert report["totals"]["totalTokens"] == 2 * each
    assert report["daily"][-1] == {"date": date_of(midnight(0)), "tokens": 2 * each}
    assert report["byModel"][0]["totalTokens"] == 2 * each
    assert report["byAgent"][0]["totalTokens"] == 2 * each
    assert report["bySource"][0]["totalTokens"] == 2 * each
    assert report["byKind"][0]["totalTokens"] == 2 * each


async def test_report_query_is_camel_case(api_client, api_engine, user, admin):
    me, _ = user
    _, boss_headers = admin
    await seed_usage(api_engine, me, midnight(0), input_tokens=11)

    camel = await api_client.get(REPORT, params={"userId": me["id"]}, headers=boss_headers)
    assert camel.json()["totals"]["inputTokens"] == 11
    snake = await api_client.get(REPORT, params={"user_id": me["id"]}, headers=boss_headers)
    assert (
        snake.status_code == 200 and snake.json()["totals"]["inputTokens"] == 0
    )  # the admin's own


async def test_recording_saves_every_entry_for_the_caller(api_client, api_engine, user):
    me, headers = user
    agent = await seed_agent(api_engine, me)
    body = recording(
        agent,
        [entry(), entry(kind="browser", model="m-2", requests=1, inputTokens=7, outputTokens=3)],
        source="schedule",
    )
    r = await api_client.post("/v1/usage", headers=headers, json=body)
    assert (r.status_code, r.content) == (204, b"")

    rows = await stored_usage(api_engine, me["id"])
    assert [(r["kind"], r["model"], r["requests"], r["input_tokens"]) for r in rows] == [
        ("agent", "m-1", 2, 100),
        ("browser", "m-2", 1, 7),
    ]
    first = rows[0]
    assert (first["output_tokens"], first["cached_tokens"], first["reasoning_tokens"]) == (
        40,
        10,
        5,
    )
    assert {str(r["run_id"]) for r in rows} == {body["runId"]}
    assert {str(r["agent_id"]) for r in rows} == {agent}
    assert {r["source"] for r in rows} == {"schedule"}
    assert abs(datetime.now(UTC) - first["created_at"]) < timedelta(minutes=1)

    report = (await api_client.get(REPORT, headers=headers)).json()
    assert report["totals"]["runs"] == 1 and report["totals"]["totalTokens"] == 150


async def test_recording_nothing_is_204_and_writes_nothing(api_client, api_engine, user):
    me, headers = user
    r = await api_client.post(
        "/v1/usage", headers=headers, json=recording(await seed_agent(api_engine, me), [])
    )
    assert (r.status_code, r.content) == (204, b"")
    assert await stored_usage(api_engine, me["id"]) == []


async def test_recording_does_not_need_the_agent_to_exist(api_client, api_engine, user):
    """Usage outlives its agent, so a run that deleted its own agent can still be recorded."""
    me, headers = user
    r = await api_client.post("/v1/usage", headers=headers, json=recording(str(uuid4()), [entry()]))
    assert r.status_code == 204
    assert len(await stored_usage(api_engine, me["id"])) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"source": "elsewhere"},
        {"runId": "not-a-uuid"},
        {"agentId": "not-a-uuid"},
        {"entries": [entry(kind="other")]},
        {"entries": [entry(requests=-1)]},
        {"entries": [entry(inputTokens=2**31)]},
        {"entries": [entry(model="")]},
        {"entries": [{"kind": "agent", "model": "m"}]},
    ],
)
async def test_a_bad_recording_is_422_and_writes_nothing(api_client, api_engine, user, change):
    me, headers = user
    body = {**recording(str(uuid4()), [entry()]), **change}
    r = await api_client.post("/v1/usage", headers=headers, json=body)
    assert (r.status_code, r.json()["code"]) == (422, "invalid_request")
    assert await stored_usage(api_engine, me["id"]) == []


async def test_run_token_records_only_its_agent(api_client, api_engine, user):
    me, _ = user
    mine = await seed_agent(api_engine, me, "Mine")
    sibling = await seed_agent(api_engine, me, "Sibling")
    headers = run_token(me["id"], mine)

    own = await api_client.post("/v1/usage", headers=headers, json=recording(mine, [entry()]))
    assert own.status_code == 204
    # someone else's agent is as good as missing: the same 404 as a foreign id in a path
    other = await api_client.post("/v1/usage", headers=headers, json=recording(sibling, [entry()]))
    assert (other.status_code, other.json()) == (404, {"detail": GONE, "code": "not_found"})
    nothing = await api_client.post("/v1/usage", headers=headers, json=recording(sibling, []))
    assert nothing.status_code == 404  # the agent is checked before the entries are looked at

    rows = await stored_usage(api_engine, me["id"])
    assert [str(r["agent_id"]) for r in rows] == [mine]

    report = await api_client.get(REPORT, headers=headers)
    assert (report.status_code, report.json()["code"]) == (403, "run_not_allowed")

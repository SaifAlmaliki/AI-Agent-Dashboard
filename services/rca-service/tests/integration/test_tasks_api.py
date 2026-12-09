import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from tests.fixtures.builders import seed_agent, seed_schedule, seed_task, seed_widget
from tests.helpers import assert_not_found_for_bad_ids

from rca.core.security import sign_run_token
from rca.db.app_tables import agent_schedules, widgets
from rca.domains.jobs.dispatcher import NullDispatcher
from rca.domains.jobs.service import JobsService
from rca.domains.tasks import repository

pytestmark = pytest.mark.integration

SECRET = "x" * 32
LIMIT_REACHED = "This agent already has the most background tasks it can run at once."
GONE = "This agent no longer exists."
WIDGET_FAILED = "The last update couldn't get new data, so this may be out of date."
CHAT_TASK_KEYS = {"id", "title", "status", "result", "error", "createdAt"}


class Kicks(JobsService):
    """Counts the kicks instead of dispatching, so no test races a background dispatch."""

    kicks = 0

    def kick(self) -> None:
        self.kicks += 1


@pytest.fixture(autouse=True)
def jobs(api_app, api_engine) -> Kicks:
    jobs = Kicks(api_engine, NullDispatcher(), api_app.state.runtime.settings)
    api_app.state.runtime.jobs = jobs
    return jobs


@pytest.fixture
async def user(make_user, login):
    account = await make_user()
    return account, await login(account)


@pytest.fixture
async def agent(api_engine, user) -> str:
    return await seed_agent(api_engine, user[0]["id"])


def run_headers(user_id: str, agent_id: str, task_id: str) -> dict[str, str]:
    token = sign_run_token(
        user_id=user_id, agent_id=agent_id, task_id=task_id, secret=SECRET, ttl_s=300
    )
    return {"Authorization": f"Bearer {token}"}


def result_of(text_: str = "Done.", **over) -> dict:
    return {
        "result": text_,
        "usedBrowser": False,
        "touchedPrivateData": False,
        "actionsTaken": [],
        **over,
    }


def failure_of(text_: str = "It broke.", **over) -> dict:
    return {
        "error": text_,
        "usedBrowser": False,
        "touchedPrivateData": False,
        "actionsTaken": [],
        **over,
    }


async def rows(engine, sql: str, **params) -> list[dict]:
    async with engine.connect() as conn:
        return [dict(r) for r in (await conn.execute(text(sql), params)).mappings()]


async def table_row(engine, table):
    """The one row of `table`, as a Row (what the repository functions take)."""
    async with engine.connect() as conn:
        return (await conn.execute(select(table))).one()


async def task_row(engine, task_id: str) -> dict:
    (row,) = await rows(engine, "SELECT * FROM agent_tasks WHERE id = :id", id=UUID(task_id))
    return row


async def messages_of(engine, agent_id: str) -> list[dict]:
    return await rows(
        engine,
        "SELECT * FROM agent_messages WHERE agent_id = :a ORDER BY seq",
        a=UUID(agent_id),
    )


async def test_every_route_needs_a_signed_in_user(api_client):
    for method, path, body in (
        ("GET", f"/v1/agents/{uuid4()}/tasks", None),
        ("POST", f"/v1/agents/{uuid4()}/tasks", {"title": "t", "prompt": "p"}),
        ("POST", f"/v1/tasks/{uuid4()}/claim", None),
        ("POST", f"/v1/tasks/{uuid4()}/finish", failure_of()),
    ):
        r = await api_client.request(method, path, json=body)
        assert (r.status_code, r.json()["code"]) == (401, "unauthorized"), (method, path)


async def test_start_queues_a_task_and_kicks_the_dispatcher(
    api_client, api_engine, user, agent, jobs
):
    me, headers = user
    r = await api_client.post(
        f"/v1/agents/{agent}/tasks",
        json={"title": "Crawl", "prompt": "Find prices"},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert set(body) == CHAT_TASK_KEYS
    assert (body["title"], body["status"], body["result"], body["error"]) == (
        "Crawl",
        "queued",
        None,
        None,
    )
    row = await task_row(api_engine, body["id"])
    assert (row["user_id"], str(row["agent_id"]), row["prompt"], row["source"]) == (
        me["id"],
        agent,
        "Find prices",
        "chat",
    )
    assert (row["dispatched_at"], row["dispatch_attempts"]) == (None, 0)
    assert jobs.kicks == 1


async def test_start_caps_three_active_chat_tasks(api_client, api_engine, user, agent, jobs):
    _, headers = user
    url = f"/v1/agents/{agent}/tasks"
    body = {"title": "t", "prompt": "p"}
    for _ in range(3):
        assert (await api_client.post(url, json=body, headers=headers)).status_code == 201
    over = await api_client.post(url, json=body, headers=headers)
    assert (over.status_code, over.json()) == (
        409,
        {"detail": LIMIT_REACHED, "code": "limit_reached"},
    )

    other = await seed_agent(api_engine, user[0]["id"], "Bo")
    starts = await asyncio.gather(
        *(
            api_client.post(f"/v1/agents/{other}/tasks", json=body, headers=headers)
            for _ in range(5)
        )
    )
    assert sorted(r.status_code for r in starts) == [201, 201, 201, 409, 409]
    created = await rows(api_engine, "SELECT 1 FROM agent_tasks WHERE agent_id = :a", a=UUID(other))
    assert len(created) == 3


async def test_only_active_chat_tasks_count_toward_the_cap(api_client, api_engine, user, agent):
    me, headers = user
    await seed_task(api_engine, me["id"], agent, status="running")
    await seed_task(api_engine, me["id"], agent, status="succeeded")
    await seed_task(api_engine, me["id"], agent, status="failed")
    await seed_task(api_engine, me["id"], agent, source="widget")
    await seed_task(api_engine, me["id"], agent, source="schedule")
    for _ in range(2):
        r = await api_client.post(
            f"/v1/agents/{agent}/tasks", json={"title": "t", "prompt": "p"}, headers=headers
        )
        assert r.status_code == 201
    r = await api_client.post(
        f"/v1/agents/{agent}/tasks", json={"title": "t", "prompt": "p"}, headers=headers
    )
    assert r.status_code == 409


async def test_start_refuses_oversized_text_and_background_runs(api_client, user, agent):
    me, headers = user
    url = f"/v1/agents/{agent}/tasks"
    assert (
        await api_client.post(url, json={"title": "t" * 121, "prompt": "p"}, headers=headers)
    ).status_code == 422
    assert (
        await api_client.post(url, json={"title": "t", "prompt": "p" * 20_001}, headers=headers)
    ).status_code == 422
    r = await api_client.post(
        url,
        json={"title": "t", "prompt": "p"},
        headers=run_headers(me["id"], agent, str(uuid4())),
    )
    assert (r.status_code, r.json()["code"]) == (403, "run_not_allowed")


async def test_tasks_get_is_a_pure_read(api_client, api_engine, user, agent, make_user):
    me, headers = user
    other = await make_user()
    other_agent = await seed_agent(api_engine, other["id"])
    old = datetime.now(UTC) - timedelta(hours=2)
    await seed_task(api_engine, me["id"], agent, title="first", created_at=old)
    await seed_task(
        api_engine,
        me["id"],
        agent,
        title="stuck",
        status="running",
        created_at=old + timedelta(minutes=1),
    )
    await seed_task(api_engine, me["id"], agent, title="widget", source="widget")
    await seed_task(api_engine, other["id"], other_agent, title="theirs")
    before = await rows(api_engine, "SELECT * FROM agent_tasks ORDER BY id")
    messages_before = await rows(api_engine, "SELECT id FROM agent_messages")

    r = await api_client.get(f"/v1/agents/{agent}/tasks", headers=headers)

    assert r.status_code == 200
    listed = r.json()
    assert [t["title"] for t in listed] == ["stuck", "first"]
    assert all(set(t) == CHAT_TASK_KEYS for t in listed)
    assert await rows(api_engine, "SELECT * FROM agent_tasks ORDER BY id") == before
    assert await rows(api_engine, "SELECT id FROM agent_messages") == messages_before


async def test_tasks_come_newest_first_and_the_limit_applies(api_client, api_engine, user, agent):
    me, headers = user
    base = datetime(2026, 12, 1, tzinfo=UTC)
    for n in range(4):
        await seed_task(
            api_engine, me["id"], agent, title=f"t{n}", created_at=base + timedelta(minutes=n)
        )
    r = await api_client.get(f"/v1/agents/{agent}/tasks", params={"limit": 3}, headers=headers)
    assert [t["title"] for t in r.json()] == ["t3", "t2", "t1"]
    r = await api_client.get(f"/v1/agents/{agent}/tasks", headers=headers)
    assert len(r.json()) == 4
    assert (
        await api_client.get(f"/v1/agents/{agent}/tasks", params={"limit": 0}, headers=headers)
    ).status_code == 422


async def test_malformed_and_foreign_ids_are_404(api_client, api_engine, user, make_user):
    me, headers = user
    stranger = await make_user()
    foreign_agent = await seed_agent(api_engine, stranger["id"])
    foreign_task = await seed_task(api_engine, stranger["id"], foreign_agent)
    await assert_not_found_for_bad_ids(
        api_client, "GET", "/v1/agents/{id}/tasks", headers, foreign_agent
    )
    await assert_not_found_for_bad_ids(
        api_client,
        "POST",
        "/v1/agents/{id}/tasks",
        headers,
        foreign_agent,
        json={"title": "t", "prompt": "p"},
    )
    own_agent = await seed_agent(api_engine, me["id"])
    for suffix, body in (("claim", None), ("finish", failure_of())):
        for bad in ("not-a-uuid", foreign_task, str(uuid4())):
            r = await api_client.post(
                f"/v1/tasks/{bad}/{suffix}",
                json=body,
                headers=run_headers(me["id"], own_agent, bad),
            )
            assert (r.status_code, r.json()["code"]) == (404, "not_found"), (suffix, bad)


async def test_claim_once(api_client, api_engine, user, agent):
    me, _ = user
    task = await seed_task(api_engine, me["id"], agent)
    headers = run_headers(me["id"], agent, task)

    first, second = await asyncio.gather(
        api_client.post(f"/v1/tasks/{task}/claim", headers=headers),
        api_client.post(f"/v1/tasks/{task}/claim", headers=headers),
    )

    assert sorted([first.status_code, second.status_code]) == [200, 409]
    lost = first if first.status_code == 409 else second
    assert lost.json() == {
        "detail": "This task was already started.",
        "code": "already_claimed",
    }
    assert (await task_row(api_engine, task))["status"] == "running"
    again = await api_client.post(f"/v1/tasks/{task}/claim", headers=headers)
    assert again.status_code == 409


async def test_a_run_for_a_user_who_must_change_the_password_still_claims_and_finishes(
    api_client, api_engine, make_user, login
):
    me = await make_user(must_change_password=True)
    session = await login(me)
    agent = await seed_agent(api_engine, me["id"])
    task = await seed_task(api_engine, me["id"], agent)
    run = run_headers(me["id"], agent, task)

    claimed = await api_client.post(f"/v1/tasks/{task}/claim", headers=run)
    finished = await api_client.post(f"/v1/tasks/{task}/finish", json=result_of(), headers=run)
    refused = await api_client.get(f"/v1/agents/{agent}/tasks", headers=session)

    assert (claimed.status_code, finished.status_code) == (200, 204), (claimed.text, finished.text)
    assert (refused.status_code, refused.json()["code"]) == (403, "password_change_required")


async def test_claim_hands_over_a_chat_task_with_its_agent(api_client, api_engine, user, agent):
    me, _ = user
    task = await seed_task(api_engine, me["id"], agent, title="Crawl", prompt="Find prices")
    r = await api_client.post(f"/v1/tasks/{task}/claim", headers=run_headers(me["id"], agent, task))
    assert r.status_code == 200, r.text
    claim = r.json()
    assert claim["task"] == {
        "id": task,
        "agentId": agent,
        "userId": me["id"],
        "title": "Crawl",
        "prompt": "Find prices",
        "source": "chat",
        "widgetId": None,
        "scheduleId": None,
    }
    assert claim["agent"]["id"] == agent and claim["agent"]["userId"] == me["id"]
    assert (claim["widget"], claim["schedule"]) == (None, None)


async def test_claim_hands_over_the_widget_and_schedule_a_run_needs(
    api_client, api_engine, user, agent
):
    me, _ = user
    design = {"name": "Plain", "form": "headline", "future": {"kept": [1, None]}}
    data = {"headline": {"value": "1"}, "series": None}
    widget = await seed_widget(
        api_engine,
        me["id"],
        agent,
        design=design,
        data=data,
        private_data=True,
        private_brief=True,
    )
    permissions = {"actions": [{"action": "SLACK_SEND", "fixed": []}], "browser": None}
    schedule = await seed_schedule(
        api_engine,
        me["id"],
        agent,
        use_browser=False,
        timezone="Europe/Berlin",
        private_brief=True,
        permissions=permissions,
        widget_id=UUID(widget),
    )
    widget_task = await seed_task(
        api_engine, me["id"], agent, source="widget", widget_id=UUID(widget)
    )
    schedule_task = await seed_task(
        api_engine, me["id"], agent, source="schedule", schedule_id=UUID(schedule)
    )

    r = await api_client.post(
        f"/v1/tasks/{widget_task}/claim", headers=run_headers(me["id"], agent, widget_task)
    )
    assert r.json()["widget"] == {
        "id": widget,
        "agentId": agent,
        "title": "Sales",
        "design": design,
        "data": data,
        "refreshBrief": "Read today's sales.",
        "privateData": True,
        "privateBrief": True,
    }
    assert r.json()["schedule"] is None

    r = await api_client.post(
        f"/v1/tasks/{schedule_task}/claim", headers=run_headers(me["id"], agent, schedule_task)
    )
    assert r.json()["schedule"] == {
        "id": schedule,
        "agentId": agent,
        "title": "Morning report",
        "brief": "Summarise the news.",
        "useBrowser": False,
        "timezone": "Europe/Berlin",
        "privateBrief": True,
        "permissions": permissions,
        "widgetId": widget,
    }
    assert r.json()["widget"] is None


async def test_claim_of_a_task_whose_widget_was_deleted_has_no_widget(
    api_client, api_engine, user, agent
):
    me, _ = user
    widget = await seed_widget(api_engine, me["id"], agent)
    task = await seed_task(api_engine, me["id"], agent, source="widget", widget_id=UUID(widget))
    async with api_engine.begin() as conn:
        await conn.execute(text("DELETE FROM widgets WHERE id = :id"), {"id": UUID(widget)})
    r = await api_client.post(f"/v1/tasks/{task}/claim", headers=run_headers(me["id"], agent, task))
    assert r.status_code == 200 and r.json()["widget"] is None
    assert r.json()["task"]["source"] == "widget" and r.json()["task"]["widgetId"] is None


async def test_a_claim_whose_run_cannot_be_built_rolls_back(
    api_client, api_engine, user, agent, monkeypatch
):
    """The agent vanishing after the claim must not leave a task `running` with no run."""
    me, _ = user
    task = await seed_task(api_engine, me["id"], agent)

    async def gone(_conn, _task_id):
        return None

    monkeypatch.setattr(repository, "task_for_run", gone)
    r = await api_client.post(f"/v1/tasks/{task}/claim", headers=run_headers(me["id"], agent, task))

    assert (r.status_code, r.json()["code"]) == (404, "not_found")
    assert (await task_row(api_engine, task))["status"] == "queued"


async def test_claim_scoped_to_run_token_task(api_client, api_engine, user, agent, make_user):
    me, session = user
    stranger = await make_user()
    mine = await seed_task(api_engine, me["id"], agent)
    other = await seed_task(api_engine, me["id"], agent)

    wrong_task = await api_client.post(
        f"/v1/tasks/{other}/claim", headers=run_headers(me["id"], agent, mine)
    )
    as_session = await api_client.post(f"/v1/tasks/{mine}/claim", headers=session)
    wrong_user = await api_client.post(
        f"/v1/tasks/{mine}/claim", headers=run_headers(stranger["id"], agent, mine)
    )

    for r in (wrong_task, as_session, wrong_user):
        assert (r.status_code, r.json()["code"]) == (404, "not_found"), r.text
    assert {(await task_row(api_engine, t))["status"] for t in (mine, other)} == {"queued"}
    finish = await api_client.post(
        f"/v1/tasks/{other}/finish", json=failure_of(), headers=run_headers(me["id"], agent, mine)
    )
    assert finish.status_code == 404
    assert (await task_row(api_engine, other))["status"] == "queued"


async def test_a_run_for_a_disabled_owner_is_refused(api_client, api_engine, make_user):
    owner = await make_user(disabled=True)
    agent = await seed_agent(api_engine, owner["id"])
    task = await seed_task(api_engine, owner["id"], agent)
    r = await api_client.post(
        f"/v1/tasks/{task}/claim", headers=run_headers(owner["id"], agent, task)
    )
    assert (r.status_code, r.json()["code"]) == (401, "unauthorized")
    assert (await task_row(api_engine, task))["status"] == "queued"


async def test_finish_writes_chat_message_except_widget(api_client, api_engine, user, agent, jobs):
    me, _ = user
    chat = await seed_task(api_engine, me["id"], agent, title="Crawl", status="running")
    failed = await seed_task(api_engine, me["id"], agent, title="Broken", status="running")
    sched_id = await seed_schedule(api_engine, me["id"], agent)
    scheduled = await seed_task(
        api_engine,
        me["id"],
        agent,
        title="Morning report",
        source="schedule",
        schedule_id=UUID(sched_id),
        status="running",
    )
    widget_id = await seed_widget(api_engine, me["id"], agent)
    widget = await seed_task(
        api_engine, me["id"], agent, source="widget", widget_id=UUID(widget_id), status="running"
    )
    taken = {
        "app": "Slack",
        "action": "SLACK_SEND",
        "fields": [{"label": "Channel", "value": "#ops"}],
        "ok": None,
        "error": None,
    }

    for task, body in (
        (chat, result_of("Found 12.", usedBrowser=True, touchedPrivateData=True)),
        (failed, failure_of("The browser is in use.")),
        (scheduled, result_of("All quiet.", actionsTaken=[taken])),
        (widget, result_of("Updated.")),
    ):
        r = await api_client.post(
            f"/v1/tasks/{task}/finish", json=body, headers=run_headers(me["id"], agent, task)
        )
        assert r.status_code == 204, r.text
        assert r.content == b""

    ok = await task_row(api_engine, chat)
    assert (ok["status"], ok["result"], ok["error"], ok["used_browser"]) == (
        "succeeded",
        "Found 12.",
        None,
        True,
    )
    assert ok["finished_at"] is not None and ok["actions_taken"] == []
    bad = await task_row(api_engine, failed)
    assert (bad["status"], bad["result"], bad["error"]) == (
        "failed",
        None,
        "The browser is in use.",
    )
    assert (await task_row(api_engine, scheduled))["actions_taken"] == [taken]

    saved = await messages_of(api_engine, agent)
    assert [(m["role"], m["content"], m["failed"], m["touched_private_data"]) for m in saved] == [
        ("agent", 'Background task "Crawl" finished:\n\nFound 12.', False, True),
        ("agent", 'Background task "Broken" failed: The browser is in use.', True, False),
        ("agent", 'Scheduled task "Morning report" finished:\n\nAll quiet.', False, False),
    ]
    assert all(m["user_id"] == me["id"] for m in saved)
    assert jobs.kicks == 4


async def test_widget_failure_sets_sync_error(api_client, api_engine, user, agent):
    me, _ = user
    widget_id = await seed_widget(api_engine, me["id"], agent)
    untouched = await seed_widget(api_engine, me["id"], agent, title="Other")
    task = await seed_task(
        api_engine, me["id"], agent, source="widget", widget_id=UUID(widget_id), status="running"
    )
    r = await api_client.post(
        f"/v1/tasks/{task}/finish",
        json=failure_of("Page not found."),
        headers=run_headers(me["id"], agent, task),
    )
    assert r.status_code == 204
    error = await rows(api_engine, "SELECT id, sync_error FROM widgets ORDER BY title")
    assert {str(w["id"]): w["sync_error"] for w in error} == {
        widget_id: WIDGET_FAILED,
        untouched: None,
    }
    assert (await task_row(api_engine, task))["error"] == "Page not found."
    assert await messages_of(api_engine, agent) == []


async def test_a_widget_success_leaves_its_sync_error_alone(api_client, api_engine, user, agent):
    me, _ = user
    widget_id = await seed_widget(api_engine, me["id"], agent, sync_error="old problem")
    task = await seed_task(
        api_engine, me["id"], agent, source="widget", widget_id=UUID(widget_id), status="running"
    )
    await api_client.post(
        f"/v1/tasks/{task}/finish", json=result_of(), headers=run_headers(me["id"], agent, task)
    )
    (widget,) = await rows(api_engine, "SELECT sync_error FROM widgets")
    assert widget["sync_error"] == "old problem"


async def finish_schedule_run(
    api_client, api_engine, user, agent, *, body, widget_over=None, schedule_over=None
) -> tuple[str, str]:
    me, _ = user
    widget = await seed_widget(api_engine, me["id"], agent, **(widget_over or {}))
    schedule = await seed_schedule(
        api_engine, me["id"], agent, widget_id=UUID(widget), **(schedule_over or {})
    )
    task = await seed_task(
        api_engine, me["id"], agent, source="schedule", schedule_id=UUID(schedule), status="running"
    )
    r = await api_client.post(
        f"/v1/tasks/{task}/finish", json=body, headers=run_headers(me["id"], agent, task)
    )
    assert r.status_code == 204, r.text
    return widget, task


async def widget_tasks(engine) -> list[dict]:
    return await rows(engine, "SELECT * FROM agent_tasks WHERE source = 'widget'")


async def test_schedule_success_queues_linked_widget_update(api_client, api_engine, user, agent):
    me, _ = user
    widget, _ = await finish_schedule_run(
        api_client, api_engine, user, agent, body=result_of("All quiet.")
    )
    (queued,) = await widget_tasks(api_engine)
    assert (
        queued["status"],
        str(queued["widget_id"]),
        queued["user_id"],
        str(queued["agent_id"]),
        queued["title"],
        queued["prompt"],
    ) == ("queued", widget, me["id"], agent, "Update: Sales", "Read today's sales.")
    (row,) = await rows(api_engine, "SELECT last_run_at FROM widgets")
    assert row["last_run_at"] is not None


async def test_a_schedule_finish_waits_for_the_widget_it_feeds_and_queues_one_update(
    api_client, api_engine, user, agent
):
    """The widget is locked before the update task is inserted, on this path as on the others: a
    test-owned transaction holds the widget, the finish waits for it, and when it lets go the
    run is recorded and the one update is queued."""
    me, _ = user
    widget = await seed_widget(api_engine, me["id"], agent)
    schedule = await seed_schedule(api_engine, me["id"], agent, widget_id=UUID(widget))
    task = await seed_task(
        api_engine, me["id"], agent, source="schedule", schedule_id=UUID(schedule), status="running"
    )
    async with api_engine.connect() as holder:
        async with holder.begin():
            await holder.execute(
                text("SELECT id FROM widgets WHERE id = :i FOR UPDATE"), {"i": UUID(widget)}
            )
            finish = asyncio.create_task(
                api_client.post(
                    f"/v1/tasks/{task}/finish",
                    json=result_of("All quiet."),
                    headers=run_headers(me["id"], agent, task),
                )
            )
            done, _ = await asyncio.wait({finish}, timeout=1.5)
            assert not done, "the finish did not wait for the locked widget"
        answer = await asyncio.wait_for(finish, timeout=10)
    assert answer.status_code == 204
    (queued,) = await widget_tasks(api_engine)
    assert (queued["status"], str(queued["widget_id"])) == ("queued", widget)
    assert (await task_row(api_engine, task))["status"] == "succeeded"


async def test_a_failed_widget_finish_takes_the_widget_before_its_task_row(
    api_client, api_engine, user, agent
):
    """A failed update marks the widget (`sync_error`), so its finish takes the agent and the
    widget before its own task row, the order of "Update now". A test-owned transaction plays
    "Update now": it holds the widget, the finish waits for it without having touched its task
    row, and the next update it inserts meanwhile (the old one is still active, so nothing is
    inserted) doesn't wait on the finish: no deadlock, whichever of the two comes first."""
    me, _ = user
    widget = await seed_widget(api_engine, me["id"], agent)
    task = await seed_task(
        api_engine, me["id"], agent, source="widget", widget_id=UUID(widget), status="running"
    )
    async with api_engine.connect() as updater:
        async with updater.begin():
            await updater.execute(
                text("SELECT id FROM widgets WHERE id = :i FOR UPDATE"), {"i": UUID(widget)}
            )
            finish = asyncio.create_task(
                api_client.post(
                    f"/v1/tasks/{task}/finish",
                    json=failure_of("Page not found."),
                    headers=run_headers(me["id"], agent, task),
                )
            )
            done, _ = await asyncio.wait({finish}, timeout=1.5)
            assert not done, "the finish did not wait for the locked widget"
            async with api_engine.connect() as probe:
                async with probe.begin():  # raises when the finish already holds the task row
                    await probe.execute(
                        text("SELECT id FROM agent_tasks WHERE id = :i FOR UPDATE NOWAIT"),
                        {"i": UUID(task)},
                    )
            async with asyncio.timeout(5):
                next_update = await updater.execute(
                    text(
                        "INSERT INTO agent_tasks (agent_id, user_id, title, prompt, source, "
                        "widget_id) VALUES (:a, :u, 'Update: Sales', 'p', 'widget', :w) "
                        "ON CONFLICT DO NOTHING RETURNING id"
                    ),
                    {"a": UUID(agent), "u": me["id"], "w": UUID(widget)},
                )
            assert next_update.first() is None
        answer = await asyncio.wait_for(finish, timeout=10)
    assert answer.status_code == 204
    assert (await task_row(api_engine, task))["status"] == "failed"
    (marked,) = await rows(api_engine, "SELECT sync_error FROM widgets")
    assert marked["sync_error"] == WIDGET_FAILED


async def test_a_schedule_finish_does_not_queue_a_widget_the_schedule_no_longer_feeds(
    api_client, api_engine, user, agent, monkeypatch
):
    """The widget the finish locks is chosen before its task row is touched. If the schedule is
    pointed at another widget in between, the finish queues nothing rather than lock a widget
    after the task row: the other widget's own schedule brings its next update."""
    me, _ = user
    first = await seed_widget(api_engine, me["id"], agent)
    second = await seed_widget(api_engine, me["id"], agent, title="Other")
    schedule = await seed_schedule(api_engine, me["id"], agent, widget_id=UUID(first))
    task = await seed_task(
        api_engine, me["id"], agent, source="schedule", schedule_id=UUID(schedule), status="running"
    )
    real = repository.linked_widget
    chosen = []

    async def chosen_then_relinked(conn, user_id, schedule_id):
        found = await real(conn, user_id, schedule_id)
        if not chosen:  # the first look is the one that picks the widget to lock
            chosen.append(found)
            async with conn.engine.begin() as other:
                await other.execute(
                    text("UPDATE agent_schedules SET widget_id = :w WHERE id = :i"),
                    {"w": UUID(second), "i": UUID(schedule)},
                )
        return found

    monkeypatch.setattr(repository, "linked_widget", chosen_then_relinked)
    r = await api_client.post(
        f"/v1/tasks/{task}/finish", json=result_of(), headers=run_headers(me["id"], agent, task)
    )
    assert r.status_code == 204
    assert (await task_row(api_engine, task))["status"] == "succeeded"
    assert str(chosen[0].id) == first
    assert await widget_tasks(api_engine) == []


@pytest.mark.parametrize(
    ("label", "widget_over", "body"),
    [
        ("paused", {"schedule_enabled": False}, result_of()),
        ("not active", {"status": "proposed"}, result_of()),
        ("no brief", {"refresh_brief": None}, result_of()),
        ("failed run", {}, failure_of()),
    ],
)
async def test_schedule_run_queues_no_widget_update_when(
    api_client, api_engine, user, agent, label, widget_over, body
):
    await finish_schedule_run(
        api_client, api_engine, user, agent, body=body, widget_over=widget_over
    )
    assert await widget_tasks(api_engine) == [], label


async def test_a_running_widget_update_is_not_doubled(api_client, api_engine, user, agent):
    me, _ = user
    widget = await seed_widget(api_engine, me["id"], agent)
    await seed_task(
        api_engine, me["id"], agent, source="widget", widget_id=UUID(widget), status="running"
    )
    schedule = await seed_schedule(api_engine, me["id"], agent, widget_id=UUID(widget))
    task = await seed_task(
        api_engine, me["id"], agent, source="schedule", schedule_id=UUID(schedule), status="running"
    )
    r = await api_client.post(
        f"/v1/tasks/{task}/finish", json=result_of(), headers=run_headers(me["id"], agent, task)
    )
    assert r.status_code == 204
    assert [t["status"] for t in await widget_tasks(api_engine)] == ["running"]


async def test_finish_is_idempotent(api_client, api_engine, user, agent):
    me, _ = user
    task = await seed_task(api_engine, me["id"], agent, status="running")
    headers = run_headers(me["id"], agent, task)

    first = await api_client.post(
        f"/v1/tasks/{task}/finish", json=result_of("First."), headers=headers
    )
    again = await api_client.post(
        f"/v1/tasks/{task}/finish", json=failure_of("Second."), headers=headers
    )

    assert (first.status_code, again.status_code) == (204, 204)
    row = await task_row(api_engine, task)
    assert (row["status"], row["result"], row["error"]) == ("succeeded", "First.", None)
    assert len(await messages_of(api_engine, agent)) == 1


async def test_two_finishes_at_once_write_one_message(api_client, api_engine, user, agent):
    me, _ = user
    task = await seed_task(api_engine, me["id"], agent, status="running")
    headers = run_headers(me["id"], agent, task)
    answers = await asyncio.gather(
        *(
            api_client.post(f"/v1/tasks/{task}/finish", json=result_of(f"n{n}"), headers=headers)
            for n in range(3)
        )
    )
    assert {r.status_code for r in answers} == {204}
    assert len(await messages_of(api_engine, agent)) == 1


async def test_a_task_the_sweeper_ended_stays_ended(api_client, api_engine, user, agent):
    me, _ = user
    task = await seed_task(
        api_engine, me["id"], agent, status="failed", error="The task ran out of time."
    )
    r = await api_client.post(
        f"/v1/tasks/{task}/finish", json=result_of(), headers=run_headers(me["id"], agent, task)
    )
    assert r.status_code == 204
    row = await task_row(api_engine, task)
    assert (row["status"], row["result"]) == ("failed", None)
    assert await messages_of(api_engine, agent) == []


async def test_finish_needs_exactly_one_of_result_and_error(api_client, api_engine, user, agent):
    me, _ = user
    task = await seed_task(api_engine, me["id"], agent, status="running")
    headers = run_headers(me["id"], agent, task)
    details = {"usedBrowser": False, "touchedPrivateData": False, "actionsTaken": []}
    for body in (
        details,
        {**details, "result": "a", "error": "b"},
        {**details, "error": ""},
        {"result": "a"},
    ):
        r = await api_client.post(f"/v1/tasks/{task}/finish", json=body, headers=headers)
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request"), body
    assert (await task_row(api_engine, task))["status"] == "running"
    empty = await api_client.post(f"/v1/tasks/{task}/finish", json=result_of(""), headers=headers)
    assert empty.status_code == 204
    assert (await task_row(api_engine, task))["status"] == "succeeded"


async def test_one_active_widget_update_and_schedule_run(api_engine, user, agent):
    me, _ = user
    widget_id = await seed_widget(api_engine, me["id"], agent)
    await seed_schedule(api_engine, me["id"], agent, widget_id=UUID(widget_id))
    widget = await table_row(api_engine, widgets)
    schedule = await table_row(api_engine, agent_schedules)

    async def claims(claim, row):
        async with api_engine.begin() as conn:
            return await claim(conn, row)

    first = await claims(repository.claim_widget_update, widget)
    second = await claims(repository.claim_widget_update, widget)
    assert first is not None and second is None
    assert (first.title, first.prompt, first.source) == (
        "Update: Sales",
        "Read today's sales.",
        "widget",
    )
    (stamped,) = await rows(api_engine, "SELECT last_run_at FROM widgets")
    assert stamped["last_run_at"] is not None

    one = await claims(repository.claim_schedule_run, schedule)
    two = await claims(repository.claim_schedule_run, schedule)
    assert one is not None and two is None
    assert (one.title, one.prompt, one.source) == (
        "Morning report",
        "Summarise the news.",
        "schedule",
    )
    (due,) = await rows(api_engine, "SELECT due_since FROM agent_schedules")
    assert due["due_since"] > schedule.due_since

    results = await asyncio.gather(
        *(claims(repository.claim_widget_update, widget) for _ in range(3)),
        *(claims(repository.claim_schedule_run, schedule) for _ in range(3)),
    )
    assert results == [None] * 6

    async with api_engine.begin() as conn:
        await repository.finish_task(
            conn,
            first.id,
            repository.Outcome(result="ok"),
        )
    assert await claims(repository.claim_widget_update, widget) is not None


async def test_a_widget_without_a_brief_has_no_update_to_claim(api_engine, user, agent):
    me, _ = user
    await seed_widget(api_engine, me["id"], agent, refresh_brief=None)
    widget = await table_row(api_engine, widgets)
    async with api_engine.begin() as conn:
        assert await repository.claim_widget_update(conn, widget) is None

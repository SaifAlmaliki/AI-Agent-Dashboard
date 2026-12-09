import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from structlog.testing import capture_logs
from tests.fixtures.builders import (
    seed_agent,
    seed_schedule,
    seed_task,
    seed_widget,
)
from tests.helpers import assert_not_found_for_bad_ids

from rca.core.security import sign_run_token
from rca.domains.schedules import repository, service
from rca.domains.schedules.service_runs import claim_due_schedules
from rca.domains.tasks import repository as tasks_repository
from rca.domains.widgets import service as widgets_service

pytestmark = pytest.mark.integration

SECRET = "x" * 32
FROZEN = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
LONG_AGO = datetime(2020, 1, 1, tzinfo=UTC)
SEEDED_DUE = datetime(2021, 3, 1, 8, 0, tzinfo=UTC)
RULE = {"kind": "daily", "times": ["08:00"]}
TWICE = {"kind": "daily", "times": ["06:00", "21:00"]}
NOTHING = {"actions": [], "browser": None}
DESIGN = {
    "name": "Classic",
    "form": "trend",
    "theme": "ocean",
    "icon": "bar-chart",
    "logo": None,
    "pattern": "none",
}
DATA = {
    "headline": {
        "label": "Sales",
        "value": "1",
        "delta": None,
        "direction": None,
        "sentiment": None,
    },
    "stats": [],
    "series": None,
    "items": [],
    "parts": [],
    "progress": None,
    "note": None,
}
SHOWN = {"data": DATA, "design": DESIGN}
SLACK = {
    "action": "SLACK_SEND_MESSAGE",
    "fixed": [{"name": "channel", "value": "#news"}],
}
SCHEDULE_FIELDS = {
    "id",
    "agentId",
    "status",
    "enabled",
    "title",
    "brief",
    "rule",
    "timezone",
    "useBrowser",
    "privateBrief",
    "permissions",
    "widgetId",
    "replacesScheduleId",
    "dueSince",
    "createdAt",
}

GONE = "This schedule no longer exists."
EXPIRED = "This schedule expired. Ask the agent to set it up again."
TURNED_DOWN = "You turned this schedule down."
CONFIRMED = "You've already confirmed this schedule."
FULL = "This agent has the most scheduled tasks it can have. Delete one first."
NO_WIDGET = "That widget no longer exists."
NOT_OFFERED = "That action wasn't part of this schedule. Ask the agent to add it."
FILL_IN = "Fill in where each action should go."
FINISHED = "This schedule has finished. Edit it to give it a new time."
PASSED = "Its time passed while it was paused. Edit it to pick a new one."


@pytest.fixture
async def user(make_user, login):
    account = await make_user()
    return account, await login(account)


@pytest.fixture
async def agent(api_engine, user) -> str:
    return await seed_agent(api_engine, user[0]["id"])


@pytest.fixture(autouse=True)
def frozen_now(monkeypatch):
    monkeypatch.setattr(service, "utc_now", lambda: FROZEN)
    monkeypatch.setattr(widgets_service, "utc_now", lambda: FROZEN)


def run_headers(user_id: str, agent_id: str, task_id: str = "task-1") -> dict[str, str]:
    token = sign_run_token(
        user_id=user_id, agent_id=agent_id, task_id=task_id, secret=SECRET, ttl_s=300
    )
    return {"Authorization": f"Bearer {token}"}


class Kicks:
    """Stands in for the dispatcher: counts the kicks instead of dispatching."""

    def __init__(self) -> None:
        self.kicks = 0

    def kick(self) -> None:
        self.kicks += 1


async def schedule(engine, owner: dict, agent_id: str, **over) -> str:
    return await seed_schedule(engine, owner["id"], agent_id, **over)


async def stored(engine, schedule_id: str) -> dict:
    async with engine.connect() as conn:
        row = (
            (
                await conn.execute(
                    text("SELECT * FROM agent_schedules WHERE id = :i"), {"i": UUID(schedule_id)}
                )
            )
            .mappings()
            .one()
        )
    return dict(row)


async def count(engine, sql: str = "SELECT count(*) FROM agent_schedules", **params) -> int:
    async with engine.connect() as conn:
        return (await conn.execute(text(sql), params)).scalar_one()


def proposal_body(**over) -> dict:
    return {
        "title": "Morning report",
        "brief": "Summarise the news.",
        "rule": RULE,
        "timezone": "UTC",
        "useBrowser": False,
        "isPrivate": False,
        "widgetId": None,
        "replacesScheduleId": None,
        **over,
    }


def edits(**over) -> dict:
    return {
        "title": "Morning report",
        "brief": "Summarise the news.",
        "rule": RULE,
        "timezone": "UTC",
        "useBrowser": False,
        "widgetId": None,
        "permissions": NOTHING,
        **over,
    }


def confirm(**over) -> dict:
    return {"answer": "confirm", "schedule": edits(**over)}


async def propose(api_client, headers, agent_id: str, **over) -> str:
    r = await api_client.post(
        f"/v1/agents/{agent_id}/schedule-proposals", headers=headers, json=proposal_body(**over)
    )
    assert r.status_code == 201, r.text
    assert set(r.json()) == {"id"}
    return r.json()["id"]


async def fill(engine, owner: dict, agent_id: str, how_many: int, **over) -> list[str]:
    return [await schedule(engine, owner, agent_id, **over) for _ in range(how_many)]


async def test_every_route_needs_a_signed_in_user(api_client):
    one = "3f2b8c1e-0000-4000-8000-000000000000"
    for method, path, body in (
        ("POST", f"/v1/agents/{one}/schedule-proposals", proposal_body()),
        ("GET", f"/v1/agents/{one}/schedules", None),
        ("GET", f"/v1/agents/{one}/scheduling", None),
        ("GET", f"/v1/schedules/{one}", None),
        ("POST", f"/v1/schedules/{one}/confirm", {"answer": "decline"}),
        ("POST", f"/v1/schedules/{one}/run", None),
        ("PATCH", f"/v1/schedules/{one}", {"enabled": False}),
        ("DELETE", f"/v1/schedules/{one}", None),
    ):
        r = await api_client.request(method, path, json=body)
        assert (r.status_code, r.json()["code"]) == (401, "unauthorized"), (method, path)


async def test_a_background_run_may_not_touch_schedules(api_client, api_engine, user, agent):
    me, _ = user
    one = await schedule(api_engine, me, agent)
    run = run_headers(me["id"], agent)
    for method, path, body in (
        ("POST", f"/v1/agents/{agent}/schedule-proposals", proposal_body()),
        ("GET", f"/v1/agents/{agent}/schedules", None),
        ("GET", f"/v1/agents/{agent}/scheduling", None),
        ("GET", f"/v1/schedules/{one}", None),
        ("POST", f"/v1/schedules/{one}/confirm", {"answer": "decline"}),
        ("POST", f"/v1/schedules/{one}/run", None),
        ("PATCH", f"/v1/schedules/{one}", {"enabled": False}),
        ("DELETE", f"/v1/schedules/{one}", None),
    ):
        r = await api_client.request(method, path, headers=run, json=body)
        assert (r.status_code, r.json()["code"]) == (403, "run_not_allowed"), (method, path)


async def test_proposal_is_saved_for_the_user_to_confirm(api_client, api_engine, user, agent):
    me, headers = user
    created = await propose(
        api_client,
        headers,
        agent,
        rule={"kind": "daily", "times": ["21:00", "06:00", "06:00"]},
        useBrowser=True,
        isPrivate=True,
        permissions={"actions": [SLACK], "browser": "Post it on x.com."},
    )
    row = await stored(api_engine, created)
    assert (row["status"], row["user_id"], str(row["agent_id"])) == ("proposed", me["id"], agent)
    assert (row["title"], row["brief"], row["timezone"]) == (
        "Morning report",
        "Summarise the news.",
        "UTC",
    )
    assert row["rule"] == TWICE  # stored normalised, exactly as the rule's own fields
    assert (row["use_browser"], row["private_brief"], row["enabled"]) == (True, True, True)
    assert row["permissions"] == {"actions": [SLACK], "browser": "Post it on x.com."}
    assert (row["widget_id"], row["replaces_schedule_id"]) == (None, None)

    plain = await propose(api_client, headers, agent)
    assert (await stored(api_engine, plain))["permissions"] == NOTHING


async def test_proposal_prunes_old_ones_of_the_agent(api_client, api_engine, user, agent):
    me, headers = user
    other_agent = await seed_agent(api_engine, me["id"], "Bob")
    stale = await schedule(api_engine, me, agent, status="proposed")
    recent = await schedule(api_engine, me, agent, status="proposed")
    old_active = await schedule(api_engine, me, agent)
    stale_elsewhere = await schedule(api_engine, me, other_agent, status="proposed")
    async with api_engine.begin() as conn:
        for schedule_id, days in ((stale, 8), (recent, 1), (old_active, 30), (stale_elsewhere, 8)):
            await conn.execute(
                text(
                    "UPDATE agent_schedules SET created_at = now() - :d * interval '1 day' "
                    "WHERE id = :i"
                ),
                {"d": days, "i": UUID(schedule_id)},
            )

    created = await propose(api_client, headers, agent)

    async with api_engine.connect() as conn:
        left = {str(r[0]) for r in await conn.execute(text("SELECT id FROM agent_schedules"))}
    assert left == {recent, old_active, stale_elsewhere, created}  # only a week-old card went


async def test_proposal_refuses_what_cannot_be_proposed(
    api_client, api_engine, user, agent, make_user
):
    me, headers = user
    path = f"/v1/agents/{agent}/schedule-proposals"
    other_agent = await seed_agent(api_engine, me["id"], "Bob")
    stranger = await make_user()
    stranger_agent = await seed_agent(api_engine, stranger["id"])
    elsewhere = await seed_widget(api_engine, me["id"], other_agent)
    inactive = await seed_widget(api_engine, me["id"], agent, status="proposed")
    theirs = await schedule(api_engine, stranger, stranger_agent)
    other_agents = await schedule(api_engine, me, other_agent)

    async def post(**over):
        return await api_client.post(path, headers=headers, json=proposal_body(**over))

    r = await post(rule={"kind": "once", "date": "2020-01-01", "time": "09:00"})
    assert (r.status_code, r.json()["code"]) == (400, "bad_schedule")
    assert r.json()["detail"] == "That time has already passed. Pick a time in the future."
    r = await post(timezone="Mars/Olympus")
    assert (r.status_code, r.json()["detail"]) == (400, "That timezone isn't recognized.")
    for widget_id in (elsewhere, inactive, str(uuid4())):  # not an active widget of this agent
        r = await post(widgetId=widget_id)
        assert (r.status_code, r.json()["code"]) == (400, "no_widget"), widget_id
    for replaced in (theirs, other_agents, str(uuid4())):
        r = await post(replacesScheduleId=replaced)
        assert (r.status_code, r.json()["code"]) == (404, "not_found"), replaced
    for bad in (
        {"title": ""},
        {"title": "x" * 121},
        {"brief": ""},
        {"brief": "x" * 4001},
        {"rule": {"kind": "yearly"}},
        {"timezone": "x" * 65},
        {"useBrowser": "yes"},
        {"permissions": {"actions": [{"action": "slack", "fixed": []}], "browser": None}},
        {"widgetId": "nope"},
    ):
        r = await post(**bad)
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request"), bad
    assert await count(api_engine) == 2  # only the two seeded active ones; nothing was proposed

    r = await api_client.post(
        f"/v1/agents/{stranger_agent}/schedule-proposals", headers=headers, json=proposal_body()
    )
    assert (r.status_code, r.json()["detail"]) == (404, "This agent no longer exists.")
    await assert_not_found_for_bad_ids(
        api_client,
        "POST",
        "/v1/agents/{id}/schedule-proposals",
        headers,
        stranger_agent,
        json=proposal_body(),
    )


async def test_proposal_for_an_active_widget_of_the_agent(api_client, api_engine, user, agent):
    me, headers = user
    widget = await seed_widget(api_engine, me["id"], agent)
    created = await propose(api_client, headers, agent, widgetId=widget)
    assert str((await stored(api_engine, created))["widget_id"]) == widget


async def test_room_limit_20(api_client, api_engine, user, agent):
    me, headers = user
    other_agent = await seed_agent(api_engine, me["id"], "Bob")
    seeded = await fill(api_engine, me, agent, 19)
    await schedule(api_engine, me, agent, status="finished")  # finished ones take no room
    await schedule(api_engine, me, agent, status="proposed")  # nor do proposals
    await fill(api_engine, me, other_agent, 30)  # nor do other agents' schedules
    path = f"/v1/agents/{agent}/schedule-proposals"

    first = await propose(api_client, headers, agent)  # room for the 20th
    last = await propose(api_client, headers, agent)
    r = await api_client.post(f"/v1/schedules/{first}/confirm", headers=headers, json=confirm())
    assert r.status_code == 200
    assert (
        await count(
            api_engine,
            "SELECT count(*) FROM agent_schedules WHERE status='active' AND agent_id = :a",
            a=UUID(agent),
        )
        == 20
    )

    full = await api_client.post(path, headers=headers, json=proposal_body())
    assert (full.status_code, full.json()) == (409, {"detail": FULL, "code": "limit_reached"})
    # a proposal that was made earlier is refused when it is confirmed, with the 400 of today
    r = await api_client.post(f"/v1/schedules/{last}/confirm", headers=headers, json=confirm())
    assert (r.status_code, r.json()) == (400, {"detail": FULL, "code": "limit_reached"})
    assert (await stored(api_engine, last))["status"] == "proposed"

    # one that replaces another needs no room, and neither does confirming it
    replacing = await propose(api_client, headers, agent, replacesScheduleId=seeded[0])
    r = await api_client.post(f"/v1/schedules/{replacing}/confirm", headers=headers, json=confirm())
    assert r.status_code == 200
    assert (
        await count(
            api_engine,
            "SELECT count(*) FROM agent_schedules WHERE status = 'active' AND agent_id = :a",
            a=UUID(agent),
        )
        == 20
    )
    # a delete makes room again
    gone = await api_client.delete(f"/v1/schedules/{first}", headers=headers)
    assert gone.status_code == 204
    await propose(api_client, headers, agent)


async def test_two_confirms_for_the_last_place_wait_for_the_agents_schedules(
    api_client, api_engine, user, agent
):
    """A test-owned transaction holds the agent's active schedules locked, so both confirms get
    past the first checks and wait on it. When it lets go one takes the last place, and the other
    finds the agent full."""
    me, headers = user
    await fill(api_engine, me, agent, 19)
    first = await propose(api_client, headers, agent)
    second = await propose(api_client, headers, agent)

    async with api_engine.connect() as holder:
        async with holder.begin():
            await holder.execute(
                text(
                    "SELECT id FROM agent_schedules WHERE agent_id = :a AND status = 'active' "
                    "FOR UPDATE"
                ),
                {"a": UUID(agent)},
            )
            requests = [
                asyncio.create_task(
                    api_client.post(f"/v1/schedules/{one}/confirm", headers=headers, json=confirm())
                )
                for one in (first, second)
            ]
            done, _ = await asyncio.wait(requests, timeout=1.5)
            assert not done, "the confirms did not wait for the agent's locked schedules"
        answers = await asyncio.wait_for(asyncio.gather(*requests), timeout=10)

    assert sorted(a.status_code for a in answers) == [200, 400]
    loser = next(a for a in answers if a.status_code == 400)
    assert loser.json() == {"detail": FULL, "code": "limit_reached"}
    assert (
        await count(api_engine, "SELECT count(*) FROM agent_schedules WHERE status = 'active'")
        == 20
    )


async def test_confirm_once(api_client, api_engine, user, agent):
    """A double click: one confirm wins with 200, the other is the 409 of today."""
    me, headers = user
    created = await propose(api_client, headers, agent)
    path = f"/v1/schedules/{created}/confirm"

    answers = await asyncio.gather(
        *(api_client.post(path, headers=headers, json=confirm()) for _ in range(2))
    )

    assert sorted(a.status_code for a in answers) == [200, 409]
    loser = next(a for a in answers if a.status_code == 409)
    assert loser.json() == {"detail": CONFIRMED, "code": "already_confirmed"}
    won = next(a for a in answers if a.status_code == 200).json()
    assert set(won) == {"schedule", "nextRunAt"} and set(won["schedule"]) == SCHEDULE_FIELDS
    assert won["schedule"]["id"] == created and won["schedule"]["status"] == "active"
    assert won["schedule"]["enabled"] is True
    assert won["nextRunAt"].startswith("2026-12-10T08:00:00")  # 10:00 UTC: tomorrow's 08:00
    row = await stored(api_engine, created)
    assert (row["status"], row["enabled"]) == ("active", True)
    again = await api_client.post(path, headers=headers, json=confirm())
    assert (again.status_code, again.json()["detail"]) == (409, CONFIRMED)


async def test_two_confirms_of_one_proposal_wait_for_it_and_one_wins(
    api_client, api_engine, user, agent
):
    """The deterministic double click: a test-owned transaction holds the proposal's row, so
    both confirms get past the first checks and wait; when it lets go the proposal is taken
    once and the other confirm is 409."""
    me, headers = user
    created = await propose(api_client, headers, agent)
    path = f"/v1/schedules/{created}/confirm"

    async with api_engine.connect() as holder:
        async with holder.begin():
            await holder.execute(
                text("SELECT id FROM agent_schedules WHERE id = :i FOR UPDATE"),
                {"i": UUID(created)},
            )
            requests = [
                asyncio.create_task(api_client.post(path, headers=headers, json=confirm()))
                for _ in range(2)
            ]
            done, _ = await asyncio.wait(requests, timeout=1.5)
            assert not done, "the confirms did not wait for the proposal"
        answers = await asyncio.wait_for(asyncio.gather(*requests), timeout=10)

    assert sorted(a.status_code for a in answers) == [200, 409]
    loser = next(a for a in answers if a.status_code == 409)
    assert loser.json() == {"detail": CONFIRMED, "code": "already_confirmed"}
    assert (
        await count(api_engine, "SELECT count(*) FROM agent_schedules WHERE status='active'") == 1
    )


async def test_confirm_takes_the_form_values(api_client, api_engine, user, agent):
    me, headers = user
    widget = await seed_widget(api_engine, me["id"], agent)
    created = await propose(api_client, headers, agent, isPrivate=True)
    r = await api_client.post(
        f"/v1/schedules/{created}/confirm",
        headers=headers,
        json=confirm(
            title="  Evening report ",
            brief=" Read it. ",
            rule={"kind": "daily", "times": ["21:00", "06:00", "06:00"]},
            timezone="Europe/Berlin",
            useBrowser=True,
            widgetId=widget,
        ),
    )
    assert r.status_code == 200, r.text
    row = await stored(api_engine, created)
    assert (row["title"], row["brief"]) == ("Evening report", "Read it.")
    assert (row["rule"], row["timezone"], row["use_browser"]) == (TWICE, "Europe/Berlin", True)
    assert str(row["widget_id"]) == widget
    assert row["private_brief"] is True  # what the brief was set to stays
    assert row["due_since"] > LONG_AGO and row["status"] == "active"
    assert r.json()["schedule"]["rule"] == TWICE
    # 10:00 UTC is 11:00 in Berlin: the next 21:00 there is 20:00 UTC
    assert r.json()["nextRunAt"].startswith("2026-12-09T20:00:00")


async def test_confirm_narrows_permissions(api_client, api_engine, user, agent):
    me, headers = user
    offered = {"actions": [SLACK], "browser": "Post it on x.com."}
    created = await propose(api_client, headers, agent, useBrowser=True, permissions=offered)
    path = f"/v1/schedules/{created}/confirm"

    added = {"actions": [SLACK, {"action": "GMAIL_SEND_EMAIL", "fixed": []}], "browser": None}
    r = await api_client.post(path, headers=headers, json=confirm(permissions=added))
    assert (r.status_code, r.json()) == (400, {"detail": NOT_OFFERED, "code": "bad_permissions"})
    empty = {"actions": [{"action": SLACK["action"], "fixed": [{"name": "channel", "value": " "}]}]}
    r = await api_client.post(
        path, headers=headers, json=confirm(permissions={**empty, "browser": None})
    )
    assert (r.status_code, r.json()["detail"]) == (400, FILL_IN)
    assert (await stored(api_engine, created))["status"] == "proposed"  # nothing was taken

    # filled in and trimmed; the browser sentence is kept as edited
    sent = {
        "actions": [
            {"action": "SLACK_SEND_MESSAGE", "fixed": [{"name": "channel", "value": " #ops "}]}
        ],
        "browser": "  Post the summary.  ",
    }
    r = await api_client.post(
        path, headers=headers, json=confirm(useBrowser=True, permissions=sent)
    )
    assert r.status_code == 200, r.text
    assert (await stored(api_engine, created))["permissions"] == {
        "actions": [
            {"action": "SLACK_SEND_MESSAGE", "fixed": [{"name": "channel", "value": "#ops"}]}
        ],
        "browser": "Post the summary.",
    }


async def test_confirm_can_only_keep_switch_off_or_fill_in(api_client, api_engine, user, agent):
    me, headers = user
    offered = {"actions": [SLACK], "browser": "Post it on x.com."}
    keep = await propose(api_client, headers, agent, useBrowser=True, permissions=offered)
    # an argument the form leaves out keeps the offered value; actions and the browser can go
    r = await api_client.post(
        f"/v1/schedules/{keep}/confirm",
        headers=headers,
        json=confirm(
            useBrowser=True,
            permissions={
                "actions": [{"action": "SLACK_SEND_MESSAGE", "fixed": []}],
                "browser": None,
            },
        ),
    )
    assert r.status_code == 200
    assert (await stored(api_engine, keep))["permissions"] == {"actions": [SLACK], "browser": None}

    off = await propose(api_client, headers, agent, useBrowser=True, permissions=offered)
    r = await api_client.post(
        f"/v1/schedules/{off}/confirm", headers=headers, json=confirm(useBrowser=True)
    )
    assert r.status_code == 200
    assert (await stored(api_engine, off))["permissions"] == NOTHING

    # a browser sentence the agent didn't offer can't be added; and without the browser it goes
    none_offered = await propose(api_client, headers, agent, useBrowser=True)
    r = await api_client.post(
        f"/v1/schedules/{none_offered}/confirm",
        headers=headers,
        json=confirm(useBrowser=True, permissions={"actions": [], "browser": "Buy it."}),
    )
    assert r.status_code == 200
    assert (await stored(api_engine, none_offered))["permissions"] == NOTHING

    no_browser = await propose(api_client, headers, agent, useBrowser=True, permissions=offered)
    r = await api_client.post(
        f"/v1/schedules/{no_browser}/confirm",
        headers=headers,
        json=confirm(useBrowser=False, permissions={"actions": [], "browser": "Post it."}),
    )
    assert r.status_code == 200
    assert (await stored(api_engine, no_browser))["permissions"] == NOTHING


async def test_confirm_replaces_old_schedule(api_client, api_engine, user, agent):
    me, headers = user
    old = await schedule(api_engine, me, agent, title="Old")
    other = await schedule(api_engine, me, agent, title="Other")
    task = await seed_task(api_engine, me["id"], agent, source="schedule", schedule_id=UUID(old))
    created = await propose(api_client, headers, agent, replacesScheduleId=old)

    r = await api_client.post(f"/v1/schedules/{created}/confirm", headers=headers, json=confirm())

    assert r.status_code == 200
    async with api_engine.connect() as conn:
        left = {str(x[0]) for x in await conn.execute(text("SELECT id FROM agent_schedules"))}
    assert left == {created, other}  # the old one is gone, nothing else is touched
    # its past runs stay in the history
    assert (
        await count(
            api_engine,
            "SELECT count(*) FROM agent_tasks WHERE id = :t AND schedule_id IS NULL",
            t=UUID(task),
        )
        == 1
    )


async def test_confirm_does_not_replace_what_it_does_not_replace(
    api_client, api_engine, user, agent
):
    me, headers = user
    old = await schedule(api_engine, me, agent, status="finished")
    created = await propose(api_client, headers, agent, replacesScheduleId=old)
    r = await api_client.post(f"/v1/schedules/{created}/confirm", headers=headers, json=confirm())
    assert r.status_code == 200
    assert (await stored(api_engine, old))["status"] == "finished"  # only an active one goes


async def test_a_failed_confirm_keeps_the_schedule_it_would_replace(
    api_client, api_engine, user, agent
):
    me, headers = user
    old = await schedule(api_engine, me, agent)
    created = await propose(api_client, headers, agent, replacesScheduleId=old)
    r = await api_client.post(
        f"/v1/schedules/{created}/confirm",
        headers=headers,
        json=confirm(permissions={"actions": [SLACK], "browser": None}),
    )
    assert r.status_code == 400
    assert (await stored(api_engine, old))["status"] == "active"
    assert (await stored(api_engine, created))["status"] == "proposed"


async def test_confirm_refuses_what_cannot_be_confirmed(
    api_client, api_engine, user, agent, make_user
):
    me, headers = user
    other_agent = await seed_agent(api_engine, me["id"], "Bob")
    created = await propose(api_client, headers, agent)
    path = f"/v1/schedules/{created}/confirm"
    elsewhere = await seed_widget(api_engine, me["id"], other_agent)
    inactive = await seed_widget(api_engine, me["id"], agent, status="proposed")

    past = {"kind": "once", "date": "2020-01-01", "time": "09:00"}
    r = await api_client.post(path, headers=headers, json=confirm(rule=past))
    assert (r.status_code, r.json()["code"]) == (400, "bad_schedule")
    r = await api_client.post(path, headers=headers, json=confirm(timezone="Mars/Olympus"))
    assert (r.status_code, r.json()["detail"]) == (400, "That timezone isn't recognized.")
    for widget_id in (elsewhere, inactive, str(uuid4())):
        r = await api_client.post(path, headers=headers, json=confirm(widgetId=widget_id))
        assert (r.status_code, r.json()) == (400, {"detail": NO_WIDGET, "code": "no_widget"})
    for bad in (
        {"title": "  "},
        {"brief": ""},
        {"timezone": "x" * 65},
        {"rule": {"kind": "weekly", "days": [7], "time": "08:00"}},
        {"widgetId": "nope"},
        {"permissions": {"actions": [], "browser": "x" * 301}},
    ):
        r = await api_client.post(path, headers=headers, json=confirm(**bad))
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request"), bad
    for body in ({}, {"answer": "maybe"}, {"answer": "confirm"}):
        r = await api_client.post(path, headers=headers, json=body)
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request"), body
    assert (await stored(api_engine, created))["status"] == "proposed"

    gone = await api_client.post(
        f"/v1/schedules/{uuid4()}/confirm", headers=headers, json=confirm()
    )
    assert (gone.status_code, gone.json()) == (404, {"detail": EXPIRED, "code": "not_found"})


async def test_confirm_after_an_answer_says_so(api_client, api_engine, user, agent):
    me, headers = user
    declined = await propose(api_client, headers, agent)
    r = await api_client.post(
        f"/v1/schedules/{declined}/confirm", headers=headers, json={"answer": "decline"}
    )
    assert (r.status_code, r.json()) == (200, {"declined": True})
    assert (await stored(api_engine, declined))["status"] == "declined"
    r = await api_client.post(f"/v1/schedules/{declined}/confirm", headers=headers, json=confirm())
    assert (r.status_code, r.json()) == (
        409,
        {"detail": TURNED_DOWN, "code": "already_declined"},
    )

    confirmed = await schedule(api_engine, me, agent)
    r = await api_client.post(f"/v1/schedules/{confirmed}/confirm", headers=headers, json=confirm())
    assert (r.status_code, r.json()["detail"]) == (409, CONFIRMED)


async def test_decline_changes_only_a_waiting_proposal(api_client, api_engine, user, agent):
    me, headers = user
    waiting = await propose(api_client, headers, agent)
    active = await schedule(api_engine, me, agent)
    for one in (waiting, waiting, active):  # turning down twice, or a confirmed one, is no error
        r = await api_client.post(
            f"/v1/schedules/{one}/confirm", headers=headers, json={"answer": "decline"}
        )
        assert (r.status_code, r.json()) == (200, {"declined": True})
    assert (await stored(api_engine, waiting))["status"] == "declined"
    assert (await stored(api_engine, active))["status"] == "active"


async def test_get_and_list(api_client, api_engine, user, agent, make_user):
    me, headers = user
    other_agent = await seed_agent(api_engine, me["id"], "Bob")
    older = await schedule(api_engine, me, agent, title="Older")
    newer = await schedule(api_engine, me, agent, title="Newer", enabled=False)
    await schedule(api_engine, me, agent, status="finished")
    await schedule(api_engine, me, agent, status="proposed")
    await schedule(api_engine, me, other_agent)
    async with api_engine.begin() as conn:
        await conn.execute(
            text("UPDATE agent_schedules SET created_at = now() - interval '1 day' WHERE id = :i"),
            {"i": UUID(older)},
        )

    r = await api_client.get(f"/v1/agents/{agent}/schedules?status=active", headers=headers)
    assert r.status_code == 200
    assert [s["id"] for s in r.json()] == [newer, older]  # paused ones count; newest first
    assert all(set(s) == SCHEDULE_FIELDS for s in r.json())
    assert [
        s["id"]
        for s in (await api_client.get(f"/v1/agents/{agent}/schedules", headers=headers)).json()
    ] == [newer, older]
    bad = await api_client.get(f"/v1/agents/{agent}/schedules?status=finished", headers=headers)
    assert bad.status_code == 422

    one = (await api_client.get(f"/v1/schedules/{newer}", headers=headers)).json()
    assert one["title"] == "Newer" and one["enabled"] is False and one["rule"] == RULE
    assert one["permissions"] == NOTHING and one["status"] == "active"
    proposed = await propose(api_client, headers, agent)  # any status is readable
    got = (await api_client.get(f"/v1/schedules/{proposed}", headers=headers)).json()
    assert (got["status"], got["replacesScheduleId"]) == ("proposed", None)


async def test_edit_pause_resume_rules(api_client, api_engine, user, agent):
    me, headers = user
    one = await schedule(api_engine, me, agent, due_since=SEEDED_DUE)
    path = f"/v1/schedules/{one}"

    r = await api_client.patch(path, headers=headers, json={"enabled": False})
    assert r.status_code == 200 and set(r.json()) == SCHEDULE_FIELDS
    assert r.json()["enabled"] is False
    row = await stored(api_engine, one)
    assert (row["enabled"], row["due_since"]) == (False, SEEDED_DUE)  # pausing doesn't move it
    again = await api_client.patch(path, headers=headers, json={"enabled": False})
    assert again.status_code == 200

    r = await api_client.patch(path, headers=headers, json={"enabled": True})
    assert r.status_code == 200 and r.json()["enabled"] is True
    resumed = await stored(api_engine, one)
    assert resumed["enabled"] is True and resumed["due_since"] > SEEDED_DUE  # counts from now
    kept = resumed["due_since"]
    r = await api_client.patch(path, headers=headers, json={"enabled": True})  # already running
    assert r.status_code == 200 and (await stored(api_engine, one))["due_since"] == kept

    # a one-time schedule whose time has passed can't be resumed
    gone_by = await schedule(
        api_engine,
        me,
        agent,
        enabled=False,
        rule={"kind": "once", "date": "2026-12-01", "time": "09:00"},
    )
    r = await api_client.patch(f"/v1/schedules/{gone_by}", headers=headers, json={"enabled": True})
    assert (r.status_code, r.json()) == (409, {"detail": PASSED, "code": "time_passed"})
    assert (await stored(api_engine, gone_by))["enabled"] is False
    r = await api_client.patch(f"/v1/schedules/{gone_by}", headers=headers, json={"enabled": False})
    assert r.status_code == 200  # pausing one is fine

    # a finished one can't be paused or resumed, only edited
    finished = await schedule(api_engine, me, agent, status="finished")
    for enabled in (True, False):
        r = await api_client.patch(
            f"/v1/schedules/{finished}", headers=headers, json={"enabled": enabled}
        )
        assert (r.status_code, r.json()) == (409, {"detail": FINISHED, "code": "finished"})


async def test_edit_rules(api_client, api_engine, user, agent):
    me, headers = user
    widget = await seed_widget(api_engine, me["id"], agent)
    one = await schedule(
        api_engine,
        me,
        agent,
        due_since=SEEDED_DUE,
        enabled=False,
        private_brief=True,
        permissions={"actions": [SLACK], "browser": "Post it."},
        use_browser=True,
    )
    path = f"/v1/schedules/{one}"

    # only the words change: the next run still counts from where it did
    r = await api_client.patch(
        path,
        headers=headers,
        json=edits(
            title="New title",
            brief="New brief.",
            useBrowser=True,
            widgetId=widget,
            permissions={"actions": [SLACK], "browser": "Post it."},
        ),
    )
    assert r.status_code == 200 and set(r.json()) == SCHEDULE_FIELDS
    row = await stored(api_engine, one)
    assert (row["title"], row["brief"], str(row["widget_id"])) == (
        "New title",
        "New brief.",
        widget,
    )
    assert (row["due_since"], row["enabled"], row["private_brief"]) == (SEEDED_DUE, False, True)
    assert row["status"] == "active"

    # moving the times counts from now, and the lists come out in order
    r = await api_client.patch(
        path,
        headers=headers,
        json=edits(
            rule={"kind": "daily", "times": ["21:00", "06:00", "06:00"]},
            useBrowser=True,
            permissions={"actions": [], "browser": None},
        ),
    )
    assert r.status_code == 200 and r.json()["rule"] == TWICE
    row = await stored(api_engine, one)
    assert (row["rule"], row["due_since"] > SEEDED_DUE) == (TWICE, True)
    assert row["permissions"] == NOTHING and row["widget_id"] is None

    # so does a new timezone
    async with api_engine.begin() as conn:
        await conn.execute(
            text("UPDATE agent_schedules SET due_since = :d WHERE id = :i"),
            {"d": SEEDED_DUE, "i": UUID(one)},
        )
    r = await api_client.patch(path, headers=headers, json=edits(rule=TWICE, timezone="Asia/Tokyo"))
    assert r.status_code == 200
    assert (await stored(api_engine, one))["due_since"] > SEEDED_DUE


async def test_edit_without_the_browser_drops_its_sentence(api_client, api_engine, user, agent):
    me, headers = user
    one = await schedule(
        api_engine, me, agent, permissions={"actions": [], "browser": "Post it."}, use_browser=True
    )
    r = await api_client.patch(
        f"/v1/schedules/{one}",
        headers=headers,
        json=edits(useBrowser=False, permissions={"actions": [], "browser": "Post it."}),
    )
    assert r.status_code == 200
    row = await stored(api_engine, one)
    assert (row["use_browser"], row["permissions"]) == (False, NOTHING)


async def test_edit_brings_a_finished_schedule_back(api_client, api_engine, user, agent):
    me, headers = user
    one = await schedule(
        api_engine,
        me,
        agent,
        status="finished",
        due_since=SEEDED_DUE,
        rule={"kind": "once", "date": "2026-12-01", "time": "09:00"},
    )
    path = f"/v1/schedules/{one}"
    past = {"kind": "once", "date": "2026-12-02", "time": "09:00"}
    r = await api_client.patch(path, headers=headers, json=edits(rule=past))
    assert (r.status_code, r.json()["code"]) == (400, "bad_schedule")
    assert (await stored(api_engine, one))["status"] == "finished"

    later = {"kind": "once", "date": "2026-12-20", "time": "09:00"}
    r = await api_client.patch(path, headers=headers, json=edits(rule=later))
    assert r.status_code == 200 and r.json()["status"] == "active"
    row = await stored(api_engine, one)
    assert (row["status"], row["rule"]) == ("active", later)
    assert row["due_since"] > SEEDED_DUE


async def test_edit_refuses_what_cannot_be_edited(api_client, api_engine, user, agent):
    me, headers = user
    other_agent = await seed_agent(api_engine, me["id"], "Bob")
    one = await schedule(api_engine, me, agent, permissions={"actions": [SLACK], "browser": None})
    elsewhere = await seed_widget(api_engine, me["id"], other_agent)
    path = f"/v1/schedules/{one}"
    before = await stored(api_engine, one)

    r = await api_client.patch(path, headers=headers, json=edits(timezone="Mars/Olympus"))
    assert (r.status_code, r.json()["code"]) == (400, "bad_schedule")
    r = await api_client.patch(path, headers=headers, json=edits(widgetId=elsewhere))
    assert (r.status_code, r.json()) == (400, {"detail": NO_WIDGET, "code": "no_widget"})
    added = {"actions": [{"action": "GMAIL_SEND_EMAIL", "fixed": []}], "browser": None}
    r = await api_client.patch(path, headers=headers, json=edits(permissions=added))
    assert (r.status_code, r.json()["detail"]) == (400, NOT_OFFERED)
    blank = {
        "actions": [{"action": "SLACK_SEND_MESSAGE", "fixed": [{"name": "channel", "value": ""}]}],
        "browser": None,
    }
    r = await api_client.patch(path, headers=headers, json=edits(permissions=blank))
    assert (r.status_code, r.json()["detail"]) == (400, FILL_IN)
    for body in ({}, {"enabled": "yes"}, {"title": "x"}, edits(title="")):
        r = await api_client.patch(path, headers=headers, json=body)
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request"), body
    assert await stored(api_engine, one) == before

    # a proposal is not a schedule yet: it is confirmed on its card, not edited
    proposed = await schedule(api_engine, me, agent, status="proposed")
    for body in ({"enabled": False}, edits()):
        r = await api_client.patch(f"/v1/schedules/{proposed}", headers=headers, json=body)
        assert (r.status_code, r.json()) == (404, {"detail": GONE, "code": "not_found"})


async def test_enabled_wins_over_the_rest_of_the_body(api_client, api_engine, user, agent):
    me, headers = user
    one = await schedule(api_engine, me, agent)
    r = await api_client.patch(
        f"/v1/schedules/{one}", headers=headers, json={**edits(title="Other"), "enabled": False}
    )
    assert r.status_code == 200
    row = await stored(api_engine, one)
    assert (row["enabled"], row["title"]) == (False, "Morning report")


async def test_delete_removes_confirmed_schedules_and_keeps_their_runs(
    api_client, api_engine, user, agent, make_user
):
    me, headers = user
    active = await schedule(api_engine, me, agent)
    finished = await schedule(api_engine, me, agent, status="finished")
    proposed = await schedule(api_engine, me, agent, status="proposed")
    task = await seed_task(api_engine, me["id"], agent, source="schedule", schedule_id=UUID(active))
    stranger = await make_user()
    theirs = await schedule(api_engine, stranger, await seed_agent(api_engine, stranger["id"]))

    r = await api_client.delete(f"/v1/schedules/{active}", headers=headers)
    assert (r.status_code, r.content) == (204, b"")
    assert (
        await api_client.delete(f"/v1/schedules/{finished}", headers=headers)
    ).status_code == 204
    again = await api_client.delete(f"/v1/schedules/{active}", headers=headers)
    assert (again.status_code, again.json()["detail"]) == (404, GONE)
    for not_confirmed in (proposed, theirs):
        r = await api_client.delete(f"/v1/schedules/{not_confirmed}", headers=headers)
        assert r.status_code == 404
    assert await count(api_engine) == 2
    assert (
        await count(
            api_engine,
            "SELECT count(*) FROM agent_tasks WHERE id = :t AND schedule_id IS NULL",
            t=UUID(task),
        )
        == 1
    )


async def test_malformed_and_foreign_ids_are_404(api_client, api_engine, user, make_user):
    me, headers = user
    stranger = await make_user()
    stranger_agent = await seed_agent(api_engine, stranger["id"])
    foreign = await schedule(api_engine, stranger, stranger_agent)
    foreign_proposal = await schedule(api_engine, stranger, stranger_agent, status="proposed")
    before = await stored(api_engine, foreign)

    for method, template, body, message in (
        ("GET", "/v1/schedules/{id}", None, GONE),
        ("PATCH", "/v1/schedules/{id}", {"enabled": False}, GONE),
        ("PATCH", "/v1/schedules/{id}", edits(), GONE),
        ("DELETE", "/v1/schedules/{id}", None, GONE),
        ("POST", "/v1/schedules/{id}/confirm", {"answer": "decline"}, EXPIRED),
        ("POST", "/v1/schedules/{id}/confirm", confirm(), EXPIRED),
        ("POST", "/v1/schedules/{id}/run", None, GONE),
        ("GET", "/v1/agents/{id}/schedules", None, "This agent no longer exists."),
        ("GET", "/v1/agents/{id}/scheduling", None, "This agent no longer exists."),
    ):
        target = stranger_agent if "/agents/" in template else foreign
        await assert_not_found_for_bad_ids(api_client, method, template, headers, target, json=body)
        r = await api_client.request(method, template.format(id=target), headers=headers, json=body)
        assert r.json() == {"detail": message, "code": "not_found"}, (method, template, r.text)
    r = await api_client.post(
        f"/v1/schedules/{foreign_proposal}/confirm", headers=headers, json=confirm()
    )
    assert r.status_code == 404
    assert await stored(api_engine, foreign) == before  # nothing of theirs changed
    assert (await stored(api_engine, foreign_proposal))["status"] == "proposed"
    assert await count(api_engine) == 2


# ---- the panel's view ----

WIDGET_VIEW = {"id", "title", "rule", "timezone", "enabled", "nextRunAt", "lastRun", "running"}
TASK_VIEW = WIDGET_VIEW | {
    "brief",
    "useBrowser",
    "permissions",
    "widgetId",
    "widgetTitle",
    "finished",
}
RUN_VIEW = {
    "id",
    "title",
    "kind",
    "status",
    "result",
    "error",
    "createdAt",
    "duration",
    "usedBrowser",
    "actionsTaken",
}


async def task_at(engine, owner: dict, agent_id: str, minutes_ago: int, **over) -> str:
    created = FROZEN - timedelta(minutes=minutes_ago)
    return await seed_task(engine, owner["id"], agent_id, created_at=created, **over)


async def test_scheduling_view_matches_ts_shape(api_client, api_engine, user, agent):
    me, headers = user
    widget = await seed_widget(
        api_engine,
        me["id"],
        agent,
        title="Sales",
        **SHOWN,
        schedule={"kind": "daily", "times": ["08:00", "18:00"]},
        timezone="Europe/Berlin",
    )
    await seed_widget(api_engine, me["id"], agent, title="Snapshot", refresh_brief=None, **SHOWN)
    live = await schedule(
        api_engine, me, agent, title="Live", widget_id=UUID(widget), timezone="Europe/Berlin"
    )
    await schedule(api_engine, me, agent, title="Paused", enabled=False)
    await schedule(api_engine, me, agent, title="Done", status="finished")
    await schedule(api_engine, me, agent, title="Not yet", status="proposed")
    await task_at(
        api_engine,
        me,
        agent,
        50,
        source="widget",
        widget_id=UUID(widget),
        status="succeeded",
        result="ok",
        finished_at=FROZEN - timedelta(minutes=49),
    )
    await task_at(
        api_engine,
        me,
        agent,
        30,
        source="schedule",
        schedule_id=UUID(live),
        status="failed",
        error="boom",
        finished_at=FROZEN - timedelta(minutes=29),
        used_browser=True,
        actions_taken=[{"app": "Slack", "action": "send", "fields": [], "ok": True, "error": None}],
    )
    await task_at(
        api_engine, me, agent, 5, source="schedule", schedule_id=UUID(live), status="running"
    )
    await task_at(api_engine, me, agent, 3, source="chat", status="running")  # not a scheduled run

    r = await api_client.get(f"/v1/agents/{agent}/scheduling", headers=headers)
    assert r.status_code == 200
    view = r.json()
    assert set(view) == {"widgets", "tasks", "runs", "hasMoreRuns"}
    assert view["hasMoreRuns"] is False

    assert [w["title"] for w in view["widgets"]] == ["Sales"]  # only widgets that update
    sales = view["widgets"][0]
    assert set(sales) == WIDGET_VIEW
    assert sales["rule"] == {"kind": "daily", "times": ["08:00", "18:00"]}
    assert sales["lastRun"]["status"] == "succeeded"
    assert sales["lastRun"]["at"].startswith("2026-12-09T09:11:00")  # when it finished
    assert (sales["running"], sales["enabled"], sales["timezone"]) == (False, True, "Europe/Berlin")
    assert sales["nextRunAt"].startswith("2026-12-09T17:00:00")

    tasks_by_title = {t["title"]: t for t in view["tasks"]}
    assert set(tasks_by_title) == {"Live", "Paused", "Done"}  # proposals are not tasks
    assert all(set(t) == TASK_VIEW for t in view["tasks"])
    task = tasks_by_title["Live"]
    assert (task["widgetId"], task["widgetTitle"], task["finished"]) == (widget, "Sales", False)
    assert (task["running"], task["lastRun"]["status"]) == (True, "running")
    assert task["lastRun"]["at"].startswith("2026-12-09T09:55:00")  # not finished: when it began
    assert task["nextRunAt"].startswith("2026-12-10T07:00:00")  # 08:00 in Berlin
    assert task["permissions"] == NOTHING and task["useBrowser"] is True
    assert (tasks_by_title["Paused"]["nextRunAt"], tasks_by_title["Paused"]["enabled"]) == (
        None,
        False,
    )
    assert (tasks_by_title["Done"]["nextRunAt"], tasks_by_title["Done"]["finished"]) == (None, True)
    assert (
        tasks_by_title["Paused"]["lastRun"] is None and tasks_by_title["Paused"]["running"] is False
    )

    assert [run["kind"] for run in view["runs"]] == ["task", "task", "widget"]  # newest first
    assert all(set(run) == RUN_VIEW for run in view["runs"])
    failed = view["runs"][1]
    assert (failed["status"], failed["error"], failed["result"]) == ("failed", "boom", None)
    assert (failed["duration"], failed["usedBrowser"]) == ("1m 00s", True)
    assert failed["actionsTaken"] == [
        {"app": "Slack", "action": "send", "fields": [], "ok": True, "error": None}
    ]
    assert view["runs"][2]["duration"] == "1m 00s" and view["runs"][0]["duration"] is None
    assert view["runs"][2]["createdAt"].startswith("2026-12-09T09:10:00")


async def test_scheduling_view_pages_the_history(api_client, api_engine, user, agent):
    me, headers = user
    for minutes in range(5):
        await task_at(api_engine, me, agent, minutes, source="widget", status="succeeded")

    async def view(query: str = ""):
        r = await api_client.get(f"/v1/agents/{agent}/scheduling{query}", headers=headers)
        assert r.status_code == 200, r.text
        return r.json()

    assert (len((await view())["runs"]), (await view())["hasMoreRuns"]) == (5, False)
    three = await view("?runs=3")
    assert (len(three["runs"]), three["hasMoreRuns"]) == (3, True)
    exact = await view("?runs=5")
    assert (len(exact["runs"]), exact["hasMoreRuns"]) == (5, False)
    assert (await view("?runs=200"))["hasMoreRuns"] is False
    for bad in ("0", "201", "-1", "many"):
        r = await api_client.get(f"/v1/agents/{agent}/scheduling?runs={bad}", headers=headers)
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request"), bad


async def test_scheduling_view_shows_only_this_agents_and_this_users_runs(
    api_client, api_engine, user, agent, make_user
):
    me, headers = user
    other_agent = await seed_agent(api_engine, me["id"], "Bob")
    stranger = await make_user()
    await task_at(api_engine, me, other_agent, 1, source="widget", status="succeeded")
    await task_at(
        api_engine,
        stranger,
        await seed_agent(api_engine, stranger["id"]),
        1,
        source="widget",
        status="succeeded",
    )
    await schedule(api_engine, me, other_agent)
    view = (await api_client.get(f"/v1/agents/{agent}/scheduling", headers=headers)).json()
    assert (view["widgets"], view["tasks"], view["runs"]) == ([], [], [])


async def test_scheduling_get_is_a_pure_read(api_client, api_engine, user, agent):
    """A schedule that is due is not started by looking at the panel: the worker does that."""
    me, headers = user
    widget = await seed_widget(api_engine, me["id"], agent, schedule=RULE, last_run_at=LONG_AGO)
    due = await schedule(api_engine, me, agent, due_since=LONG_AGO, widget_id=UUID(widget))
    once = await schedule(
        api_engine,
        me,
        agent,
        due_since=LONG_AGO,
        rule={"kind": "once", "date": "2026-12-09", "time": "09:00"},
    )
    snapshot = [await stored(api_engine, one) for one in (due, once)]
    async with api_engine.connect() as conn:
        widget_before = [
            dict(r) for r in (await conn.execute(text("SELECT * FROM widgets"))).mappings()
        ]

    for _ in range(2):
        r = await api_client.get(f"/v1/agents/{agent}/scheduling", headers=headers)
        assert r.status_code == 200
        assert {t["running"] for t in r.json()["tasks"]} == {False}
        assert (
            await api_client.get(f"/v1/agents/{agent}/schedules", headers=headers)
        ).status_code == 200
        assert (await api_client.get(f"/v1/schedules/{due}", headers=headers)).status_code == 200

    assert await count(api_engine, "SELECT count(*) FROM agent_tasks") == 0
    assert [await stored(api_engine, one) for one in (due, once)] == snapshot
    async with api_engine.connect() as conn:
        rows = [dict(r) for r in (await conn.execute(text("SELECT * FROM widgets"))).mappings()]
        assert rows == widget_before


async def test_an_unreadable_schedule_is_left_out_and_404(api_client, api_engine, user, agent):
    me, headers = user
    good = await schedule(api_engine, me, agent)
    bad = await schedule(api_engine, me, agent, rule={"kind": "yearly"})
    with capture_logs() as logs:
        listed = (await api_client.get(f"/v1/agents/{agent}/schedules", headers=headers)).json()
        view = (await api_client.get(f"/v1/agents/{agent}/scheduling", headers=headers)).json()
        r = await api_client.get(f"/v1/schedules/{bad}", headers=headers)
    assert [s["id"] for s in listed] == [good]
    assert [t["id"] for t in view["tasks"]] == [good]
    assert (r.status_code, r.json()["detail"]) == (404, GONE)
    assert any(e["event"] == "schedule_unreadable" for e in logs)


async def test_scheduling_with_a_timezone_the_server_does_not_know(
    api_client, api_engine, user, agent
):
    me, headers = user
    await schedule(api_engine, me, agent, timezone="Mars/Olympus")
    r = await api_client.get(f"/v1/agents/{agent}/scheduling", headers=headers)
    assert r.status_code == 200 and r.json()["tasks"][0]["nextRunAt"] is None


# ---- locks ----


async def test_confirm_and_update_now_for_one_widget_queue_behind_the_same_lock(
    api_client, api_engine, user, agent, api_app
):
    """Confirming a task for a widget and the widget's update claim take the agent, then the widget,
    and the task after: a test-owned transaction holds the widget, both queue up behind it, and
    when it lets go neither deadlocks and the update is queued once."""
    me, headers = user
    widget = await seed_widget(api_engine, me["id"], agent, schedule=RULE, last_run_at=LONG_AGO)
    created = await propose(api_client, headers, agent, widgetId=widget)
    path = f"/v1/schedules/{created}/confirm"

    api_app.state.runtime.jobs = Kicks()
    with capture_logs() as logs:
        async with api_engine.connect() as holder:
            async with holder.begin():
                await holder.execute(
                    text("SELECT id FROM widgets WHERE id = :i FOR UPDATE"), {"i": UUID(widget)}
                )
                confirming = asyncio.create_task(
                    api_client.post(path, headers=headers, json=confirm(widgetId=widget))
                )
                refresh = asyncio.create_task(
                    api_client.post(f"/v1/widgets/{widget}/refresh", headers=headers)
                )
                done, _ = await asyncio.wait({confirming, refresh}, timeout=1.5)
                assert not done, "a request did not wait for the locked widget"
            answers = await asyncio.wait_for(asyncio.gather(confirming, refresh), timeout=10)

    assert [a.status_code for a in answers] == [200, 202]
    assert await count(api_engine, "SELECT count(*) FROM agent_tasks") == 1
    assert [e for e in logs if e["log_level"] == "error"] == []


FINISHED_RUN = {
    "result": "Done.",
    "usedBrowser": False,
    "touchedPrivateData": False,
    "actionsTaken": [],
}


async def test_a_run_finishing_and_a_replacing_confirm_for_one_widget_do_not_deadlock(
    api_client, api_engine, user, agent, api_app
):
    """The run finisher takes the agent, then the widget it will queue an update of, and only then
    its own task row, like every other claimer. A test-owned transaction holds the old run's task
    row; the finish queues up behind it first, then a confirm that replaces that schedule and feeds
    the same widget. When the holder lets go the finish goes first and the confirm second: neither
    is a deadlock (the confirm holds the widget and then clears the task's schedule)."""
    me, headers = user
    widget = await seed_widget(api_engine, me["id"], agent, schedule=RULE)
    old = await schedule(api_engine, me, agent, widget_id=UUID(widget))
    run = await seed_task(
        api_engine, me["id"], agent, source="schedule", schedule_id=UUID(old), status="running"
    )
    created = await propose(api_client, headers, agent, widgetId=widget, replacesScheduleId=old)
    api_app.state.runtime.jobs = Kicks()

    with capture_logs() as logs:
        async with api_engine.connect() as holder:
            async with holder.begin():
                await holder.execute(
                    text("SELECT id FROM agent_tasks WHERE id = :i FOR UPDATE"), {"i": UUID(run)}
                )
                finishing = asyncio.create_task(
                    api_client.post(
                        f"/v1/tasks/{run}/finish",
                        headers=run_headers(me["id"], agent, run),
                        json=FINISHED_RUN,
                    )
                )
                await asyncio.sleep(1.5)  # the finish is queued behind the holder
                confirming = asyncio.create_task(
                    api_client.post(
                        f"/v1/schedules/{created}/confirm",
                        headers=headers,
                        json=confirm(widgetId=widget),
                    )
                )
                done, _ = await asyncio.wait({finishing, confirming}, timeout=1.5)
                assert not done, "a request did not wait"
            answers = await asyncio.wait_for(
                asyncio.gather(finishing, confirming, return_exceptions=True), timeout=20
            )

    assert [getattr(a, "status_code", repr(a)) for a in answers] == [204, 200]
    assert [e for e in logs if e["log_level"] == "error"] == []
    row = await stored(api_engine, created)
    assert row["status"] == "active"
    async with api_engine.connect() as conn:
        task = (
            (
                await conn.execute(
                    text("SELECT status FROM agent_tasks WHERE id = :i"), {"i": UUID(run)}
                )
            )
            .mappings()
            .one()
        )
    assert task["status"] == "succeeded"
    assert await count(api_engine, "SELECT count(*) FROM agent_schedules") == 1  # the old one went
    assert (
        await count(api_engine, "SELECT count(*) FROM agent_tasks WHERE source = 'widget'") == 1
    )  # the finish queued the widget's update


async def test_a_confirm_that_loses_to_a_decline_says_it_was_turned_down(
    api_client, api_engine, user, agent
):
    """A test-owned transaction declines the proposal and holds it; the confirm gets past its first
    checks (the card still reads `proposed`), waits for it, and then answers with what really
    happened: not "already confirmed"."""
    me, headers = user
    created = await propose(api_client, headers, agent)

    async with api_engine.connect() as holder:
        async with holder.begin():
            await holder.execute(
                text("UPDATE agent_schedules SET status = 'declined' WHERE id = :i"),
                {"i": UUID(created)},
            )
            request = asyncio.create_task(
                api_client.post(f"/v1/schedules/{created}/confirm", headers=headers, json=confirm())
            )
            done, _ = await asyncio.wait({request}, timeout=1.5)
            assert not done, "the confirm did not wait for the proposal"
        answer = await asyncio.wait_for(request, timeout=10)

    assert (answer.status_code, answer.json()) == (
        409,
        {"detail": TURNED_DOWN, "code": "already_declined"},
    )
    assert (await stored(api_engine, created))["status"] == "declined"


async def test_a_schedule_stored_beyond_todays_limits_stays_visible_and_deletable(
    api_client, api_engine, user, agent
):
    """What was saved before a limit existed is read as it was saved, so it can still be seen in the
    panel and deleted; only what the form sends now is held to the limits."""
    me, headers = user
    long_permissions = {
        "actions": [
            {"action": "SLACK_SEND_MESSAGE", "fixed": [{"name": "channel", "value": "x" * 600}]}
        ],
        "browser": "y" * 400,
    }
    old = await schedule(api_engine, me, agent, permissions=long_permissions)

    r = await api_client.get(f"/v1/schedules/{old}", headers=headers)
    assert (r.status_code, r.json()["permissions"]) == (200, long_permissions)
    listed = (await api_client.get(f"/v1/agents/{agent}/schedules", headers=headers)).json()
    assert [s["id"] for s in listed] == [old]
    view = (await api_client.get(f"/v1/agents/{agent}/scheduling", headers=headers)).json()
    assert [t["permissions"] for t in view["tasks"]] == [long_permissions]
    # pausing it works too (it is no 404, and nothing else of it is touched)
    r = await api_client.patch(f"/v1/schedules/{old}", headers=headers, json={"enabled": False})
    assert r.status_code == 200 and r.json()["permissions"] == long_permissions
    assert (await api_client.delete(f"/v1/schedules/{old}", headers=headers)).status_code == 204


async def test_the_cap_counts_after_the_replaced_schedule_is_gone(
    api_client, api_engine, user, agent
):
    """A schedule that replaces one that is not active (finished) takes a place like any other, so
    it can't push the agent past 20; one that replaces an active schedule takes that one's place."""
    me, headers = user
    seeded = await fill(api_engine, me, agent, 20)
    finished = await schedule(api_engine, me, agent, status="finished")
    inactive = await propose(api_client, headers, agent, replacesScheduleId=finished)
    r = await api_client.post(f"/v1/schedules/{inactive}/confirm", headers=headers, json=confirm())
    assert (r.status_code, r.json()) == (400, {"detail": FULL, "code": "limit_reached"})
    assert (await stored(api_engine, inactive))["status"] == "proposed"
    assert (await stored(api_engine, finished))["status"] == "finished"  # rolled back with it

    active = await propose(api_client, headers, agent, replacesScheduleId=seeded[0])
    r = await api_client.post(f"/v1/schedules/{active}/confirm", headers=headers, json=confirm())
    assert r.status_code == 200
    active_count = "SELECT count(*) FROM agent_schedules WHERE status = 'active'"
    assert await count(api_engine, active_count) == 20


async def test_the_panel_view_works_out_every_next_run_from_one_now(
    api_client, api_engine, user, agent, monkeypatch
):
    """The widgets' and the tasks' next runs in one answer count from the same moment."""
    me, headers = user
    await seed_widget(api_engine, me["id"], agent, **SHOWN, schedule=RULE)
    await schedule(api_engine, me, agent)
    # the schedules' clock says 07:00 (both run daily at 08:00, so both are due today), the
    # widgets domain's own clock says 11:00 (as a second `now()` taken later would)
    monkeypatch.setattr(service, "utc_now", lambda: FROZEN.replace(hour=7))
    monkeypatch.setattr(widgets_service, "utc_now", lambda: FROZEN.replace(hour=11))
    view = (await api_client.get(f"/v1/agents/{agent}/scheduling", headers=headers)).json()
    assert view["tasks"][0]["nextRunAt"].startswith("2026-12-09T08:00:00")
    assert view["widgets"][0]["nextRunAt"].startswith("2026-12-09T08:00:00")


async def test_confirm_for_a_widget_that_is_being_deleted_says_it_is_gone(
    api_client, api_engine, user, agent
):
    """The widget is held while the schedule is about to name it: a test-owned transaction deletes
    it (not yet committed), the confirm waits behind that, and answers 400 once it is gone,
    instead of failing on the foreign key."""
    me, headers = user
    widget = await seed_widget(api_engine, me["id"], agent)
    created = await propose(api_client, headers, agent, widgetId=widget)

    async with api_engine.connect() as holder:
        async with holder.begin():
            await holder.execute(text("DELETE FROM widgets WHERE id = :i"), {"i": UUID(widget)})
            request = asyncio.create_task(
                api_client.post(
                    f"/v1/schedules/{created}/confirm",
                    headers=headers,
                    json=confirm(widgetId=widget),
                )
            )
            done, _ = await asyncio.wait({request}, timeout=1.5)
            assert not done, "the confirm did not wait for the widget"
        answer = await asyncio.wait_for(request, timeout=10)

    assert (answer.status_code, answer.json()) == (400, {"detail": NO_WIDGET, "code": "no_widget"})
    assert (await stored(api_engine, created))["status"] == "proposed"


# ---- running: "Run now" and the worker ----

BERLIN_MORNING = {"kind": "daily", "times": ["08:07"]}
ONCE_AT_NINE = {"kind": "once", "date": "2026-12-09", "time": "09:00"}


async def fetch(engine, sql: str, **params) -> list[dict]:
    async with engine.connect() as conn:
        return [dict(r) for r in (await conn.execute(text(sql), params)).mappings()]


async def run_tasks(engine) -> list[dict]:
    return await fetch(engine, "SELECT * FROM agent_tasks WHERE source = 'schedule'")


async def test_run_now_queues_once_and_dispatches(api_client, api_engine, user, agent, api_app):
    me, headers = user
    api_app.state.runtime.jobs = jobs = Kicks()
    paused = await schedule(api_engine, me, agent, enabled=False, due_since=LONG_AGO)

    r = await api_client.post(f"/v1/schedules/{paused}/run", headers=headers)

    assert (r.status_code, r.json()) == (202, {"queued": True})
    (task,) = await run_tasks(api_engine)
    assert (task["status"], str(task["schedule_id"]), task["user_id"], str(task["agent_id"])) == (
        "queued",
        paused,
        me["id"],
        agent,
    )
    assert (task["title"], task["prompt"]) == ("Morning report", "Summarise the news.")
    row = await stored(api_engine, paused)
    assert (row["status"], row["enabled"]) == (
        "active",
        False,
    )  # asking for a run changes nothing else
    assert row["due_since"] > LONG_AGO
    assert jobs.kicks == 1

    again = await api_client.post(f"/v1/schedules/{paused}/run", headers=headers)
    assert (again.status_code, again.json()) == (202, {"queued": False})
    assert len(await run_tasks(api_engine)) == 1
    assert jobs.kicks == 1  # nothing new to dispatch


async def test_run_now_works_on_a_finished_schedule_and_not_on_a_card(
    api_client, api_engine, user, agent, api_app
):
    me, headers = user
    api_app.state.runtime.jobs = Kicks()
    finished = await schedule(api_engine, me, agent, status="finished")
    r = await api_client.post(f"/v1/schedules/{finished}/run", headers=headers)
    assert (r.status_code, r.json()) == (202, {"queued": True})
    for status in ("proposed", "declined"):
        card = await schedule(api_engine, me, agent, status=status)
        r = await api_client.post(f"/v1/schedules/{card}/run", headers=headers)
        assert (r.status_code, r.json()) == (404, {"detail": GONE, "code": "not_found"}), status
    assert len(await run_tasks(api_engine)) == 1


async def test_run_now_for_a_schedule_being_deleted_is_gone_not_a_server_error(
    api_client, api_engine, user, agent, api_app
):
    """The schedule row is locked before the run is inserted: a test-owned transaction deletes it
    (not yet committed), the request waits, and answers 404 once it is gone."""
    me, headers = user
    api_app.state.runtime.jobs = Kicks()
    doomed = await schedule(api_engine, me, agent)
    async with api_engine.connect() as holder:
        async with holder.begin():
            await holder.execute(
                text("DELETE FROM agent_schedules WHERE id = :i"), {"i": UUID(doomed)}
            )
            request = asyncio.create_task(
                api_client.post(f"/v1/schedules/{doomed}/run", headers=headers)
            )
            done, _ = await asyncio.wait({request}, timeout=1.5)
            assert not done, "the run did not wait for the schedule"
        answer = await asyncio.wait_for(request, timeout=10)
    assert (answer.status_code, answer.json()["detail"]) == (404, GONE)
    assert await run_tasks(api_engine) == []


@pytest.mark.parametrize(
    ("after", "due"),
    [
        # winter: 08:07 in Berlin is 07:07 UTC
        (datetime(2026, 12, 8, 10, 0, tzinfo=UTC), datetime(2026, 12, 9, 7, 7, tzinfo=UTC)),
        # the day the clocks go forward: 08:07 is already summer time, 06:07 UTC
        (datetime(2026, 3, 28, 10, 0, tzinfo=UTC), datetime(2026, 3, 29, 6, 7, tzinfo=UTC)),
    ],
    ids=["winter", "dst-change-day"],
)
async def test_due_schedule_is_claimed_by_the_worker(api_engine, user, agent, after, due):
    me, _ = user
    one = await schedule(
        api_engine, me, agent, rule=BERLIN_MORNING, timezone="Europe/Berlin", due_since=after
    )

    assert await claim_due_schedules(api_engine, due - timedelta(seconds=1)) == 0
    assert await run_tasks(api_engine) == []

    assert await claim_due_schedules(api_engine, due) == 1  # due at the very moment counts
    (task,) = await run_tasks(api_engine)
    assert (task["status"], str(task["schedule_id"]), task["user_id"]) == ("queued", one, me["id"])
    assert (task["title"], task["prompt"]) == ("Morning report", "Summarise the news.")
    row = await stored(api_engine, one)
    assert row["due_since"] > after  # counting starts again from this run
    assert row["status"] == "active"

    # a run is going: the schedule is still due, but its one slot is taken
    assert await claim_due_schedules(api_engine, due + timedelta(minutes=5)) == 0
    assert len(await run_tasks(api_engine)) == 1


async def test_once_schedule_finishes_when_due_even_if_busy(api_engine, user, agent):
    me, _ = user
    free = await schedule(api_engine, me, agent, rule=ONCE_AT_NINE, due_since=LONG_AGO)
    other_agent = await seed_agent(api_engine, me["id"], "Bo")
    busy = await schedule(api_engine, me, other_agent, rule=ONCE_AT_NINE, due_since=LONG_AGO)
    await seed_task(
        api_engine,
        me["id"],
        other_agent,
        source="schedule",
        schedule_id=UUID(busy),
        status="running",
    )

    assert await claim_due_schedules(api_engine, FROZEN) == 1  # only the free one queued a run

    assert (await stored(api_engine, free))["status"] == "finished"
    assert (await stored(api_engine, busy))["status"] == "finished"
    assert [str(t["schedule_id"]) for t in await run_tasks(api_engine)].count(busy) == 1
    assert [str(t["schedule_id"]) for t in await run_tasks(api_engine)].count(free) == 1
    assert await claim_due_schedules(api_engine, FROZEN) == 0  # finished ones are never due again


async def test_a_once_schedule_that_is_not_due_yet_stays_active(api_engine, user, agent):
    me, _ = user
    later = await schedule(
        api_engine,
        me,
        agent,
        rule={"kind": "once", "date": "2026-12-09", "time": "11:00"},
        due_since=LONG_AGO,
    )
    assert await claim_due_schedules(api_engine, FROZEN) == 0
    assert (await stored(api_engine, later))["status"] == "active"
    assert await run_tasks(api_engine) == []


async def test_paused_schedule_is_not_claimed(api_engine, user, agent, make_user):
    me, _ = user
    over = {"due_since": LONG_AGO}
    await schedule(api_engine, me, agent, enabled=False, **over)
    await schedule(api_engine, me, agent, status="finished", **over)
    await schedule(api_engine, me, agent, status="proposed", **over)
    await schedule(api_engine, me, agent, status="declined", **over)
    await schedule(api_engine, me, agent, due_since=FROZEN)  # not due: counted from now
    asleep = await make_user(disabled=True)
    asleep_agent = await seed_agent(api_engine, asleep["id"])
    await schedule(api_engine, asleep, asleep_agent, **over)

    assert await claim_due_schedules(api_engine, FROZEN) == 0
    assert await run_tasks(api_engine) == []


async def test_scheduled_run_result_reaches_chat_and_linked_widget(
    api_client, api_engine, user, agent, api_app
):
    """The whole path: the worker queues the run, the web app claims and finishes it with its run
    token, the report joins the conversation and the widget the schedule feeds is queued."""
    me, _ = user
    api_app.state.runtime.jobs = Kicks()
    widget = await seed_widget(api_engine, me["id"], agent, schedule=RULE, last_run_at=FROZEN)
    one = await schedule(api_engine, me, agent, widget_id=UUID(widget), due_since=LONG_AGO)

    assert await claim_due_schedules(api_engine, FROZEN) == 1
    (task,) = await run_tasks(api_engine)
    run = str(task["id"])
    headers = run_headers(me["id"], agent, run)
    claimed = await api_client.post(f"/v1/tasks/{run}/claim", headers=headers)
    assert claimed.status_code == 200 and claimed.json()["schedule"]["id"] == one
    finished = await api_client.post(
        f"/v1/tasks/{run}/finish", headers=headers, json={**FINISHED_RUN, "result": "All quiet."}
    )
    assert finished.status_code == 204

    (message,) = await fetch(api_engine, "SELECT * FROM agent_messages")
    assert message["content"] == 'Scheduled task "Morning report" finished:\n\nAll quiet.'
    assert (message["failed"], message["role"]) == (False, "agent")
    (update,) = await fetch(api_engine, "SELECT * FROM agent_tasks WHERE source = 'widget'")
    assert (update["status"], str(update["widget_id"])) == ("queued", widget)


def changing_after_the_listing(monkeypatch, sql: str, **params) -> None:
    """The schedules are listed, then `sql` runs (someone paused, edited or deleted one), then the
    sweep goes on to claim: the window the claim has to re-check."""
    real = repository.due_candidates

    async def listed_then_changed(conn):
        found = await real(conn)
        async with conn.engine.begin() as other:
            await other.execute(text(sql), params)
        return found

    monkeypatch.setattr(repository, "due_candidates", listed_then_changed)


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE agent_schedules SET enabled = false WHERE id = :i",
        "UPDATE agent_schedules SET status = 'finished' WHERE id = :i",
        "UPDATE agent_schedules SET due_since = now() WHERE id = :i",  # edited, resumed or run
        "DELETE FROM agent_schedules WHERE id = :i",
    ],
    ids=["paused", "finished", "counting-restarted", "deleted"],
)
async def test_a_schedule_changed_after_the_listing_is_skipped(
    api_engine, user, agent, monkeypatch, change
):
    me, _ = user
    one = await schedule(api_engine, me, agent, due_since=LONG_AGO)
    changing_after_the_listing(monkeypatch, change, i=UUID(one))
    with capture_logs() as logs:
        assert await claim_due_schedules(api_engine, FROZEN) == 0
    assert await run_tasks(api_engine) == []
    assert [e for e in logs if e["log_level"] == "error"] == []


async def test_a_run_takes_the_title_and_brief_the_schedule_has_now(
    api_engine, user, agent, monkeypatch
):
    """Edited between the listing and the claim (the times unchanged): the run is made from the
    locked row, so it carries what the schedule says now."""
    me, _ = user
    one = await schedule(api_engine, me, agent, due_since=LONG_AGO)
    changing_after_the_listing(
        monkeypatch,
        "UPDATE agent_schedules SET title = 'Evening report', brief = 'Look again.' WHERE id = :i",
        i=UUID(one),
    )
    assert await claim_due_schedules(api_engine, FROZEN) == 1
    (task,) = await run_tasks(api_engine)
    assert (task["title"], task["prompt"]) == ("Evening report", "Look again.")


async def test_one_unreadable_schedule_does_not_stop_the_sweep(api_engine, user, agent):
    me, _ = user
    odd_zone = await schedule(api_engine, me, agent, timezone="Mars/Olympus", due_since=LONG_AGO)
    not_a_rule = await schedule(api_engine, me, agent, rule={"kind": "yearly"}, due_since=LONG_AGO)
    fine = await schedule(api_engine, me, agent, due_since=LONG_AGO)

    with capture_logs() as logs:
        assert await claim_due_schedules(api_engine, FROZEN) == 1

    (task,) = await run_tasks(api_engine)
    assert str(task["schedule_id"]) == fine
    failed = {e["row"]: e["error"] for e in logs if e["event"] == "schedule_claim_failed"}
    assert set(failed) == {odd_zone, not_a_rule}
    assert "ValueError" in failed[odd_zone] and "ValueError" in failed[not_a_rule]


async def test_two_sweeps_at_once_claim_a_due_schedule_once(api_engine, user, agent):
    me, _ = user
    await schedule(api_engine, me, agent, due_since=LONG_AGO)
    counts = await asyncio.gather(*(claim_due_schedules(api_engine, FROZEN) for _ in range(4)))
    assert sum(counts) == 1
    assert len(await run_tasks(api_engine)) == 1


async def test_a_due_claim_waits_for_an_agent_delete_instead_of_deadlocking(
    api_engine, user, agent
):
    """The claim holds the agent before it locks the schedule and inserts a task that names the
    agent. A delete of the agent locks the agent and then its schedules: once the claim holds the
    agent the delete waits, and nobody is chosen as a deadlock victim."""
    me, _ = user
    await schedule(api_engine, me, agent, due_since=LONG_AGO)
    async with api_engine.connect() as claimer:
        async with claimer.begin():
            (listed,) = await repository.due_candidates(claimer)
            current = await repository.lock_due_schedule(claimer, listed)
            assert current is not None
            delete = asyncio.create_task(delete_agent(api_engine, agent))
            done, _ = await asyncio.wait({delete}, timeout=1.5)
            assert not done, "the delete did not wait for the claim"
            assert await tasks_repository.claim_schedule_run(claimer, current) is not None
        await asyncio.wait_for(delete, timeout=10)
    assert await fetch(api_engine, "SELECT id FROM agents") == []


async def delete_agent(engine, agent_id: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM agents WHERE id = :i"), {"i": UUID(agent_id)})


# ---- a once rule is over at its own moment, whatever Run now did ----
# Far enough in the past that the real clock (which Run now stamps `due_since` with) is after it
PAST_ONCE = {"kind": "once", "date": "2026-01-05", "time": "09:00"}
PAST_ONCE_AT = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)
# and far enough ahead that the real clock is before it
FUTURE_ONCE = {"kind": "once", "date": "2099-01-05", "time": "09:00"}
FUTURE_ONCE_AT = datetime(2099, 1, 5, 9, 0, tzinfo=UTC)


async def test_run_now_after_a_once_time_does_not_keep_the_schedule_active(
    api_client, api_engine, user, agent, api_app
):
    """Run now moves `due_since` past the rule's moment, so counting from `due_since` would never
    see the moment again: the once rule is over when its own moment has come, not when it is
    found "due after due_since". The run Run now made is the only one."""
    me, headers = user
    api_app.state.runtime.jobs = Kicks()
    one = await schedule(api_engine, me, agent, rule=PAST_ONCE, due_since=LONG_AGO)
    r = await api_client.post(f"/v1/schedules/{one}/run", headers=headers)
    assert (r.status_code, r.json()) == (202, {"queued": True})
    assert (await stored(api_engine, one))["due_since"] > PAST_ONCE_AT

    assert await claim_due_schedules(api_engine, PAST_ONCE_AT + timedelta(minutes=1)) == 0

    assert (await stored(api_engine, one))["status"] == "finished"
    assert len(await run_tasks(api_engine)) == 1


async def test_run_now_before_a_once_time_leaves_the_run_at_that_time(
    api_client, api_engine, user, agent, api_app
):
    me, headers = user
    api_app.state.runtime.jobs = Kicks()
    one = await schedule(api_engine, me, agent, rule=FUTURE_ONCE)
    r = await api_client.post(f"/v1/schedules/{one}/run", headers=headers)
    assert r.json() == {"queued": True}
    async with api_engine.begin() as conn:  # that run is over
        await conn.execute(text("UPDATE agent_tasks SET status = 'succeeded', finished_at = now()"))
    assert await claim_due_schedules(api_engine, FUTURE_ONCE_AT - timedelta(seconds=1)) == 0
    assert (await stored(api_engine, one))["status"] == "active"

    assert await claim_due_schedules(api_engine, FUTURE_ONCE_AT) == 1  # its own time: a second run

    assert (await stored(api_engine, one))["status"] == "finished"
    assert len(await run_tasks(api_engine)) == 2


async def test_run_now_between_the_listing_and_the_claim_of_a_once_schedule(
    api_engine, user, agent, monkeypatch
):
    """The sweep lists the once schedule as due, Run now commits before the sweep's lock: that pass
    leaves it (the row is not the one it listed), and the next one finishes it without a second
    run."""
    me, _ = user
    one = await schedule(api_engine, me, agent, rule=PAST_ONCE, due_since=LONG_AGO)
    real = repository.due_candidates
    pending = [True]

    async def listed_then_run_now(conn):
        found = await real(conn)
        if pending:
            pending.pop()
            async with conn.engine.begin() as other:
                row = await repository.find_confirmed(other, me["id"], UUID(one))
                assert await tasks_repository.claim_schedule_run(other, row) is not None
        return found

    monkeypatch.setattr(repository, "due_candidates", listed_then_run_now)
    after = PAST_ONCE_AT + timedelta(minutes=1)

    assert await claim_due_schedules(api_engine, after) == 0
    assert (await stored(api_engine, one))["status"] == "active"
    assert await claim_due_schedules(api_engine, after) == 0

    assert (await stored(api_engine, one))["status"] == "finished"
    assert len(await run_tasks(api_engine)) == 1


# ---- an unreadable schedule is reported once ----


async def test_an_unreadable_schedule_is_logged_once_until_it_changes(api_engine, user, agent):
    me, _ = user
    odd_zone = await schedule(api_engine, me, agent, timezone="Mars/Olympus", due_since=LONG_AGO)

    def failures(logs):
        return [
            e for e in logs if e["event"] == "schedule_claim_failed" and e["log_level"] == "error"
        ]

    with capture_logs() as logs:
        for _ in range(3):  # three 15-second passes
            assert await claim_due_schedules(api_engine, FROZEN) == 0
    assert [e["row"] for e in failures(logs)] == [odd_zone]

    async with api_engine.begin() as conn:  # edited, and still wrong: said again
        await conn.execute(
            text("UPDATE agent_schedules SET timezone = 'Mars/Phobos' WHERE id = :i"),
            {"i": UUID(odd_zone)},
        )
    with capture_logs() as logs:
        assert await claim_due_schedules(api_engine, FROZEN) == 0
        assert await claim_due_schedules(api_engine, FROZEN) == 0
    assert [e["row"] for e in failures(logs)] == [odd_zone]

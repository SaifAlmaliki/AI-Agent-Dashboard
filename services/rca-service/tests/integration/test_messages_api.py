import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import structlog.testing
from sqlalchemy import insert, text
from tests.helpers import assert_not_found_for_bad_ids

from rca.core.security import sign_run_token
from rca.db.app_tables import agent_approvals, agent_messages, agent_schedules, agents, widgets

pytestmark = pytest.mark.integration

GONE = "This agent no longer exists."
ANSWERED = "You've already answered this request."
LONG_AGO = "2020-01-01T00:00:00.000Z"
FAR_AHEAD = "2099-01-01T00:00:00.000Z"
SECRET = "x" * 32


@pytest.fixture
async def user(make_user, login):
    account = await make_user()
    return account, await login(account)


async def seed_agent(engine, owner: dict) -> str:
    async with engine.begin() as conn:
        result = await conn.execute(
            insert(agents)
            .values(user_id=owner["id"], name="Seeded", avatar="bot", color="red")
            .returning(agents.c.id)
        )
        return str(result.scalar_one())


async def seed_messages(engine, owner: dict, agent_id: str, count: int, **over) -> list[int]:
    """`count` plain messages m00, m01, …; returns their seq numbers, oldest first."""
    async with engine.begin() as conn:
        result = await conn.execute(
            insert(agent_messages)
            .values(
                [
                    {
                        "user_id": owner["id"],
                        "agent_id": agent_id,
                        "role": "user" if i % 2 == 0 else "agent",
                        "content": f"m{i:02d}",
                        **over,
                    }
                    for i in range(count)
                ]
            )
            .returning(agent_messages.c.seq)
        )
        return sorted(result.scalars().all())


def approval(card_id: str, expires_at: str = FAR_AHEAD, **over) -> dict:
    return {
        "kind": "approval",
        "approval": {
            "id": card_id,
            "app": "gmail",
            "action": "Send email",
            "slug": "GMAIL_SEND_EMAIL",
            "reason": "You asked",
            "fields": [{"label": "To", "value": "a@b.c"}],
            "token": "sealed-token",
            "expiresAt": expires_at,
            **over,
        },
    }


def reply(*cards: dict, **over) -> dict:
    return {"role": "agent", "content": "Here you go", "cards": list(cards), **over}


async def post_messages(client, headers, agent_id: str, *items: dict):
    return await client.post(
        f"/v1/agents/{agent_id}/messages", headers=headers, json={"items": list(items)}
    )


async def page(client, headers, agent_id: str, **query) -> dict:
    r = await client.get(f"/v1/agents/{agent_id}/messages", headers=headers, params=query)
    assert r.status_code == 200, r.text
    return r.json()


async def claim(client, headers, agent_id: str, card_id: str, decision: str = "approved"):
    return await client.post(
        f"/v1/agents/{agent_id}/approvals/{card_id}/claim",
        headers=headers,
        json={"decision": decision},
    )


async def stored_cards(engine, agent_id: str) -> list:
    async with engine.connect() as conn:
        return list(
            (
                await conn.execute(
                    text("SELECT cards FROM agent_messages WHERE agent_id = :i ORDER BY seq"),
                    {"i": agent_id},
                )
            ).scalars()
        )


async def test_every_route_needs_a_signed_in_user(api_client):
    one = "/v1/agents/3f2b8c1e-0000-4000-8000-000000000000"
    card = "3f2b8c1e-0000-4000-8000-0000000000aa"
    for method, path, body in (
        ("GET", f"{one}/messages", None),
        ("POST", f"{one}/messages", {"items": [{"role": "user", "content": "hi"}]}),
        ("DELETE", f"{one}/messages", None),
        ("GET", f"{one}/model-context", None),
        ("POST", f"{one}/approvals/{card}/claim", {"decision": "approved"}),
        ("POST", f"{one}/approvals/{card}/result", {"ok": True, "message": "Done."}),
    ):
        r = await api_client.request(method, path, json=body)
        assert (r.status_code, r.json()["code"]) == (401, "unauthorized"), (method, path)


async def test_a_background_run_cannot_use_the_chat_endpoints(api_client, api_engine, user):
    me, _ = user
    agent_id = await seed_agent(api_engine, me)
    token = sign_run_token(
        user_id=me["id"], agent_id=agent_id, task_id="task-1", secret=SECRET, ttl_s=300
    )
    r = await api_client.get(
        f"/v1/agents/{agent_id}/messages", headers={"Authorization": f"Bearer {token}"}
    )
    assert (r.status_code, r.json()["code"]) == (403, "run_not_allowed")


async def test_page_of_ten_and_cursor(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    seqs = await seed_messages(api_engine, me, agent_id, 25)

    newest = await page(api_client, headers, agent_id)
    assert [m["content"] for m in newest["messages"]] == [f"m{i:02d}" for i in range(15, 25)]
    assert newest["nextCursor"] == seqs[15]

    middle = await page(api_client, headers, agent_id, before=newest["nextCursor"])
    assert [m["content"] for m in middle["messages"]] == [f"m{i:02d}" for i in range(5, 15)]
    assert middle["nextCursor"] == seqs[5]

    oldest = await page(api_client, headers, agent_id, before=middle["nextCursor"])
    assert [m["content"] for m in oldest["messages"]] == [f"m{i:02d}" for i in range(5)]
    assert oldest["nextCursor"] is None

    exactly_ten = await page(api_client, headers, agent_id, before=seqs[10])
    assert len(exactly_ten["messages"]) == 10 and exactly_ten["nextCursor"] is None
    assert (await page(api_client, headers, agent_id, limit=3))["nextCursor"] == seqs[22]
    for bad in ({"limit": 51}, {"limit": 0}, {"before": 0}, {"before": "x"}):
        r = await api_client.get(f"/v1/agents/{agent_id}/messages", headers=headers, params=bad)
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request"), bad


async def test_a_message_has_the_shape_the_chat_draws(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    sent = await post_messages(
        api_client,
        headers,
        agent_id,
        {"role": "user", "content": "Read this", "display": "Shown", "attachments": ["a.pdf"]},
        {
            "role": "agent",
            "content": "Done",
            "steps": ["Web search: x"],
            "logins": [{"url": "https://example.com", "reason": "sign in"}],
            "workLog": "secret notes",
            "touchedPrivateData": True,
        },
    )
    assert sent.status_code == 204
    user_message, agent_message = (await page(api_client, headers, agent_id))["messages"]
    assert set(user_message) == {
        "id",
        "role",
        "content",
        "display",
        "attachments",
        "steps",
        "logins",
        "cards",
        "failed",
    }
    assert (user_message["role"], user_message["display"], user_message["attachments"]) == (
        "user",
        "Shown",
        ["a.pdf"],
    )
    assert "display" not in agent_message and "workLog" not in agent_message
    assert agent_message["logins"] == [{"url": "https://example.com", "reason": "sign in"}]
    assert (agent_message["steps"], agent_message["failed"]) == (["Web search: x"], False)


async def test_two_items_are_saved_in_order(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    r = await post_messages(
        api_client,
        headers,
        agent_id,
        {"role": "agent", "content": "partial"},
        {"role": "agent", "content": "The model failed", "failed": True},
    )
    assert r.status_code == 204
    messages = (await page(api_client, headers, agent_id))["messages"]
    assert [(m["content"], m["failed"]) for m in messages] == [
        ("partial", False),
        ("The model failed", True),
    ]
    for items in ([], [{"role": "user", "content": "x"}] * 3):
        r = await api_client.post(
            f"/v1/agents/{agent_id}/messages", headers=headers, json={"items": items}
        )
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request")
    r = await post_messages(api_client, headers, agent_id, {"role": "system", "content": "x"})
    assert r.status_code == 422
    assert len((await page(api_client, headers, agent_id))["messages"]) == 2


async def test_page_is_owner_scoped(api_client, api_engine, user, make_user, login):
    me, headers = user
    other = await make_user()
    theirs = await seed_agent(api_engine, other)
    await seed_messages(api_engine, other, theirs, 3)
    mine = await seed_agent(api_engine, me)
    await seed_messages(api_engine, me, mine, 2)

    r = await api_client.get(f"/v1/agents/{theirs}/messages", headers=headers)
    assert (r.status_code, r.json()) == (404, {"detail": GONE, "code": "not_found"})
    assert len((await page(api_client, headers, mine))["messages"]) == 2
    their_headers = await login(other)
    assert len((await page(api_client, their_headers, theirs))["messages"]) == 3

    for call in (
        post_messages(api_client, headers, theirs, {"role": "user", "content": "hi"}),
        api_client.delete(f"/v1/agents/{theirs}/messages", headers=headers),
        api_client.get(f"/v1/agents/{theirs}/model-context", headers=headers),
    ):
        assert (await call).status_code == 404
    assert len((await page(api_client, their_headers, theirs))["messages"]) == 3


async def test_answered_and_expired_cards_lose_their_token(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    approved, declined, expired, waiting = (str(uuid4()) for _ in range(4))
    r = await post_messages(
        api_client,
        headers,
        agent_id,
        reply(
            approval(approved),
            approval(declined),
            approval(expired, LONG_AGO),
            approval(waiting),
        ),
    )
    assert r.status_code == 204
    assert (await claim(api_client, headers, agent_id, approved)).status_code == 204
    done = await api_client.post(
        f"/v1/agents/{agent_id}/approvals/{approved}/result",
        headers=headers,
        json={"ok": True, "message": "Done."},
    )
    assert done.status_code == 204
    assert (await claim(api_client, headers, agent_id, declined, "declined")).status_code == 204

    cards = (await page(api_client, headers, agent_id))["messages"][0]["cards"]
    by_id = {card["approval"]["id"]: card for card in cards}
    assert by_id[approved]["outcome"] == {"status": "approved", "ok": True, "message": "Done."}
    assert by_id[declined]["outcome"] == {"status": "declined"}
    assert by_id[expired]["outcome"] == {"status": "expired"}
    for card_id in (approved, declined, expired):
        assert by_id[card_id]["approval"]["token"] == ""
    assert "outcome" not in by_id[waiting]


async def test_an_answer_whose_result_never_arrived_reads_as_approved_unknown(
    api_client, api_engine, user
):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    card_id = str(uuid4())
    await post_messages(api_client, headers, agent_id, reply(approval(card_id)))
    await claim(api_client, headers, agent_id, card_id)
    card = (await page(api_client, headers, agent_id))["messages"][0]["cards"][0]
    assert card["outcome"] == {"status": "approved", "ok": None, "message": None}


async def test_unexpired_unanswered_card_keeps_token(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    card_id = str(uuid4())
    soon = (datetime.now(UTC) + timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    await post_messages(api_client, headers, agent_id, reply(approval(card_id, soon)))
    card = (await page(api_client, headers, agent_id))["messages"][0]["cards"][0]
    assert card["approval"]["token"] == "sealed-token"
    assert card["approval"]["expiresAt"] == soon
    assert "outcome" not in card


async def test_a_card_saved_before_expiry_dates_expires_thirty_minutes_after_its_message(
    api_client, api_engine, user
):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    legacy = approval(str(uuid4()))
    del legacy["approval"]["expiresAt"]
    fresh_id, old_id = str(uuid4()), str(uuid4())
    async with api_engine.begin() as conn:
        for card_id, age in ((old_id, timedelta(hours=1)), (fresh_id, timedelta(minutes=5))):
            card = {**legacy, "approval": {**legacy["approval"], "id": card_id}}
            await conn.execute(
                insert(agent_messages).values(
                    user_id=me["id"],
                    agent_id=agent_id,
                    role="agent",
                    content="old",
                    cards=[card],
                    created_at=datetime.now(UTC) - age,
                )
            )
    old, fresh = (await page(api_client, headers, agent_id))["messages"]
    assert old["cards"][0]["outcome"] == {"status": "expired"}
    assert old["cards"][0]["approval"]["token"] == ""
    assert "outcome" not in fresh["cards"][0]
    assert fresh["cards"][0]["approval"]["token"] == "sealed-token"
    context = (await api_client.get(f"/v1/agents/{agent_id}/model-context", headers=headers)).json()
    assert len(context["messages"]) == 2  # the model-context read tolerates them too


async def test_unreadable_stored_cards_do_not_break_history(api_client, api_engine, user):
    """Reading is tolerant per card (writes stay strict): the page hands an unreadable card on
    as it was stored, the model-context leaves it out, and the good cards beside it still work."""
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    expired_id = str(uuid4())
    unknown_kind = {"kind": "poll", "title": "x"}
    missing_key = {"kind": "widget_offer", "title": "Weather"}  # no `reason`
    approval_not_an_object = {"kind": "approval", "approval": "oops"}
    no_proposal_id = {"kind": "widget_designs", "proposal": {"title": "no id"}}
    not_even_a_dict = "stray"
    bad_expiry = approval(str(uuid4()), "tomorrow")  # stored before the format was checked
    # unreadable cards that still carry a sealed token: it must never reach the browser
    leaky_approval = {
        "kind": "approval",
        "approval": {"id": str(uuid4()), "token": "SECRET", "expiresAt": FAR_AHEAD},
    }
    leaky_unknown = {"kind": "poll", "token": "SECRET"}
    good_cards = [
        approval(expired_id, LONG_AGO),
        {"kind": "widget_offer", "title": "W", "reason": "r"},
    ]
    async with api_engine.begin() as conn:
        for cards in (
            [unknown_kind, good_cards[0], missing_key, good_cards[1]],
            [
                approval_not_an_object,
                no_proposal_id,
                not_even_a_dict,
                bad_expiry,
                leaky_approval,
                leaky_unknown,
            ],
        ):
            await conn.execute(
                insert(agent_messages).values(
                    user_id=me["id"], agent_id=agent_id, role="agent", content="r", cards=cards
                )
            )

    with structlog.testing.capture_logs() as logs:
        r = await api_client.get(f"/v1/agents/{agent_id}/messages", headers=headers)
    assert "SECRET" not in r.text
    first, second = r.json()["messages"]
    assert first["cards"][0] == unknown_kind  # as stored, for the UI to draw what it can
    assert first["cards"][1]["outcome"] == {"status": "expired"}  # the good ones still work
    assert first["cards"][1]["approval"]["token"] == ""
    assert first["cards"][2] == missing_key
    assert first["cards"][3] == good_cards[1]
    # a stray non-object has nothing to draw, so it is left out
    # an approval whose expiry can't be read counts as expired; unreadable cards lose their token
    expired_bad = {
        **bad_expiry,
        "approval": {**bad_expiry["approval"], "token": ""},
        "outcome": {"status": "expired"},
    }
    blanked = {**leaky_approval, "approval": {**leaky_approval["approval"], "token": ""}}
    assert second["cards"] == [
        approval_not_an_object,
        no_proposal_id,
        expired_bad,
        blanked,
        {"kind": "poll", "token": ""},
    ]
    warnings = [entry for entry in logs if entry["event"] == "unreadable_card"]
    assert len(warnings) == 2 and all(
        set(entry) == {"event", "log_level", "message_id"} for entry in warnings
    )

    r = await api_client.get(f"/v1/agents/{agent_id}/model-context", headers=headers)
    assert r.status_code == 200
    kept = [message["cards"] for message in r.json()["messages"]]
    assert kept == [[], good_cards]  # newest first; unreadable cards are left out


def proposal(proposal_id: str, **over) -> dict:
    return {
        "id": proposal_id,
        "title": "Weather",
        "subtitle": None,
        "data": {
            "headline": None,
            "stats": [],
            "series": None,
            "items": [],
            "parts": [],
            "progress": None,
            "note": None,
        },
        "designs": [],
        "schedule": None,
        **over,
    }


def schedule_proposal(proposal_id: str, target: str = "task") -> dict:
    return {
        "id": proposal_id,
        "target": target,
        "title": "Digest",
        "brief": "Send me a digest" if target == "task" else None,
        "rule": {"kind": "daily", "times": ["08:00"]},
        "timezone": "UTC",
        "useBrowser": False,
        "widgetId": None,
        "replaces": False,
    }


async def seed_widget(engine, owner: dict, agent_id: str, status: str, chosen=None) -> str:
    async with engine.begin() as conn:
        result = await conn.execute(
            insert(widgets)
            .values(
                user_id=owner["id"],
                agent_id=agent_id,
                title="W",
                data={},
                status=status,
                chosen_design=chosen,
            )
            .returning(widgets.c.id)
        )
        return str(result.scalar_one())


async def seed_schedule(engine, owner: dict, agent_id: str, status: str) -> str:
    async with engine.begin() as conn:
        result = await conn.execute(
            insert(agent_schedules)
            .values(
                user_id=owner["id"],
                agent_id=agent_id,
                title="S",
                brief="b",
                rule={"kind": "daily", "times": ["08:00"]},
                status=status,
            )
            .returning(agent_schedules.c.id)
        )
        return str(result.scalar_one())


async def test_widget_and_schedule_outcomes(api_client, api_engine, user, make_user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    other = await make_user()
    others_agent = await seed_agent(api_engine, other)

    waiting = await seed_widget(api_engine, me, agent_id, "proposed")
    added = await seed_widget(api_engine, me, agent_id, "active", chosen=1)
    applied = await seed_widget(api_engine, me, agent_id, "applied", chosen=0)
    foreign = await seed_widget(api_engine, other, others_agent, "active", chosen=1)
    vanished = str(uuid4())
    proposals = [waiting, added, applied, foreign, vanished]

    open_schedule = await seed_schedule(api_engine, me, agent_id, "proposed")
    declined = await seed_schedule(api_engine, me, agent_id, "declined")
    confirmed = await seed_schedule(api_engine, me, agent_id, "active")
    finished = await seed_schedule(api_engine, me, agent_id, "finished")
    widget_schedule = str(uuid4())
    cards = [
        *({"kind": "widget_designs", "proposal": proposal(p)} for p in proposals),
        *(
            {"kind": "schedule", "proposal": schedule_proposal(s)}
            for s in (open_schedule, declined, confirmed, finished, str(uuid4()))
        ),
        {"kind": "schedule", "proposal": schedule_proposal(widget_schedule, "widget")},
    ]
    assert (await post_messages(api_client, headers, agent_id, reply(*cards))).status_code == 204

    shown = (await page(api_client, headers, agent_id))["messages"][0]["cards"]
    outcomes = [card.get("outcome") for card in shown]
    assert outcomes == [
        None,
        {"status": "added", "chosen": 1},
        {"status": "added", "chosen": 0},
        {"status": "gone"},  # somebody else's widget is as good as missing
        {"status": "gone"},
        None,
        {"status": "declined"},
        {"status": "confirmed"},
        {"status": "confirmed"},
        {"status": "gone"},
        None,  # a widget's schedule card has no outcome
    ]


async def test_message_cards_round_trip_unchanged(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    legacy_layout = {
        "main": [{"type": "chart", "chartForm": "bars"}, {"type": "list", "listStyle": None}],
        "side": [],
    }
    designs = [
        {
            "name": "Old",
            "theme": "ocean",
            "icon": "cloud",
            "logo": None,
            "pattern": "none",
            "layouts": {"medium": legacy_layout},
            "medium": legacy_layout,
        },
        {
            "name": "New",
            "form": "trend",
            "style": "glass",
            "theme": "aurora",
            "icon": "sun",
            "illustration": None,
            "logo": "gmail",
            "pattern": "dots",
        },
    ]
    data = {
        "headline": {
            "label": "Temp",
            "value": "21",
            "delta": None,
            "direction": None,
            "sentiment": None,
        },
        "stats": [
            {
                "label": "Wind",
                "value": "3",
                "delta": "+1",
                "direction": "up",
                "sentiment": "good",
                "icon": "sun",
            }
        ],
        "series": {
            "label": "Temp",
            "points": [{"label": "Mon", "value": 21}, {"label": "Tue", "value": 21.5}],
        },
        "items": [
            {
                "title": "Todo",
                "subtitle": None,
                "meta": None,
                "url": None,
                "icon": None,
                "done": False,
                "trend": [1, 2.5, 3],
            }
        ],
        "parts": [{"label": "A", "value": 1, "display": None}],
        "progress": None,
        "note": None,
    }
    cards = [
        {"kind": "connect", "app": "gmail", "reason": "to read mail", "reconnect": False},
        approval(str(uuid4())),
        {
            "kind": "result",
            "card": {
                "title": "Mail",
                "summary": None,
                "app": "gmail",
                "blocks": [
                    {
                        "kind": "list",
                        "items": [
                            {
                                "title": "Hi",
                                "subtitle": None,
                                "meta": "now",
                                "url": None,
                                "ref": "1",
                            }
                        ],
                    },
                    {"kind": "fields", "fields": [{"label": "From", "value": "a"}]},
                    {"kind": "table", "columns": ["a", "b"], "rows": [["1", "2"]]},
                    {"kind": "text", "text": "ok"},
                ],
            },
        },
        {"kind": "widget_offer", "title": "Weather", "reason": "you ask often"},
        {
            "kind": "widget_designs",
            "proposal": proposal(
                str(uuid4()),
                subtitle="Today",
                data=data,
                designs=designs,
                schedule={"kind": "interval", "minutes": 60},
                cadence="hourly",
                edit={"widgetId": str(uuid4()), "changes": ["design", "schedule"]},
            ),
        },
        {"kind": "widget_designs", "proposal": proposal(str(uuid4()), designs=designs[:1])},
        {
            "kind": "schedule",
            "proposal": {
                **schedule_proposal(str(uuid4())),
                "rule": {"kind": "weekly", "days": [1, 3], "time": "09:30"},
                "permissions": {
                    "actions": [
                        {"action": "SLACK_SEND", "fixed": [{"name": "channel", "value": "#x"}]}
                    ],
                    "browser": None,
                },
            },
        },
        {"kind": "schedule", "proposal": schedule_proposal(str(uuid4()), "widget")},
    ]
    assert (await post_messages(api_client, headers, agent_id, reply(*cards))).status_code == 204

    assert (await stored_cards(api_engine, agent_id))[0] == cards  # stored exactly as sent
    shown = (await page(api_client, headers, agent_id))["messages"][0]["cards"]
    expected = [dict(card) for card in cards]
    for index, kind in enumerate(card["kind"] for card in cards):
        if kind == "widget_designs":
            expected[index] = {**cards[index], "outcome": {"status": "gone"}}
        if kind == "schedule" and cards[index]["proposal"]["target"] == "task":
            expected[index] = {**cards[index], "outcome": {"status": "gone"}}
    assert shown == expected  # nothing added (no nulls), nothing dropped (cadence, layouts, medium)
    context = (await api_client.get(f"/v1/agents/{agent_id}/model-context", headers=headers)).json()
    assert context["messages"][0]["cards"] == cards


async def test_posting_a_card_with_an_outcome_does_not_store_it(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    card_id = str(uuid4())
    card = approval(card_id)
    card["outcome"] = {"status": "approved", "ok": True, "message": "forged"}
    assert (await post_messages(api_client, headers, agent_id, reply(card))).status_code == 204
    assert "outcome" not in (await stored_cards(api_engine, agent_id))[0][0]
    shown = (await page(api_client, headers, agent_id))["messages"][0]["cards"][0]
    assert "outcome" not in shown and shown["approval"]["token"] == "sealed-token"


async def test_malformed_cards_are_refused(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    no_expiry = approval(str(uuid4()))
    del no_expiry["approval"]["expiresAt"]
    bad_expiry = approval(str(uuid4()), "tomorrow")
    unknown_kind = {"kind": "poll", "title": "x"}
    for card in (no_expiry, bad_expiry, unknown_kind):
        r = await post_messages(api_client, headers, agent_id, reply(card))
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request")
    assert (await page(api_client, headers, agent_id))["messages"] == []


async def test_claim_is_single_use(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    card_id = str(uuid4())
    first, second = await asyncio.gather(
        claim(api_client, headers, agent_id, card_id),
        claim(api_client, headers, agent_id, card_id),
    )
    assert sorted([first.status_code, second.status_code]) == [204, 409]
    loser = first if first.status_code == 409 else second
    assert loser.json() == {"detail": ANSWERED, "code": "already_answered"}
    third = await claim(api_client, headers, agent_id, card_id, "declined")
    assert (third.status_code, third.json()["detail"]) == (409, ANSWERED)
    async with api_engine.connect() as conn:
        rows = (await conn.execute(agent_approvals.select())).all()
    assert [(str(row.id), row.decision, row.user_id) for row in rows] == [
        (card_id, "approved", me["id"])
    ]
    bad = await api_client.post(
        f"/v1/agents/{agent_id}/approvals/{uuid4()}/claim",
        headers=headers,
        json={"decision": "maybe"},
    )
    assert bad.status_code == 422


async def test_recording_a_result_updates_only_the_users_own_approval(
    api_client, api_engine, user, make_user, login
):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    other = await make_user()
    theirs = await seed_agent(api_engine, other)
    card_id = str(uuid4())
    await claim(api_client, await login(other), theirs, card_id)

    url = f"/v1/agents/{agent_id}/approvals/{card_id}/result"
    r = await api_client.post(url, headers=headers, json={"ok": False, "message": "Nope."})
    assert (r.status_code, r.json()["code"]) == (404, "not_found")
    async with api_engine.connect() as conn:
        row = (await conn.execute(agent_approvals.select())).one()
    assert (row.ok, row.message) == (None, None)

    mine = str(uuid4())
    await claim(api_client, headers, agent_id, mine)
    r = await api_client.post(
        f"/v1/agents/{agent_id}/approvals/{mine}/result",
        headers=headers,
        json={"ok": False, "message": "Nope."},
    )
    assert r.status_code == 204
    async with api_engine.connect() as conn:
        row = (
            await conn.execute(agent_approvals.select().where(agent_approvals.c.id == mine))
        ).one()
    assert (row.ok, row.message) == (False, "Nope.")


async def test_model_context_excludes_failed_and_reports_private_data(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    assert (
        await api_client.get(f"/v1/agents/{agent_id}/model-context", headers=headers)
    ).json() == {
        "messages": [],
        "priorPrivateData": False,
    }
    await seed_messages(api_engine, me, agent_id, 3)
    await post_messages(
        api_client,
        headers,
        agent_id,
        {
            "role": "agent",
            "content": "read your mail",
            "workLog": "log",
            "touchedPrivateData": True,
        },
        {"role": "agent", "content": "failure notice", "failed": True},
    )
    r = await api_client.get(f"/v1/agents/{agent_id}/model-context", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert [m["content"] for m in body["messages"]] == ["read your mail", "m02", "m01", "m00"]
    assert body["priorPrivateData"] is True
    newest = body["messages"][0]
    assert set(newest) == {"role", "content", "attachments", "logins", "cards", "workLog", "failed"}
    assert (newest["workLog"], newest["failed"], body["messages"][1]["workLog"]) == (
        "log",
        False,
        None,
    )

    # only the latest 50 rows count, failed ones too
    await seed_messages(api_engine, me, agent_id, 50)
    body = (await api_client.get(f"/v1/agents/{agent_id}/model-context", headers=headers)).json()
    assert len(body["messages"]) == 50 and body["priorPrivateData"] is False

    await post_messages(
        api_client,
        headers,
        agent_id,
        {"role": "agent", "content": "x", "touchedPrivateData": True, "failed": True},
    )
    body = (await api_client.get(f"/v1/agents/{agent_id}/model-context", headers=headers)).json()
    assert body["priorPrivateData"] is True
    assert body["messages"][0]["content"] != "x"


async def test_clear_deletes_messages_keeps_approvals(api_client, api_engine, user):
    me, headers = user
    agent_id = await seed_agent(api_engine, me)
    sibling = await seed_agent(api_engine, me)
    await seed_messages(api_engine, me, agent_id, 4)
    await seed_messages(api_engine, me, sibling, 2)
    card_id = str(uuid4())
    await claim(api_client, headers, agent_id, card_id)

    r = await api_client.delete(f"/v1/agents/{agent_id}/messages", headers=headers)
    assert (r.status_code, r.json()) == (200, {"deleted": 4})
    assert (await page(api_client, headers, agent_id)) == {"messages": [], "nextCursor": None}
    assert len((await page(api_client, headers, sibling))["messages"]) == 2
    again = await claim(api_client, headers, agent_id, card_id)  # the sealed token stays single-use
    assert (again.status_code, again.json()["detail"]) == (409, ANSWERED)
    r = await api_client.delete(f"/v1/agents/{agent_id}/messages", headers=headers)
    assert r.json() == {"deleted": 0}


async def test_malformed_and_foreign_ids_are_404(api_client, api_engine, user, make_user):
    me, headers = user
    other = await make_user()
    foreign = await seed_agent(api_engine, other)
    card = str(uuid4())
    for method, path, body in (
        ("GET", "/v1/agents/{id}/messages", None),
        ("POST", "/v1/agents/{id}/messages", {"items": [{"role": "user", "content": "hi"}]}),
        ("DELETE", "/v1/agents/{id}/messages", None),
        ("GET", "/v1/agents/{id}/model-context", None),
        ("POST", "/v1/agents/{id}/approvals/" + card + "/claim", {"decision": "approved"}),
        ("POST", "/v1/agents/{id}/approvals/" + card + "/result", {"ok": True, "message": "x"}),
    ):
        await assert_not_found_for_bad_ids(api_client, method, path, headers, foreign, json=body)
    mine = await seed_agent(api_engine, me)
    for suffix, body in (
        ("claim", {"decision": "approved"}),
        ("result", {"ok": True, "message": "x"}),
    ):
        r = await api_client.post(
            f"/v1/agents/{mine}/approvals/not-a-uuid/{suffix}", headers=headers, json=body
        )
        assert (r.status_code, r.json()["code"]) == (404, "not_found")
    async with api_engine.connect() as conn:
        assert (await conn.execute(agent_approvals.select())).all() == []

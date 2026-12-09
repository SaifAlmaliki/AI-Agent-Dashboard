import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import null, text
from tests.fixtures.builders import seed_agent, seed_dashboard, seed_task, seed_widget
from tests.helpers import assert_not_found_for_bad_ids

from rca.core.security import sign_run_token
from rca.domains.widgets import repository, service

pytestmark = pytest.mark.integration

SECRET = "x" * 32
GONE = "This widget no longer exists."
GONE_DASHBOARD = "This dashboard no longer exists."
CAP = "This agent already has as many widgets as it can keep. Delete one first."
RECORD_FIELDS = {
    "id",
    "agentId",
    "title",
    "subtitle",
    "design",
    "data",
    "size",
    "layout",
    "appearance",
    "locked",
    "schedule",
    "scheduleEnabled",
    "timezone",
    "dataUpdatedAt",
    "syncError",
    "refreshing",
    "nextRunAt",
}
DETAIL_FIELDS = {
    "id",
    "agentId",
    "dashboardId",
    "status",
    "editsWidgetId",
    "editFields",
    "title",
    "subtitle",
    "data",
    "proposedDesigns",
    "chosenDesign",
    "design",
    "size",
    "layout",
    "appearance",
    "locked",
    "schedule",
    "scheduleEnabled",
    "refreshBrief",
    "timezone",
    "privateBrief",
    "privateData",
    "dataUpdatedAt",
    "lastRunAt",
    "syncError",
    "createdAt",
}
DEFAULT_APPEARANCE = {
    "background": {"kind": "theme"},
    "textColor": None,
    "radius": 16,
    "shadow": "theme",
    "borderWidth": None,
    "borderColor": None,
    "padding": 12,
    "headerAlign": "start",
    "fontScale": 1,
    "fontFamily": "sans",
    "titleWeight": "semibold",
    "titleItalic": False,
    "titleUppercase": False,
    "showTitle": True,
    "showIcon": True,
    "showUpdated": True,
}
# Stored as the app writes them: no `goals`, no `illustration`, no `style`, no `icon` on a figure
DATA = {
    "headline": {
        "label": "Sales",
        "value": "1,204",
        "delta": "+4%",
        "direction": "up",
        "sentiment": "good",
    },
    "stats": [],
    "series": {
        "label": "Sales",
        "points": [{"label": "Mon", "value": 3}, {"label": "Tue", "value": 4.5}],
    },
    "items": [],
    "parts": [],
    "progress": None,
    "note": None,
}
DESIGN = {
    "name": "Classic",
    "form": "trend",
    "theme": "ocean",
    "icon": "bar-chart",
    "logo": None,
    "pattern": "none",
}
RULE = {"kind": "daily", "times": ["08:00", "18:00"]}
FROZEN = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
BOX = {"x": 2, "y": 3, "w": 4, "h": 4}


@pytest.fixture
async def user(make_user, login):
    account = await make_user()
    return account, await login(account)


@pytest.fixture
async def agent(api_engine, user) -> str:
    return await seed_agent(api_engine, user[0]["id"])


@pytest.fixture
async def dashboard(api_engine, user) -> str:
    return await seed_dashboard(api_engine, user[0]["id"])


@pytest.fixture(autouse=True)
def frozen_now(monkeypatch):
    monkeypatch.setattr(service, "utc_now", lambda: FROZEN)


async def widget(
    engine, owner: dict, agent_id: str, dashboard_id: str | None = None, **over
) -> str:
    values = {"data": DATA, "design": DESIGN, "dashboard_id": dashboard_id, **over}
    return await seed_widget(engine, owner["id"], agent_id, **values)


async def stored(engine, widget_id: str) -> dict:
    async with engine.connect() as conn:
        row = (
            (
                await conn.execute(
                    text("SELECT * FROM widgets WHERE id = :i"), {"i": UUID(widget_id)}
                )
            )
            .mappings()
            .one()
        )
    return dict(row)


async def count(engine, sql: str = "SELECT count(*) FROM widgets", **params) -> int:
    async with engine.connect() as conn:
        return (await conn.execute(text(sql), params)).scalar_one()


def run_headers(user_id: str, agent_id: str) -> dict[str, str]:
    token = sign_run_token(
        user_id=user_id, agent_id=agent_id, task_id="task-1", secret=SECRET, ttl_s=300
    )
    return {"Authorization": f"Bearer {token}"}


async def test_every_route_needs_a_signed_in_user(api_client):
    one = "3f2b8c1e-0000-4000-8000-000000000000"
    for method, path, body in (
        ("GET", "/v1/widgets", None),
        ("GET", f"/v1/widgets/{one}", None),
        ("PATCH", f"/v1/widgets/{one}", {"locked": True}),
        ("DELETE", f"/v1/widgets/{one}", None),
        ("POST", f"/v1/widgets/{one}/duplicate", {"layout": None}),
        ("PUT", f"/v1/dashboards/{one}/layout", {"items": []}),
    ):
        r = await api_client.request(method, path, json=body)
        assert (r.status_code, r.json()["code"]) == (401, "unauthorized"), (method, path)


async def test_list_scopes_and_refreshing(api_client, api_engine, user, make_user):
    me, headers = user
    other = await make_user()
    ada = await seed_agent(api_engine, me["id"], "Ada")
    bob = await seed_agent(api_engine, me["id"], "Bob")
    main = await seed_dashboard(api_engine, me["id"], name="Main")
    side = await seed_dashboard(api_engine, me["id"], name="Side")
    first = await widget(api_engine, me, ada, main, title="First")
    second = await widget(api_engine, me, ada, side, title="Second")
    third = await widget(api_engine, me, bob, main, title="Third")
    await widget(api_engine, me, ada, main, status="proposed", title="Proposal")
    await widget(
        api_engine, other, await seed_agent(api_engine, other["id"]), None, title="Not mine"
    )
    for position, widget_id in enumerate((first, second, third)):
        async with api_engine.begin() as conn:
            await conn.execute(
                text(
                    "UPDATE widgets SET created_at = now() - :m * interval '1 minute' WHERE id = :i"
                ),
                {"m": 10 - position, "i": UUID(widget_id)},
            )
    # first is updating, second's update has ended, third's is waiting its turn
    await seed_task(
        api_engine, me["id"], ada, source="widget", widget_id=UUID(first), status="running"
    )
    await seed_task(
        api_engine, me["id"], ada, source="widget", widget_id=UUID(second), status="succeeded"
    )
    await seed_task(
        api_engine, me["id"], bob, source="widget", widget_id=UUID(third), status="queued"
    )

    everything = (await api_client.get("/v1/widgets", headers=headers)).json()
    assert [w["id"] for w in everything] == [third, second, first]  # newest first, no proposals
    assert all(set(w) == RECORD_FIELDS for w in everything)
    assert {w["id"]: w["refreshing"] for w in everything} == {
        first: True,
        second: False,
        third: True,
    }

    async def ids(query: str) -> list[str]:
        r = await api_client.get(f"/v1/widgets?{query}", headers=headers)
        assert r.status_code == 200
        return [w["id"] for w in r.json()]

    assert await ids(f"agentId={ada}") == [second, first]
    assert await ids(f"dashboardId={main}") == [third, first]
    assert await ids(f"agentId={ada}&dashboardId={side}") == [second]
    assert await ids(f"agentId={bob}&dashboardId={side}") == []


async def test_list_query_is_camel_case(api_client, api_engine, user):
    me, headers = user
    ada = await seed_agent(api_engine, me["id"], "Ada")
    bob = await seed_agent(api_engine, me["id"], "Bob")
    main = await seed_dashboard(api_engine, me["id"])
    mine = await widget(api_engine, me, ada, main)
    await widget(api_engine, me, bob, None)

    scoped = await api_client.get(f"/v1/widgets?agentId={ada}", headers=headers)
    assert [w["id"] for w in scoped.json()] == [mine]
    on_dashboard = await api_client.get(f"/v1/widgets?dashboardId={main}", headers=headers)
    assert [w["id"] for w in on_dashboard.json()] == [mine]
    # the snake_case spelling is not a parameter: it scopes nothing
    ignored = await api_client.get(f"/v1/widgets?agent_id={ada}", headers=headers)
    assert len(ignored.json()) == 2


async def test_list_with_ids_that_cannot_be_ids_finds_nothing(api_client, api_engine, user, agent):
    me, headers = user
    await widget(api_engine, me, agent)
    for query in ("agentId=not-a-uuid", "dashboardId=nope", f"agentId={agent}&dashboardId=1"):
        r = await api_client.get(f"/v1/widgets?{query}", headers=headers)
        assert (r.status_code, r.json()) == (200, []), query


async def test_record_carries_the_stored_json_and_the_next_run(api_client, api_engine, user, agent):
    me, headers = user
    scheduled = await widget(api_engine, me, agent, schedule=RULE, timezone="Europe/Berlin")
    paused = await widget(api_engine, me, agent, schedule=RULE, schedule_enabled=False)
    snapshot = await widget(api_engine, me, agent, schedule=RULE, refresh_brief=None)
    never = await widget(api_engine, me, agent)
    odd_zone = await widget(api_engine, me, agent, schedule=RULE, timezone="Mars/Olympus")

    by_id = {w["id"]: w for w in (await api_client.get("/v1/widgets", headers=headers)).json()}
    assert by_id[scheduled]["schedule"] == RULE
    # 10:00 UTC is 11:00 in Berlin, so the next 18:00 there is 17:00 UTC
    assert by_id[scheduled]["nextRunAt"].startswith("2026-12-09T17:00:00")
    assert (by_id[paused]["schedule"], by_id[paused]["nextRunAt"]) == (RULE, None)
    assert (by_id[snapshot]["schedule"], by_id[snapshot]["nextRunAt"]) == (None, None)
    assert (by_id[never]["schedule"], by_id[never]["nextRunAt"]) == (None, None)
    assert (by_id[odd_zone]["schedule"], by_id[odd_zone]["nextRunAt"]) == (RULE, None)
    one = by_id[scheduled]
    assert (one["design"], one["data"]) == (DESIGN, DATA)  # exactly as stored: no added nulls
    assert one["appearance"] == DEFAULT_APPEARANCE
    assert (one["size"], one["layout"], one["locked"]) == ("medium", None, False)
    datetime.fromisoformat(one["dataUpdatedAt"])


async def test_stored_json_is_read_back_unchanged(api_client, api_engine, user, agent):
    """Older designs and data keep their shape: legacy `layouts`/`medium`, no `form`, no `goals`,
    and fields no model knows."""
    me, headers = user
    legacy_layout = {"main": [{"type": "chart", "chartForm": None}], "side": []}
    old_design = {
        "name": "Old",
        "theme": "ocean",
        "icon": "bar-chart",
        "logo": None,
        "pattern": "dots",
        "layouts": {"medium": legacy_layout},
        "medium": legacy_layout,
        "newThing": {"kept": [1, None]},
    }
    rich_data = {
        **DATA,
        "headline": {**DATA["headline"], "icon": "zap"},
        "items": [{"title": "A", "subtitle": None, "meta": None, "url": None, "icon": None}],
        "goals": [{"label": "Steps", "value": 3, "max": 5, "display": None, "icon": None}],
    }
    old = await widget(api_engine, me, agent, design=old_design, data=DATA)
    rich = await widget(api_engine, me, agent, design=DESIGN, data=rich_data)
    by_id = {w["id"]: w for w in (await api_client.get("/v1/widgets", headers=headers)).json()}
    assert (by_id[old]["design"], by_id[old]["data"]) == (old_design, DATA)
    assert "goals" not in by_id[old]["data"] and "style" not in by_id[old]["design"]
    assert by_id[rich]["data"] == rich_data
    detail = (await api_client.get(f"/v1/widgets/{old}", headers=headers)).json()
    assert (detail["design"], detail["data"]) == (old_design, DATA)


async def test_a_widget_that_cannot_be_read_is_left_out(api_client, api_engine, user, agent):
    me, headers = user
    good = await widget(api_engine, me, agent)
    await widget(api_engine, me, agent, data={"headline": 5})
    listed = (await api_client.get("/v1/widgets", headers=headers)).json()
    assert [w["id"] for w in listed] == [good]


async def test_an_unreadable_widget_is_404_and_nothing_is_committed(
    api_client, api_engine, user, agent
):
    """Outside the list a row that can't be read is a deliberate 404, and a change or a copy of it
    is rolled back instead of being committed before the answer fails."""
    me, headers = user
    bad = await widget(api_engine, me, agent, data={"headline": 5})
    gone = {"detail": GONE, "code": "not_found"}

    r = await api_client.get(f"/v1/widgets/{bad}", headers=headers)
    assert (r.status_code, r.json()) == (404, gone)
    r = await api_client.patch(f"/v1/widgets/{bad}", headers=headers, json={"locked": True})
    assert (r.status_code, r.json()) == (404, gone)
    assert (await stored(api_engine, bad))["locked"] is False
    r = await api_client.post(
        f"/v1/widgets/{bad}/duplicate", headers=headers, json={"layout": None}
    )
    assert (r.status_code, r.json()) == (404, gone)
    assert await count(api_engine) == 1


async def test_stored_appearance_and_schedule_are_read_leniently(
    api_client, api_engine, user, agent
):
    me, headers = user
    partial = await widget(api_engine, me, agent, appearance={"radius": 4}, schedule={"kind": "x"})
    broken = await widget(api_engine, me, agent, appearance={"radius": 99})
    by_id = {w["id"]: w for w in (await api_client.get("/v1/widgets", headers=headers)).json()}
    assert by_id[partial]["appearance"] == {**DEFAULT_APPEARANCE, "radius": 4}
    assert by_id[partial]["schedule"] is None
    assert by_id[broken]["appearance"] == DEFAULT_APPEARANCE


async def test_patch_size_appearance_lock(api_client, api_engine, user, agent):
    me, headers = user
    one = await widget(api_engine, me, agent)
    path = f"/v1/widgets/{one}"

    r = await api_client.patch(path, headers=headers, json={"size": "large"})
    assert r.status_code == 200 and set(r.json()) == RECORD_FIELDS
    assert (r.json()["size"], r.json()["locked"]) == ("large", False)
    assert (await stored(api_engine, one))["size"] == "large"

    r = await api_client.patch(path, headers=headers, json={"locked": True})
    assert (r.json()["locked"], r.json()["size"]) == (True, "large")

    custom = {
        "background": {"kind": "gradient", "from": "#1d4ed8", "to": "#0891b2", "angle": 135},
        "textColor": "#FFFFFF",
        "radius": 8,
        "fontScale": 1.2,
        "titleItalic": True,
    }
    r = await api_client.patch(path, headers=headers, json={"appearance": custom})
    assert r.status_code == 200
    filled = {**DEFAULT_APPEARANCE, **custom}  # the defaults are filled in, as zod did
    assert r.json()["appearance"] == filled
    assert (await stored(api_engine, one))["appearance"] == filled
    assert r.json()["locked"] is True  # the lock survives a restyling

    r = await api_client.patch(path, headers=headers, json={"appearance": None})
    assert r.json()["appearance"] == DEFAULT_APPEARANCE
    assert (await stored(api_engine, one))["appearance"] is None  # SQL NULL, not a JSON null
    async with api_engine.connect() as conn:
        is_sql_null = (
            await conn.execute(
                text("SELECT appearance IS NULL FROM widgets WHERE id = :i"), {"i": UUID(one)}
            )
        ).scalar_one()
    assert is_sql_null

    both = await api_client.patch(path, headers=headers, json={"size": "small", "locked": False})
    assert (both.json()["size"], both.json()["locked"]) == ("small", False)
    row = await stored(api_engine, one)
    assert (row["size"], row["locked"], row["design"], row["data"]) == (
        "small",
        False,
        DESIGN,
        DATA,
    )


async def test_patch_includes_whether_it_is_updating(api_client, api_engine, user, agent):
    me, headers = user
    one = await widget(api_engine, me, agent)
    await seed_task(
        api_engine, me["id"], agent, source="widget", widget_id=UUID(one), status="queued"
    )
    r = await api_client.patch(f"/v1/widgets/{one}", headers=headers, json={"locked": True})
    assert r.json()["refreshing"] is True


async def test_patch_refuses_what_the_old_route_refused(api_client, api_engine, user, agent):
    me, headers = user
    one = await widget(api_engine, me, agent)
    bad = [
        {},
        {"size": None},
        {"size": "huge"},
        {"locked": None},
        {"locked": "yes"},
        {"appearance": {"radius": 33}},
        {"appearance": {"background": {"kind": "solid", "color": "red"}}},
        {"appearance": {"shadow": "glow"}},
        {"appearance": {"fontScale": 1.5}},
        {"appearance": {"showTitle": "yes"}},
    ]
    for body in bad:
        r = await api_client.patch(f"/v1/widgets/{one}", headers=headers, json=body)
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request"), body
    row = await stored(api_engine, one)
    assert (row["size"], row["locked"], row["appearance"]) == ("medium", False, None)


async def test_patch_ignores_unknown_appearance_keys_like_zod(api_client, api_engine, user, agent):
    me, headers = user
    one = await widget(api_engine, me, agent)
    r = await api_client.patch(
        f"/v1/widgets/{one}", headers=headers, json={"appearance": {"radius": 4, "glow": 1}}
    )
    assert r.status_code == 200
    assert (await stored(api_engine, one))["appearance"] == {**DEFAULT_APPEARANCE, "radius": 4}


async def test_patch_only_touches_active_widgets(api_client, api_engine, user, agent):
    me, headers = user
    proposal = await widget(api_engine, me, agent, status="proposed")
    r = await api_client.patch(f"/v1/widgets/{proposal}", headers=headers, json={"locked": True})
    assert (r.status_code, r.json()) == (404, {"detail": GONE, "code": "not_found"})
    assert (await stored(api_engine, proposal))["locked"] is False


async def test_delete_removes_the_widget(api_client, api_engine, user, agent, make_user):
    me, headers = user
    one = await widget(api_engine, me, agent)
    proposal = await widget(api_engine, me, agent, status="proposed")
    other = await make_user()
    theirs = await widget(api_engine, other, await seed_agent(api_engine, other["id"]))

    r = await api_client.delete(f"/v1/widgets/{one}", headers=headers)
    assert (r.status_code, r.content) == (204, b"")
    assert (await api_client.delete(f"/v1/widgets/{proposal}", headers=headers)).status_code == 204
    again = await api_client.delete(f"/v1/widgets/{one}", headers=headers)
    assert (again.status_code, again.json()["detail"]) == (404, GONE)
    assert await count(api_engine) == 1
    assert (await stored(api_engine, theirs))["title"] == "Sales"


async def test_delete_leaves_what_pointed_at_the_widget(api_client, api_engine, user, agent):
    me, headers = user
    one = await widget(api_engine, me, agent)
    task = await seed_task(api_engine, me["id"], agent, source="widget", widget_id=UUID(one))
    await api_client.delete(f"/v1/widgets/{one}", headers=headers)
    assert (
        await count(
            api_engine,
            "SELECT count(*) FROM agent_tasks WHERE id = :t AND widget_id IS NULL",
            t=UUID(task),
        )
        == 1
    )


async def test_duplicate_copies_the_widget_unlocked(api_client, api_engine, user, agent, dashboard):
    me, headers = user
    source = await widget(
        api_engine,
        me,
        agent,
        dashboard,
        title="Sales",
        subtitle="Daily",
        size="large",
        locked=True,
        layout=BOX,
        schedule=RULE,
        timezone="Europe/Berlin",
        private_data=True,
        appearance={**DEFAULT_APPEARANCE, "radius": 2},
        sync_error="Old trouble",
    )
    r = await api_client.post(
        f"/v1/widgets/{source}/duplicate", headers=headers, json={"layout": None}
    )
    assert r.status_code == 201 and set(r.json()) == RECORD_FIELDS
    copy = r.json()
    assert copy["id"] != source
    assert (copy["title"], copy["subtitle"], copy["agentId"]) == ("Sales", "Daily", agent)
    assert (copy["design"], copy["data"]) == (DESIGN, DATA)
    assert (copy["size"], copy["layout"], copy["locked"]) == ("large", None, False)
    assert copy["schedule"] == RULE and copy["timezone"] == "Europe/Berlin"
    assert copy["appearance"]["radius"] == 2
    assert (copy["syncError"], copy["refreshing"]) == (None, False)

    row, original = await stored(api_engine, copy["id"]), await stored(api_engine, source)
    assert row["status"] == "active" and str(row["dashboard_id"]) == dashboard
    assert row["user_id"] == me["id"] and row["private_data"] is True
    assert row["refresh_brief"] == original["refresh_brief"]
    assert row["data_updated_at"] == original["data_updated_at"]
    async with api_engine.connect() as conn:
        is_sql_null = (
            await conn.execute(
                text("SELECT layout IS NULL FROM widgets WHERE id = :i"), {"i": UUID(copy["id"])}
            )
        ).scalar_one()
    assert is_sql_null
    assert (original["locked"], original["layout"]) == (True, BOX)  # the original is untouched


async def test_duplicate_into_a_box_takes_the_size_of_that_box(api_client, api_engine, user, agent):
    me, headers = user
    source = await widget(api_engine, me, agent, size="small")
    for box, size in (
        ({"x": 0, "y": 5, "w": 4, "h": 4}, "large"),
        ({"x": 4, "y": 0, "w": 6, "h": 2}, "medium"),
        ({"x": 0, "y": 0, "w": 2, "h": 2}, "small"),
    ):
        r = await api_client.post(
            f"/v1/widgets/{source}/duplicate", headers=headers, json={"layout": box}
        )
        assert r.status_code == 201
        assert (r.json()["layout"], r.json()["size"]) == (box, size)
        assert (await stored(api_engine, r.json()["id"]))["layout"] == box
    r = await api_client.post(
        f"/v1/widgets/{source}/duplicate", headers=headers, json={"layout": {**BOX, "w": 1}}
    )
    assert (r.status_code, r.json()["code"]) == (422, "invalid_request")


async def test_duplicate_of_a_proposal_or_a_design_less_widget_is_404(
    api_client, api_engine, user, agent
):
    me, headers = user
    proposal = await widget(api_engine, me, agent, status="proposed")
    bare = await widget(api_engine, me, agent, design=null())  # SQL NULL
    json_null = await widget(api_engine, me, agent, design=None)  # the JSON value null
    not_a_design = await widget(api_engine, me, agent, design=[])
    for one in (proposal, bare, json_null, not_a_design):
        r = await api_client.post(
            f"/v1/widgets/{one}/duplicate", headers=headers, json={"layout": None}
        )
        assert (r.status_code, r.json()) == (404, {"detail": GONE, "code": "not_found"}), one
    assert await count(api_engine) == 4


async def test_duplicate_counts_toward_the_cap_of_the_agent(api_client, api_engine, user, agent):
    me, headers = user
    other_agent = await seed_agent(api_engine, me["id"], "Bob")
    first = await widget(api_engine, me, agent)
    for _ in range(22):
        await widget(api_engine, me, agent)
    await widget(api_engine, me, agent, status="proposed")  # proposals don't count
    for _ in range(30):
        await widget(api_engine, me, other_agent)  # nor do other agents' widgets
    path = f"/v1/widgets/{first}/duplicate"

    last = await api_client.post(path, headers=headers, json={"layout": None})
    assert last.status_code == 201  # the 24th
    full = await api_client.post(path, headers=headers, json={"layout": None})
    assert (full.status_code, full.json()) == (409, {"detail": CAP, "code": "limit_reached"})
    assert (
        await count(
            api_engine,
            "SELECT count(*) FROM widgets WHERE agent_id = :a AND status = 'active'",
            a=UUID(agent),
        )
        == 24
    )
    # deleting one makes room again
    await api_client.delete(f"/v1/widgets/{last.json()['id']}", headers=headers)
    assert (await api_client.post(path, headers=headers, json={"layout": None})).status_code == 201


async def test_duplicate_caps_at_24(api_client, api_engine, user, agent):
    """Two copies made at once with room for one: exactly one is made, the other is 409."""
    me, headers = user
    first = await widget(api_engine, me, agent)
    for _ in range(22):
        await widget(api_engine, me, agent)
    assert await count(api_engine) == 23
    path = f"/v1/widgets/{first}/duplicate"

    answers = await asyncio.gather(
        *(api_client.post(path, headers=headers, json={"layout": None}) for _ in range(2))
    )
    assert sorted(a.status_code for a in answers) == [201, 409]
    loser = next(a for a in answers if a.status_code == 409)
    assert loser.json() == {"detail": CAP, "code": "limit_reached"}
    assert await count(api_engine) == 24


async def test_duplicate_waits_for_the_agents_widgets_and_counts_after(
    api_client, api_engine, user, agent
):
    """Deterministic version of the race: a test-owned transaction holds the agent's widget rows
    locked. A duplicate must wait for it (so it is the lock, not luck, that serialises copies),
    and must count only after the lock is free, seeing the widget added meanwhile."""
    me, headers = user
    first = await widget(api_engine, me, agent)
    for _ in range(22):
        await widget(api_engine, me, agent)
    path = f"/v1/widgets/{first}/duplicate"

    async with api_engine.connect() as holder:
        async with holder.begin():
            await holder.execute(
                text("SELECT id FROM widgets WHERE agent_id = :a FOR UPDATE"), {"a": UUID(agent)}
            )
            request = asyncio.create_task(
                api_client.post(path, headers=headers, json={"layout": None})
            )
            done, _ = await asyncio.wait({request}, timeout=1.5)
            assert not done, "the duplicate did not wait for the agent's locked widgets"
            await holder.execute(  # the 24th widget arrives while the duplicate waits
                text(
                    "INSERT INTO widgets (user_id, agent_id, status, title, data, design) "
                    "VALUES (:u, :a, 'active', 'Late', '{}', '{}')"
                ),
                {"u": me["id"], "a": UUID(agent)},
            )
        answer = await asyncio.wait_for(request, timeout=10)
    assert (answer.status_code, answer.json()) == (409, {"detail": CAP, "code": "limit_reached"})
    assert await count(api_engine) == 24


async def test_layout_saves_boxes_and_sets_the_size(api_client, api_engine, user, agent, dashboard):
    me, headers = user
    a = await widget(api_engine, me, agent, dashboard, size="medium")
    b = await widget(api_engine, me, agent, dashboard, size="medium")
    c = await widget(api_engine, me, agent, dashboard, size="large", layout=BOX)
    items = [
        {"id": a, "box": {"x": 0, "y": 0, "w": 4, "h": 4}},
        {"id": b, "box": {"x": 4, "y": 0, "w": 2, "h": 2}},
    ]
    r = await api_client.put(
        f"/v1/dashboards/{dashboard}/layout", headers=headers, json={"items": items}
    )
    assert (r.status_code, r.content) == (204, b"")
    rows = {w: await stored(api_engine, w) for w in (a, b, c)}
    assert (rows[a]["layout"], rows[a]["size"]) == (items[0]["box"], "large")
    assert (rows[b]["layout"], rows[b]["size"]) == (items[1]["box"], "small")
    assert (rows[c]["layout"], rows[c]["size"]) == (BOX, "large")  # not sent, not touched
    listed = {w["id"]: w for w in (await api_client.get("/v1/widgets", headers=headers)).json()}
    assert listed[a]["layout"] == items[0]["box"]

    nothing = await api_client.put(
        f"/v1/dashboards/{dashboard}/layout", headers=headers, json={"items": []}
    )
    assert nothing.status_code == 204


async def test_layout_moves_a_box_that_runs_off_the_grid_back_in(
    api_client, api_engine, user, agent, dashboard
):
    me, headers = user
    one = await widget(api_engine, me, agent, dashboard)
    box = {"x": 10, "y": 7, "w": 12, "h": 3}
    await api_client.put(
        f"/v1/dashboards/{dashboard}/layout",
        headers=headers,
        json={"items": [{"id": one, "box": box}]},
    )
    assert (await stored(api_engine, one))["layout"] == {**box, "x": 0}


async def test_layout_ignores_foreign_and_other_dashboard_ids(
    api_client, api_engine, user, agent, dashboard, make_user
):
    me, headers = user
    other_dashboard = await seed_dashboard(api_engine, me["id"], name="Other")
    stranger = await make_user()
    stranger_agent = await seed_agent(api_engine, stranger["id"])
    stranger_dashboard = await seed_dashboard(api_engine, stranger["id"])
    mine = await widget(api_engine, me, agent, dashboard)
    elsewhere = await widget(api_engine, me, agent, other_dashboard, layout=BOX)
    proposal = await widget(api_engine, me, agent, dashboard, status="proposed")
    theirs = await widget(
        api_engine, stranger, stranger_agent, dashboard
    )  # my dashboard id, their widget
    theirs_at_home = await widget(api_engine, stranger, stranger_agent, stranger_dashboard)
    moved = {"x": 6, "y": 6, "w": 6, "h": 2}
    items = [
        {"id": w, "box": moved}
        for w in (mine, elsewhere, proposal, theirs, theirs_at_home, str(uuid4()))
    ]

    r = await api_client.put(
        f"/v1/dashboards/{dashboard}/layout", headers=headers, json={"items": items}
    )
    assert r.status_code == 204
    assert (await stored(api_engine, mine))["layout"] == moved
    for untouched in (elsewhere, proposal, theirs, theirs_at_home):
        row = await stored(api_engine, untouched)
        assert row["layout"] != moved, untouched
    assert (await stored(api_engine, elsewhere))["layout"] == BOX


async def test_layout_is_all_or_none(api_client, api_engine, user, agent, dashboard, monkeypatch):
    me, headers = user
    a = await widget(api_engine, me, agent, dashboard, layout=BOX)
    b = await widget(api_engine, me, agent, dashboard, layout=BOX)
    original = repository.set_layout
    calls = 0

    async def fails_second(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("the database went away")
        return await original(*args, **kwargs)

    monkeypatch.setattr(repository, "set_layout", fails_second)
    moved = {"x": 0, "y": 0, "w": 2, "h": 2}
    with pytest.raises(RuntimeError, match="went away"):  # the test client re-raises a 500
        await api_client.put(
            f"/v1/dashboards/{dashboard}/layout",
            headers=headers,
            json={"items": [{"id": a, "box": moved}, {"id": b, "box": moved}]},
        )
    assert calls == 2
    assert [(await stored(api_engine, w))["layout"] for w in (a, b)] == [BOX, BOX]


async def test_layout_updates_widgets_in_id_order(
    api_client, api_engine, user, agent, dashboard, monkeypatch
):
    """Always the same order, the one duplicate locks in, so the two can't deadlock; an id sent
    twice keeps its last box."""
    me, headers = user
    ids = sorted([await widget(api_engine, me, agent, dashboard) for _ in range(4)])
    seen: list[tuple[str, dict]] = []
    original = repository.set_layout

    async def recording(conn, user_id, dashboard_id, widget_id, box, size):
        seen.append((str(widget_id), box))
        return await original(conn, user_id, dashboard_id, widget_id, box, size)

    monkeypatch.setattr(repository, "set_layout", recording)
    first, last = {"x": 0, "y": 0, "w": 2, "h": 2}, {"x": 4, "y": 0, "w": 4, "h": 4}
    items = [{"id": w, "box": first} for w in (ids[3], ids[1], ids[2], ids[0])]
    items.append({"id": ids[3], "box": last})
    r = await api_client.put(
        f"/v1/dashboards/{dashboard}/layout", headers=headers, json={"items": items}
    )
    assert r.status_code == 204
    assert [widget_id for widget_id, _ in seen] == [ids[0], ids[1], ids[2], ids[3], ids[3]]
    assert (await stored(api_engine, ids[3]))["layout"] == last


async def test_layout_refuses_a_body_that_is_not_a_layout(
    api_client, api_engine, user, agent, dashboard
):
    me, headers = user
    one = await widget(api_engine, me, agent, dashboard)
    path = f"/v1/dashboards/{dashboard}/layout"
    good = {"id": one, "box": BOX}
    for body in (
        {},
        {"items": None},
        {"items": [{"id": "nope", "box": BOX}]},
        {"items": [{"id": one, "box": {**BOX, "w": 13}}]},
        {"items": [{"id": one, "box": {**BOX, "x": 11}}]},
        {"items": [{"id": one}]},
        {"items": [good] * 201},
    ):
        r = await api_client.put(path, headers=headers, json=body)
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request"), str(body)[:60]
    ok = await api_client.put(path, headers=headers, json={"items": [good] * 200})
    assert ok.status_code == 204


async def test_get_returns_every_column_in_any_status(
    api_client, api_engine, user, agent, dashboard
):
    me, headers = user
    original = await widget(api_engine, me, agent, dashboard)
    proposal = await widget(
        api_engine,
        me,
        agent,
        dashboard,
        status="proposed",
        design=None,
        proposed_designs=[DESIGN, {**DESIGN, "name": "Other"}],
        edits_widget_id=UUID(original),
        edit_fields=["title", "data"],
        private_brief=True,
        refresh_brief="Read it.",
        schedule=RULE,
        last_run_at=FROZEN,
    )
    r = await api_client.get(f"/v1/widgets/{proposal}", headers=headers)
    assert r.status_code == 200
    detail = r.json()
    assert set(detail) == DETAIL_FIELDS
    assert (detail["status"], detail["design"], detail["chosenDesign"]) == ("proposed", None, None)
    assert detail["proposedDesigns"] == [DESIGN, {**DESIGN, "name": "Other"}]
    assert (detail["editsWidgetId"], detail["editFields"]) == (original, ["title", "data"])
    assert (detail["privateBrief"], detail["refreshBrief"], detail["schedule"]) == (
        True,
        "Read it.",
        RULE,
    )
    assert detail["dashboardId"] == dashboard and detail["lastRunAt"].startswith(
        "2026-12-09T10:00:00"
    )
    assert detail["data"] == DATA

    active = (await api_client.get(f"/v1/widgets/{original}", headers=headers)).json()
    assert set(active) == DETAIL_FIELDS
    assert (active["status"], active["design"], active["proposedDesigns"]) == ("active", DESIGN, [])


async def test_run_token_reads_only_its_agents_widgets(
    api_client, api_engine, user, agent, make_user
):
    me, headers = user
    other_agent = await seed_agent(api_engine, me["id"], "Bob")
    mine = await widget(api_engine, me, agent)
    same_user_other_agent = await widget(api_engine, me, other_agent)
    stranger = await make_user()
    theirs = await widget(api_engine, stranger, await seed_agent(api_engine, stranger["id"]))
    run = run_headers(me["id"], agent)

    ok = await api_client.get(f"/v1/widgets/{mine}", headers=run)
    assert ok.status_code == 200 and ok.json()["id"] == mine
    for hidden in (same_user_other_agent, theirs):
        r = await api_client.get(f"/v1/widgets/{hidden}", headers=run)
        assert (r.status_code, r.json()) == (404, {"detail": GONE, "code": "not_found"})
    # the owner sees both of their own agents' widgets
    assert (
        await api_client.get(f"/v1/widgets/{same_user_other_agent}", headers=headers)
    ).status_code == 200
    # nothing else is open to a background run
    for method, path, body in (
        ("GET", "/v1/widgets", None),
        ("PATCH", f"/v1/widgets/{mine}", {"locked": True}),
        ("DELETE", f"/v1/widgets/{mine}", None),
        ("POST", f"/v1/widgets/{mine}/duplicate", {"layout": None}),
        ("PUT", f"/v1/dashboards/{uuid4()}/layout", {"items": []}),
    ):
        r = await api_client.request(method, path, headers=run, json=body)
        assert (r.status_code, r.json()["code"]) == (403, "run_not_allowed"), (method, path)
    assert await count(api_engine) == 3


async def test_malformed_and_foreign_ids_are_404(api_client, api_engine, user, make_user):
    me, headers = user
    stranger = await make_user()
    stranger_agent = await seed_agent(api_engine, stranger["id"])
    stranger_dashboard = await seed_dashboard(api_engine, stranger["id"])
    foreign = await widget(api_engine, stranger, stranger_agent, stranger_dashboard)
    proof = {"detail": GONE, "code": "not_found"}

    for method, template, body in (
        ("GET", "/v1/widgets/{id}", None),
        ("PATCH", "/v1/widgets/{id}", {"locked": True}),
        ("DELETE", "/v1/widgets/{id}", None),
        ("POST", "/v1/widgets/{id}/duplicate", {"layout": None}),
    ):
        await assert_not_found_for_bad_ids(
            api_client, method, template, headers, foreign, json=body
        )
        r = await api_client.request(
            method, template.format(id=foreign), headers=headers, json=body
        )
        assert r.json() == proof, (method, r.text)
    await assert_not_found_for_bad_ids(
        api_client,
        "PUT",
        "/v1/dashboards/{id}/layout",
        headers,
        stranger_dashboard,
        json={"items": []},
    )
    r = await api_client.put(
        f"/v1/dashboards/{stranger_dashboard}/layout", headers=headers, json={"items": []}
    )
    assert r.json() == {"detail": GONE_DASHBOARD, "code": "not_found"}
    row = await stored(api_engine, foreign)
    assert (row["locked"], row["title"]) == (False, "Sales")  # nothing of theirs changed
    assert await count(api_engine) == 1

import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import null, text
from structlog.testing import capture_logs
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
LONG_AGO = datetime(2020, 1, 1, tzinfo=UTC)  # before any database clock a test can run on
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


# ---- proposals, picks, data, schedule, refresh ----

FULL = "This agent has the most widgets it can have."
FULL_DELETE = "This agent has the most widgets it can have. Delete one first."
DESIGNS_GONE = "These designs are no longer available. Ask the agent to make new ones."
PICKED = "You've already picked a design for this widget."
APPLIED = "You've already applied this change."
TARGET_GONE = "This widget was deleted, so there's nothing to change."
NEED_DASHBOARD = "Create a dashboard first."
NO_SCHEDULE = "This widget has no update task to schedule."
NO_TASK = "This widget has no update task."
REPEAT = "A widget's updates need to repeat."
OTHER_DESIGN = {**DESIGN, "name": "Bars", "form": "bars", "theme": "sunshine"}
NEW_DATA = {**DATA, "headline": {**DATA["headline"], "value": "2,000"}, "note": "fresh"}
TWICE_DAILY = {"kind": "daily", "times": ["06:00", "21:00"]}


class Kicks:
    """Stands in for the dispatcher: counts the kicks instead of dispatching."""

    def __init__(self) -> None:
        self.kicks = 0

    def kick(self) -> None:
        self.kicks += 1


@pytest.fixture
def jobs(api_app) -> Kicks:
    api_app.state.runtime.jobs = kicks = Kicks()
    return kicks


def proposal_body(**over) -> dict:
    return {
        "title": "Sales",
        "subtitle": None,
        "data": DATA,
        "designs": [DESIGN, OTHER_DESIGN],
        "schedule": RULE,
        "refreshBrief": "Read today's sales.",
        "timezone": "UTC",
        "isPrivate": False,
        **over,
    }


async def propose(api_client, headers, agent_id: str, **over) -> str:
    r = await api_client.post(
        f"/v1/agents/{agent_id}/widget-proposals", headers=headers, json=proposal_body(**over)
    )
    assert r.status_code == 201, r.text
    assert set(r.json()) == {"id"}
    return r.json()["id"]


def pick(dashboard_id: str | None = None, index: int = 0, design: dict | None = None) -> dict:
    return {
        "design": index,
        "resolvedDesign": design or {**DESIGN, "form": "trend"},
        "dashboardId": dashboard_id,
    }


async def seed_many(engine, owner: dict, agent_id: str, how_many: int) -> None:
    for _ in range(how_many):
        await widget(engine, owner, agent_id)


async def test_proposal_prunes_old_and_checks_room(api_client, api_engine, user, agent):
    me, headers = user
    other_agent = await seed_agent(api_engine, me["id"], "Bob")
    stale = await widget(api_engine, me, agent, status="proposed", design=null())
    recent = await widget(api_engine, me, agent, status="proposed", design=null())
    stale_elsewhere = await widget(api_engine, me, other_agent, status="proposed", design=null())
    async with api_engine.begin() as conn:
        for widget_id, days in ((stale, 8), (recent, 1), (stale_elsewhere, 8)):
            await conn.execute(
                text("UPDATE widgets SET created_at = now() - :d * interval '1 day' WHERE id = :i"),
                {"d": days, "i": UUID(widget_id)},
            )

    created = await propose(api_client, headers, agent)

    async with api_engine.connect() as conn:
        left = {
            str(r[0])
            for r in await conn.execute(text("SELECT id FROM widgets WHERE status = 'proposed'"))
        }
    assert left == {recent, stale_elsewhere, created}  # only this agent's week-old one went
    row = await stored(api_engine, created)
    assert (row["status"], row["title"], row["subtitle"], row["user_id"]) == (
        "proposed",
        "Sales",
        None,
        me["id"],
    )
    assert (row["data"], row["proposed_designs"]) == (DATA, [DESIGN, OTHER_DESIGN])
    assert (row["schedule"], row["refresh_brief"], row["timezone"]) == (
        RULE,
        "Read today's sales.",
        "UTC",
    )
    assert (row["private_brief"], row["private_data"]) == (False, False)
    assert (row["edits_widget_id"], row["edit_fields"], row["dashboard_id"]) == (None, None, None)
    assert row["design"] is None and row["chosen_design"] is None

    # a full agent (24 active widgets) takes no more proposals to add one ...
    await seed_many(api_engine, me, agent, 23)
    target = await widget(api_engine, me, agent)
    r = await api_client.post(
        f"/v1/agents/{agent}/widget-proposals", headers=headers, json=proposal_body()
    )
    assert (r.status_code, r.json()) == (409, {"detail": FULL, "code": "limit_reached"})
    # ... but one that edits a widget it already has needs no room
    edit = {"widgetId": target, "fields": ["title"]}
    r = await api_client.post(
        f"/v1/agents/{agent}/widget-proposals", headers=headers, json=proposal_body(edit=edit)
    )
    assert r.status_code == 201
    row = await stored(api_engine, r.json()["id"])
    assert (str(row["edits_widget_id"]), row["edit_fields"]) == (target, ["title"])


async def test_proposal_refuses_what_cannot_be_proposed(
    api_client, api_engine, user, agent, make_user
):
    me, headers = user
    path = f"/v1/agents/{agent}/widget-proposals"
    stranger = await make_user()
    stranger_agent = await seed_agent(api_engine, stranger["id"])
    other_agent = await seed_agent(api_engine, me["id"], "Bob")
    mine_elsewhere = await widget(api_engine, me, other_agent)
    proposed = await widget(api_engine, me, agent, status="proposed", design=null())

    async def post(**over):
        return await api_client.post(path, headers=headers, json=proposal_body(**over))

    once = {"kind": "once", "date": "2027-01-01", "time": "09:00"}
    r = await post(schedule=once)
    assert (r.status_code, r.json()) == (400, {"detail": REPEAT, "code": "bad_schedule"})
    r = await post(timezone="Mars/Olympus")
    assert (r.status_code, r.json()["detail"]) == (400, "That timezone isn't recognized.")
    r = await post(schedule=None, refreshBrief=None, timezone="Mars/Olympus")
    assert r.status_code == 201  # no schedule, no timezone to check

    for edit in (
        {"widgetId": mine_elsewhere, "fields": ["title"]},  # another agent's widget
        {"widgetId": proposed, "fields": ["title"]},  # not an active widget
        {"widgetId": str(uuid4()), "fields": ["title"]},
    ):
        r = await post(edit=edit)
        assert (r.status_code, r.json()) == (404, {"detail": GONE, "code": "not_found"}), edit
    for bad in (
        {"designs": []},
        {"designs": [DESIGN] * 5},
        {"edit": {"widgetId": mine_elsewhere, "fields": []}},
        {"edit": {"widgetId": mine_elsewhere, "fields": ["colour"]}},
        {"isPrivate": "no"},
        {"data": {"headline": 5}},
        {"timezone": "x" * 65},
    ):
        r = await post(**bad)
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request"), bad

    r = await api_client.post(
        f"/v1/agents/{stranger_agent}/widget-proposals", headers=headers, json=proposal_body()
    )
    assert (r.status_code, r.json()["detail"]) == (404, "This agent no longer exists.")
    await assert_not_found_for_bad_ids(
        api_client,
        "POST",
        "/v1/agents/{id}/widget-proposals",
        headers,
        stranger_agent,
        json=proposal_body(),
    )


async def test_proposal_stores_a_normalised_rule(api_client, api_engine, user, agent):
    _, headers = user
    created = await propose(
        api_client, headers, agent, schedule={"kind": "daily", "times": ["21:00", "06:00", "06:00"]}
    )
    assert (await stored(api_engine, created))["schedule"] == TWICE_DAILY


async def test_select_activates_once(api_client, api_engine, user, agent, dashboard):
    """A double click with room for exactly one more widget: one pick wins and the other is the
    409 of today, not the "agent is full" 400 that the winner's own widget would cause."""
    me, headers = user
    await seed_many(api_engine, me, agent, 23)
    created = await propose(api_client, headers, agent)
    path = f"/v1/widgets/{created}/select"

    answers = await asyncio.gather(
        *(api_client.post(path, headers=headers, json=pick(dashboard)) for _ in range(2))
    )

    assert sorted(a.status_code for a in answers) == [200, 409]
    loser = next(a for a in answers if a.status_code == 409)
    assert loser.json() == {"detail": PICKED, "code": "already_picked"}
    won = next(a for a in answers if a.status_code == 200).json()
    assert won["kind"] == "added" and set(won["widget"]) == RECORD_FIELDS
    assert won["widget"]["id"] == created
    assert (won["widget"]["size"], won["widget"]["layout"], won["widget"]["locked"]) == (
        "medium",
        None,
        False,
    )
    assert won["widget"]["design"] == {**DESIGN, "form": "trend"}
    assert won["widget"]["schedule"] == RULE and won["widget"]["refreshing"] is False
    row = await stored(api_engine, created)
    assert (row["status"], str(row["dashboard_id"]), row["chosen_design"]) == (
        "active",
        dashboard,
        0,
    )
    assert row["design"] == {**DESIGN, "form": "trend"}
    assert row["last_run_at"] is not None and row["data_updated_at"] is not None
    assert await count(api_engine, "SELECT count(*) FROM widgets WHERE status = 'active'") == 24
    again = await api_client.post(path, headers=headers, json=pick(dashboard))
    assert (again.status_code, again.json()["detail"]) == (409, PICKED)


async def test_two_picks_of_one_proposal_wait_for_the_agents_widgets_and_one_wins(
    api_client, api_engine, user, agent, dashboard
):
    """Deterministic version of the double click: a test-owned transaction holds the agent's
    active widgets locked, so both picks get past the first checks and wait on it; when it lets
    go the proposal is taken once and the other pick is 409."""
    me, headers = user
    await seed_many(api_engine, me, agent, 3)
    created = await propose(api_client, headers, agent)
    path = f"/v1/widgets/{created}/select"

    async with api_engine.connect() as holder:
        async with holder.begin():
            await holder.execute(
                text("SELECT id FROM widgets WHERE agent_id = :a AND status = 'active' FOR UPDATE"),
                {"a": UUID(agent)},
            )
            requests = [
                asyncio.create_task(api_client.post(path, headers=headers, json=pick(dashboard)))
                for _ in range(2)
            ]
            done, _ = await asyncio.wait(requests, timeout=1.5)
            assert not done, "the picks did not wait for the agent's locked widgets"
        answers = await asyncio.wait_for(asyncio.gather(*requests), timeout=10)

    assert sorted(a.status_code for a in answers) == [200, 409]
    loser = next(a for a in answers if a.status_code == 409)
    assert loser.json() == {"detail": PICKED, "code": "already_picked"}
    assert await count(api_engine, "SELECT count(*) FROM widgets WHERE status = 'active'") == 4


async def test_select_takes_the_second_design(api_client, api_engine, user, agent, dashboard):
    _, headers = user
    created = await propose(api_client, headers, agent)
    chosen = {**OTHER_DESIGN, "form": "bars"}
    r = await api_client.post(
        f"/v1/widgets/{created}/select", headers=headers, json=pick(dashboard, 1, chosen)
    )
    assert r.status_code == 200 and r.json()["widget"]["design"] == chosen
    row = await stored(api_engine, created)
    assert (row["chosen_design"], row["design"]) == (1, chosen)
    # the proposed designs stay as they were offered
    assert row["proposed_designs"] == [DESIGN, OTHER_DESIGN]


async def test_select_refuses_what_cannot_be_picked(
    api_client, api_engine, user, agent, dashboard, make_user
):
    me, headers = user
    created = await propose(api_client, headers, agent, designs=[DESIGN])
    path = f"/v1/widgets/{created}/select"
    gone = {"detail": DESIGNS_GONE, "code": "not_found"}

    r = await api_client.post(path, headers=headers, json=pick(dashboard, 1))  # only one design
    assert (r.status_code, r.json()) == (404, gone)
    r = await api_client.post(
        f"/v1/widgets/{uuid4()}/select", headers=headers, json=pick(dashboard)
    )
    assert (r.status_code, r.json()) == (404, gone)
    for bad in (
        {**pick(dashboard), "design": 4},
        {**pick(dashboard), "design": -1},
        {**pick(dashboard), "design": "0"},
        {"design": 0, "dashboardId": dashboard},  # no resolved design
        {**pick(dashboard), "dashboardId": "nope"},
    ):
        r = await api_client.post(path, headers=headers, json=bad)
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request"), bad

    no_dashboard = await api_client.post(path, headers=headers, json=pick(None))
    assert (no_dashboard.status_code, no_dashboard.json()["detail"]) == (400, NEED_DASHBOARD)
    stranger = await make_user()
    their_dashboard = await seed_dashboard(api_engine, stranger["id"])
    foreign = await api_client.post(path, headers=headers, json=pick(their_dashboard))
    assert (foreign.status_code, foreign.json()["detail"]) == (400, NEED_DASHBOARD)
    assert (await stored(api_engine, created))["status"] == "proposed"  # nothing was taken

    # a proposal that was already picked
    live = await widget(api_engine, me, agent, dashboard, proposed_designs=[DESIGN])
    r = await api_client.post(f"/v1/widgets/{live}/select", headers=headers, json=pick(dashboard))
    assert (r.status_code, r.json()["detail"]) == (409, PICKED)
    await assert_not_found_for_bad_ids(
        api_client, "POST", "/v1/widgets/{id}/select", headers, str(uuid4()), json=pick(dashboard)
    )


async def test_select_stops_at_24_widgets_and_keeps_the_proposal(
    api_client, api_engine, user, agent, dashboard
):
    me, headers = user
    created = await propose(api_client, headers, agent)
    await seed_many(api_engine, me, agent, 24)
    r = await api_client.post(
        f"/v1/widgets/{created}/select", headers=headers, json=pick(dashboard)
    )
    assert (r.status_code, r.json()) == (400, {"detail": FULL_DELETE, "code": "limit_reached"})
    assert (await stored(api_engine, created))["status"] == "proposed"
    assert await count(api_engine, "SELECT count(*) FROM widgets WHERE status = 'active'") == 24


async def test_select_waits_for_the_agents_widgets_and_counts_after(
    api_client, api_engine, user, agent, dashboard
):
    """Deterministic version of the race, as for a copy: a test-owned transaction holds the
    agent's active widgets locked. The pick must wait for it, and count only after the lock is
    free, seeing the widget added meanwhile."""
    me, headers = user
    await seed_many(api_engine, me, agent, 23)
    created = await propose(api_client, headers, agent)

    async with api_engine.connect() as holder:
        async with holder.begin():
            await holder.execute(
                text("SELECT id FROM widgets WHERE agent_id = :a AND status = 'active' FOR UPDATE"),
                {"a": UUID(agent)},
            )
            request = asyncio.create_task(
                api_client.post(
                    f"/v1/widgets/{created}/select", headers=headers, json=pick(dashboard)
                )
            )
            done, _ = await asyncio.wait({request}, timeout=1.5)
            assert not done, "the pick did not wait for the agent's locked widgets"
            await holder.execute(  # the 24th widget arrives while the pick waits
                text(
                    "INSERT INTO widgets (user_id, agent_id, status, title, data, design) "
                    "VALUES (:u, :a, 'active', 'Late', '{}', '{}')"
                ),
                {"u": me["id"], "a": UUID(agent)},
            )
        answer = await asyncio.wait_for(request, timeout=10)
    assert (answer.status_code, answer.json()) == (
        400,
        {"detail": FULL_DELETE, "code": "limit_reached"},
    )
    assert (await stored(api_engine, created))["status"] == "proposed"
    assert await count(api_engine, "SELECT count(*) FROM widgets WHERE status = 'active'") == 24


async def edit_of(
    api_client, headers, agent_id: str, target: str, fields: list[str], **over
) -> str:
    return await propose(
        api_client,
        headers,
        agent_id,
        edit={"widgetId": target, "fields": fields},
        title="New title",
        subtitle="New subtitle",
        data=NEW_DATA,
        schedule=TWICE_DAILY,
        refreshBrief="Read it again.",
        timezone="Europe/Berlin",
        **over,
    )


async def test_select_edit_moves_only_listed_fields(api_client, api_engine, user, agent, dashboard):
    me, headers = user
    target = await widget(
        api_engine,
        me,
        agent,
        dashboard,
        title="Sales",
        subtitle="Daily",
        schedule=RULE,
        size="large",
        layout=BOX,
        locked=True,
        sync_error="Old trouble",
        last_run_at=LONG_AGO,
    )
    before = await stored(api_engine, target)

    # a new title only: data, design and schedule stay
    proposal = await edit_of(api_client, headers, agent, target, ["title"], isPrivate=True)
    r = await api_client.post(f"/v1/widgets/{proposal}/select", headers=headers, json=pick())
    assert r.status_code == 200 and r.json()["kind"] == "edited"
    assert (r.json()["widget"]["id"], r.json()["widget"]["title"]) == (target, "New title")
    row = await stored(api_engine, target)
    assert row["title"] == "New title"
    for column in (
        "subtitle",
        "data",
        "design",
        "schedule",
        "refresh_brief",
        "timezone",
        "private_data",
        "private_brief",
        "data_updated_at",
        "last_run_at",
        "sync_error",
        "size",
        "layout",
        "locked",
        "dashboard_id",
    ):
        assert row[column] == before[column], column
    spent = await stored(api_engine, proposal)
    assert (spent["status"], spent["chosen_design"]) == ("applied", 0)

    # data: replaced, the flag only rises, the stamp moves and the old error is cleared
    proposal = await edit_of(api_client, headers, agent, target, ["data"], isPrivate=True)
    r = await api_client.post(f"/v1/widgets/{proposal}/select", headers=headers, json=pick())
    assert r.status_code == 200
    row = await stored(api_engine, target)
    assert row["data"] == NEW_DATA and row["private_data"] is True
    assert (row["private_brief"], row["sync_error"]) == (False, None)
    assert row["data_updated_at"] > before["data_updated_at"]
    assert (row["title"], row["design"], row["schedule"]) == ("New title", DESIGN, RULE)

    proposal = await edit_of(api_client, headers, agent, target, ["data"], isPrivate=False)
    await api_client.post(f"/v1/widgets/{proposal}/select", headers=headers, json=pick())
    assert (await stored(api_engine, target))["private_data"] is True  # never lowered here

    # design and schedule: the resolved design, the new brief and rule, the clock restarts
    proposal = await edit_of(
        api_client, headers, agent, target, ["design", "schedule"], isPrivate=True
    )
    r = await api_client.post(
        f"/v1/widgets/{proposal}/select", headers=headers, json=pick(design=OTHER_DESIGN)
    )
    assert r.status_code == 200 and r.json()["widget"]["design"] == OTHER_DESIGN
    row = await stored(api_engine, target)
    assert row["design"] == OTHER_DESIGN and row["data"] == NEW_DATA
    assert (row["schedule"], row["refresh_brief"], row["timezone"]) == (
        TWICE_DAILY,
        "Read it again.",
        "Europe/Berlin",
    )
    assert row["private_brief"] is True and row["last_run_at"] > LONG_AGO
    assert r.json()["widget"]["schedule"] == TWICE_DAILY
    assert (row["size"], row["layout"], row["locked"]) == ("large", BOX, True)


async def test_select_edit_can_remove_the_schedule(api_client, api_engine, user, agent, dashboard):
    me, headers = user
    target = await widget(api_engine, me, agent, dashboard, schedule=RULE)
    proposal = await propose(
        api_client,
        headers,
        agent,
        edit={"widgetId": target, "fields": ["schedule"]},
        schedule=None,
        refreshBrief=None,
    )
    r = await api_client.post(f"/v1/widgets/{proposal}/select", headers=headers, json=pick())
    assert r.status_code == 200 and r.json()["widget"]["schedule"] is None
    async with api_engine.connect() as conn:
        nulls = (
            await conn.execute(
                text("SELECT schedule IS NULL, refresh_brief IS NULL FROM widgets WHERE id = :i"),
                {"i": UUID(target)},
            )
        ).one()
    assert tuple(nulls) == (True, True)  # SQL NULL, not a JSON null


async def test_select_edit_of_a_widget_that_is_gone_changes_nothing(
    api_client, api_engine, user, agent, dashboard
):
    me, headers = user
    gone = {"detail": TARGET_GONE, "code": "not_found"}
    # the widget stopped being an active widget with a design
    for change in ("status = 'proposed'", "design = NULL"):
        target = await widget(api_engine, me, agent, dashboard)
        proposal = await edit_of(api_client, headers, agent, target, ["title"])
        async with api_engine.begin() as conn:
            await conn.execute(
                text(f"UPDATE widgets SET {change} WHERE id = :i"), {"i": UUID(target)}
            )
        r = await api_client.post(f"/v1/widgets/{proposal}/select", headers=headers, json=pick())
        assert (r.status_code, r.json()) == (404, gone), change
        assert (await stored(api_engine, proposal))["status"] == "proposed"  # not used up

    # it is deleted while the pick waits for it (its proposals go with it)
    target = await widget(api_engine, me, agent, dashboard)
    proposal = await edit_of(api_client, headers, agent, target, ["title"])
    async with api_engine.connect() as holder:
        async with holder.begin():
            await holder.execute(text("DELETE FROM widgets WHERE id = :i"), {"i": UUID(target)})
            request = asyncio.create_task(
                api_client.post(f"/v1/widgets/{proposal}/select", headers=headers, json=pick())
            )
            done, _ = await asyncio.wait({request}, timeout=1.5)
            assert not done
        answer = await asyncio.wait_for(request, timeout=10)
    assert (answer.status_code, answer.json()) == (404, gone)


async def test_edit_apply_once(api_client, api_engine, user, agent, dashboard):
    """Two applies of one proposal: the widget is locked, so both get past the first checks and
    wait on it; one then wins and the other is "You've already applied this change."."""
    me, headers = user
    target = await widget(api_engine, me, agent, dashboard)
    proposal = await edit_of(api_client, headers, agent, target, ["title"])
    path = f"/v1/widgets/{proposal}/select"

    async with api_engine.connect() as holder:
        async with holder.begin():
            await holder.execute(
                text("SELECT id FROM widgets WHERE id = :i FOR UPDATE"), {"i": UUID(target)}
            )
            requests = [
                asyncio.create_task(api_client.post(path, headers=headers, json=pick()))
                for _ in range(2)
            ]
            done, _ = await asyncio.wait(requests, timeout=1.5)
            assert not done, "the applies did not wait for the widget"
        answers = await asyncio.wait_for(asyncio.gather(*requests), timeout=10)

    assert sorted(a.status_code for a in answers) == [200, 409]
    loser = next(a for a in answers if a.status_code == 409)
    assert loser.json() == {"detail": APPLIED, "code": "already_applied"}
    assert (await stored(api_engine, target))["title"] == "New title"
    # later, the proposal is simply taken
    later = await api_client.post(path, headers=headers, json=pick())
    assert (later.status_code, later.json()["detail"]) == (409, PICKED)


async def test_two_edits_of_one_widget_apply_one_after_the_other(
    api_client, api_engine, user, agent, dashboard
):
    me, headers = user
    target = await widget(api_engine, me, agent, dashboard)
    first = await edit_of(api_client, headers, agent, target, ["title"])
    second = await propose(
        api_client,
        headers,
        agent,
        edit={"widgetId": target, "fields": ["subtitle"]},
        subtitle="Sub 2",
    )
    answers = await asyncio.gather(
        *(
            api_client.post(f"/v1/widgets/{p}/select", headers=headers, json=pick())
            for p in (first, second)
        )
    )
    assert [a.status_code for a in answers] == [200, 200]
    row = await stored(api_engine, target)
    assert (row["title"], row["subtitle"]) == ("New title", "Sub 2")


async def test_widget_payloads_round_trip_unchanged(api_client, api_engine, user, agent, dashboard):
    """Designs with legacy `layouts` and `medium`, data without `goals` and figures without `icon`:
    what is proposed, picked and written comes back from a GET exactly as it was sent, with no
    null added."""
    _, headers = user
    legacy = {"main": [{"type": "chart", "chartForm": None}], "side": []}
    old_design = {
        "name": "Old",
        "theme": "ocean",
        "icon": "bar-chart",
        "logo": None,
        "pattern": "dots",
        "layouts": {"medium": legacy},
        "medium": legacy,
        "newThing": {"kept": [1, None]},
    }
    chosen = {
        "name": "Old",
        "form": None,
        "theme": "ocean",
        "icon": "bar-chart",
        "logo": None,
        "pattern": "dots",
    }
    item = {"title": "A", "subtitle": None, "meta": None, "url": None, "icon": None}
    lean_data = {**DATA, "items": [item]}
    assert "goals" not in lean_data and "icon" not in lean_data["headline"]

    created = await propose(
        api_client, headers, agent, data=lean_data, designs=[old_design, DESIGN]
    )
    proposed = (await api_client.get(f"/v1/widgets/{created}", headers=headers)).json()
    assert (proposed["data"], proposed["proposedDesigns"]) == (lean_data, [old_design, DESIGN])
    assert "goals" not in proposed["data"] and proposed["design"] is None
    assert proposed["schedule"] == RULE and proposed["status"] == "proposed"

    r = await api_client.post(
        f"/v1/widgets/{created}/select", headers=headers, json=pick(dashboard, 0, chosen)
    )
    assert r.status_code == 200
    assert (r.json()["widget"]["data"], r.json()["widget"]["design"]) == (lean_data, chosen)
    live = (await api_client.get(f"/v1/widgets/{created}", headers=headers)).json()
    assert (live["data"], live["design"]) == (lean_data, chosen)
    assert live["proposedDesigns"] == [old_design, DESIGN]  # the offered designs are untouched
    listed = {w["id"]: w for w in (await api_client.get("/v1/widgets", headers=headers)).json()}
    assert (listed[created]["data"], listed[created]["design"]) == (lean_data, chosen)

    figure = {"label": "A", "value": "1", "delta": None, "direction": None, "sentiment": None}
    written = {**DATA, "stats": [figure]}
    r = await api_client.post(
        f"/v1/widgets/{created}/data",
        headers=headers,
        json={"data": written, "isPrivate": False, "appendSeries": False},
    )
    assert r.status_code == 204
    after = (await api_client.get(f"/v1/widgets/{created}", headers=headers)).json()
    assert after["data"] == written and after["design"] == chosen
    assert (await stored(api_engine, created))["data"] == written


def series(*points: tuple[str, float]) -> dict:
    return {
        **DATA,
        "series": {"label": "Sales", "points": [{"label": n, "value": v} for n, v in points]},
    }


def post_data(api_client, headers, widget_id: str, data: dict, **over):
    body = {"data": data, "isPrivate": False, "appendSeries": False, **over}
    return api_client.post(f"/v1/widgets/{widget_id}/data", headers=headers, json=body)


async def test_data_write_replaces_and_clears_the_error(api_client, api_engine, user, agent):
    me, headers = user
    one = await widget(api_engine, me, agent, private_data=True, sync_error="Old trouble")
    before = await stored(api_engine, one)
    r = await post_data(api_client, headers, one, NEW_DATA)
    assert (r.status_code, r.content) == (204, b"")
    row = await stored(api_engine, one)
    assert (row["data"], row["sync_error"], row["private_data"]) == (NEW_DATA, None, False)
    assert row["data_updated_at"] > before["data_updated_at"] and row["design"] == DESIGN
    await post_data(api_client, headers, one, NEW_DATA, isPrivate=True)
    assert (await stored(api_engine, one))["private_data"] is True


async def test_data_append_keeps_last_60_and_is_serialised(api_client, api_engine, user, agent):
    me, headers = user
    names = [f"d{n}" for n in range(59)]
    one = await widget(api_engine, me, agent, data=series(*[(n, 1) for n in names]))

    # a label already there moves to the end with its new value; the history is cut to 60
    r = await post_data(
        api_client, headers, one, series(("d3", 9), ("fresh", 5)), appendSeries=True
    )
    assert r.status_code == 204
    points = (await stored(api_engine, one))["data"]["series"]["points"]
    assert [p["label"] for p in points] == [n for n in names if n != "d3"] + ["d3", "fresh"]
    assert len(points) == 60 and points[-2:] == [
        {"label": "d3", "value": 9},
        {"label": "fresh", "value": 5},
    ]
    await post_data(api_client, headers, one, series(("later", 1)), appendSeries=True)
    points = (await stored(api_engine, one))["data"]["series"]["points"]
    assert len(points) == 60 and points[0]["label"] == "d1" and points[-1]["label"] == "later"

    # no history to add to, or no new series: the new data goes in as it is
    bare = await widget(api_engine, me, agent, data={**DATA, "series": None})
    await post_data(api_client, headers, bare, series(("a", 1)), appendSeries=True)
    stored_series = (await stored(api_engine, bare))["data"]["series"]
    assert stored_series["points"] == [{"label": "a", "value": 1}]
    await post_data(api_client, headers, bare, {**DATA, "series": None}, appendSeries=True)
    assert (await stored(api_engine, bare))["data"]["series"] is None


async def test_two_appends_at_once_both_land(api_client, api_engine, user, agent):
    """Deterministic: a test-owned transaction holds the widget, both appends queue on it, and
    when it lets go neither overwrites the other."""
    me, headers = user
    one = await widget(api_engine, me, agent, data=series(("d0", 1)))
    async with api_engine.connect() as holder:
        async with holder.begin():
            await holder.execute(
                text("SELECT id FROM widgets WHERE id = :i FOR UPDATE"), {"i": UUID(one)}
            )
            requests = [
                asyncio.create_task(
                    post_data(api_client, headers, one, series((name, 2)), appendSeries=True)
                )
                for name in ("left", "right")
            ]
            done, _ = await asyncio.wait(requests, timeout=1.5)
            assert not done, "the appends did not wait for the widget"
        answers = await asyncio.wait_for(asyncio.gather(*requests), timeout=10)
    assert [a.status_code for a in answers] == [204, 204]
    labels = [p["label"] for p in (await stored(api_engine, one))["data"]["series"]["points"]]
    assert sorted(labels) == ["d0", "left", "right"]


async def test_data_write_is_for_active_widgets_the_caller_may_reach(
    api_client, api_engine, user, agent, make_user
):
    me, headers = user
    other_agent = await seed_agent(api_engine, me["id"], "Bob")
    mine = await widget(api_engine, me, agent)
    elsewhere = await widget(api_engine, me, other_agent)
    proposal = await widget(api_engine, me, agent, status="proposed", design=null())
    stranger = await make_user()
    theirs = await widget(api_engine, stranger, await seed_agent(api_engine, stranger["id"]))
    run = run_headers(me["id"], agent)

    ok = await post_data(api_client, run, mine, NEW_DATA)  # a background run, its own agent
    assert ok.status_code == 204 and (await stored(api_engine, mine))["data"] == NEW_DATA
    for hidden in (elsewhere, proposal, theirs, str(uuid4())):
        r = await post_data(api_client, run, hidden, NEW_DATA)
        assert (r.status_code, r.json()) == (404, {"detail": GONE, "code": "not_found"}), hidden
    for hidden in (proposal, theirs):
        r = await post_data(api_client, headers, hidden, NEW_DATA)
        assert (r.status_code, r.json()["detail"]) == (404, GONE)
    assert (await stored(api_engine, theirs))["data"] == DATA
    assert (await post_data(api_client, headers, elsewhere, NEW_DATA)).status_code == 204

    for bad in ({"data": NEW_DATA}, {"data": NEW_DATA, "isPrivate": "no", "appendSeries": False}):
        r = await api_client.post(f"/v1/widgets/{mine}/data", headers=headers, json=bad)
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request")
    await assert_not_found_for_bad_ids(
        api_client,
        "POST",
        "/v1/widgets/{id}/data",
        headers,
        theirs,
        json={"data": NEW_DATA, "isPrivate": False, "appendSeries": False},
    )


async def test_schedule_patch_rules(api_client, api_engine, user, agent):
    me, headers = user
    one = await widget(api_engine, me, agent, schedule=RULE, last_run_at=LONG_AGO)
    path = f"/v1/widgets/{one}/schedule"

    async def patch(body: dict):
        return await api_client.patch(path, headers=headers, json=body)

    # a one-time update would leave a card that silently stops
    once = {"kind": "once", "date": "2027-01-01", "time": "09:00"}
    r = await patch({"rule": once})
    assert (r.status_code, r.json()) == (400, {"detail": REPEAT, "code": "bad_schedule"})
    r = await patch({"timezone": "Mars/Olympus"})
    assert (r.status_code, r.json()["detail"]) == (400, "That timezone isn't recognized.")
    for bad in (
        {"rule": {"kind": "daily", "times": ["25:00"]}},
        {"enabled": "no"},
        {"timezone": "x" * 65},
    ):
        r = await patch(bad)
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request"), bad
    assert (await stored(api_engine, one))["last_run_at"] == LONG_AGO  # nothing moved

    # nothing changes: no move, the clock keeps running
    r = await patch({})
    assert (r.status_code, r.json()["moved"], r.json()["enabledChanged"]) == (200, False, False)
    assert set(r.json()) == {"widget", "moved", "enabledChanged"}
    assert set(r.json()["widget"]) == RECORD_FIELDS
    assert (await stored(api_engine, one))["last_run_at"] == LONG_AGO
    r = await patch({"rule": {"kind": "daily", "times": ["18:00", "08:00"]}})  # the same, unsorted
    assert (r.json()["moved"], r.json()["widget"]["schedule"]) == (False, RULE)

    # moved: the new rule is stored in order, and the next update counts from now
    moving = {"rule": {"kind": "daily", "times": ["21:00", "06:00"]}, "timezone": "Europe/Berlin"}
    r = await patch(moving)
    assert r.status_code == 200 and (r.json()["moved"], r.json()["enabledChanged"]) == (True, False)
    widget_now = r.json()["widget"]
    assert (widget_now["schedule"], widget_now["timezone"]) == (TWICE_DAILY, "Europe/Berlin")
    assert widget_now["nextRunAt"].startswith("2026-12-09T20:00:00")  # 21:00 in Berlin
    row = await stored(api_engine, one)
    assert (row["schedule"], row["timezone"]) == (TWICE_DAILY, "Europe/Berlin")
    assert row["last_run_at"] > LONG_AGO
    moved_at = row["last_run_at"]

    # pausing keeps the clock; resuming restarts it
    r = await patch({"enabled": False})
    assert (r.json()["moved"], r.json()["enabledChanged"]) == (False, True)
    assert (r.json()["widget"]["scheduleEnabled"], r.json()["widget"]["nextRunAt"]) == (
        False,
        None,
    )
    assert (await stored(api_engine, one))["last_run_at"] == moved_at
    async with api_engine.begin() as conn:
        await conn.execute(
            text("UPDATE widgets SET last_run_at = :t WHERE id = :i"),
            {"t": LONG_AGO, "i": UUID(one)},
        )
    r = await patch({"enabled": True})
    assert (r.json()["moved"], r.json()["enabledChanged"]) == (False, True)
    assert (await stored(api_engine, one))["last_run_at"] > LONG_AGO
    r = await patch({"enabled": True})  # already on
    assert r.json()["enabledChanged"] is False


async def test_schedule_patch_needs_an_update_task_and_an_active_widget(
    api_client, api_engine, user, agent, make_user
):
    me, headers = user
    snapshot = await widget(api_engine, me, agent, schedule=RULE, refresh_brief=None)
    unscheduled = await widget(api_engine, me, agent)
    proposal = await widget(api_engine, me, agent, status="proposed", design=null(), schedule=RULE)
    for one in (snapshot, unscheduled):
        r = await api_client.patch(
            f"/v1/widgets/{one}/schedule", headers=headers, json={"enabled": False}
        )
        assert (r.status_code, r.json()["detail"]) == (400, NO_SCHEDULE), one
    stranger = await make_user()
    theirs = await widget(
        api_engine, stranger, await seed_agent(api_engine, stranger["id"]), schedule=RULE
    )
    for one in (proposal, theirs):
        r = await api_client.patch(
            f"/v1/widgets/{one}/schedule", headers=headers, json={"enabled": False}
        )
        assert (r.status_code, r.json()["detail"]) == (404, GONE), one
    await assert_not_found_for_bad_ids(
        api_client, "PATCH", "/v1/widgets/{id}/schedule", headers, theirs, json={"enabled": False}
    )
    assert (await stored(api_engine, theirs))["schedule_enabled"] is True


async def test_refresh_queues_once(api_client, api_engine, user, agent, jobs):
    me, headers = user
    one = await widget(api_engine, me, agent, schedule=RULE)
    path = f"/v1/widgets/{one}/refresh"

    first = await api_client.post(path, headers=headers)
    assert (first.status_code, first.json()) == (202, {"queued": True})
    assert jobs.kicks == 1
    async with api_engine.connect() as conn:
        result = await conn.execute(
            text("SELECT * FROM agent_tasks WHERE widget_id = :w"), {"w": UUID(one)}
        )
        task = result.mappings().one()
    assert (task["status"], task["source"], task["title"], task["prompt"]) == (
        "queued",
        "widget",
        "Update: Sales",
        "Read today's sales.",
    )
    assert (task["user_id"], str(task["agent_id"])) == (me["id"], agent)
    assert (await stored(api_engine, one))["last_run_at"] is not None

    again = await api_client.post(path, headers=headers)
    assert (again.status_code, again.json()) == (202, {"queued": False})
    assert jobs.kicks == 1  # nothing new to hand out
    assert await count(api_engine, "SELECT count(*) FROM agent_tasks") == 1
    listed = (await api_client.get("/v1/widgets", headers=headers)).json()
    assert listed[0]["refreshing"] is True


async def test_refresh_refuses_what_cannot_update(
    api_client, api_engine, user, agent, jobs, make_user
):
    me, headers = user
    snapshot = await widget(api_engine, me, agent, refresh_brief=None)
    proposal = await widget(api_engine, me, agent, status="proposed", design=null())
    stranger = await make_user()
    theirs = await widget(api_engine, stranger, await seed_agent(api_engine, stranger["id"]))
    r = await api_client.post(f"/v1/widgets/{snapshot}/refresh", headers=headers)
    assert (r.status_code, r.json()) == (400, {"detail": NO_TASK, "code": "no_update_task"})
    for one in (proposal, theirs):
        r = await api_client.post(f"/v1/widgets/{one}/refresh", headers=headers)
        assert (r.status_code, r.json()["detail"]) == (404, GONE)
    await assert_not_found_for_bad_ids(
        api_client, "POST", "/v1/widgets/{id}/refresh", headers, theirs
    )
    assert await count(api_engine, "SELECT count(*) FROM agent_tasks") == 0 and jobs.kicks == 0


async def test_widgets_get_is_a_pure_read(api_client, api_engine, user, agent, dashboard):
    """An overdue widget is not started by looking at it: the worker does that."""
    me, headers = user
    overdue = await widget(api_engine, me, agent, dashboard, schedule=RULE, last_run_at=LONG_AGO)
    before = await stored(api_engine, overdue)
    for _ in range(2):
        r = await api_client.get(f"/v1/widgets?dashboardId={dashboard}", headers=headers)
        assert r.status_code == 200 and r.json()[0]["refreshing"] is False
        assert (await api_client.get(f"/v1/widgets/{overdue}", headers=headers)).status_code == 200
    assert await count(api_engine, "SELECT count(*) FROM agent_tasks") == 0
    assert await stored(api_engine, overdue) == before


async def test_every_new_route_needs_a_signed_in_user(api_client):
    one = "3f2b8c1e-0000-4000-8000-000000000000"
    data = {"data": DATA, "isPrivate": False, "appendSeries": False}
    for method, path, body in (
        ("POST", f"/v1/agents/{one}/widget-proposals", proposal_body()),
        ("POST", f"/v1/widgets/{one}/select", pick(one)),
        ("POST", f"/v1/widgets/{one}/data", data),
        ("PATCH", f"/v1/widgets/{one}/schedule", {"enabled": False}),
        ("POST", f"/v1/widgets/{one}/refresh", None),
    ):
        r = await api_client.request(method, path, json=body)
        assert (r.status_code, r.json()["code"]) == (401, "unauthorized"), (method, path)


async def test_a_background_run_may_only_write_data(api_client, api_engine, user, agent):
    me, _ = user
    one = await widget(api_engine, me, agent, schedule=RULE)
    run = run_headers(me["id"], agent)
    for method, path, body in (
        ("POST", f"/v1/agents/{agent}/widget-proposals", proposal_body()),
        ("POST", f"/v1/widgets/{one}/select", pick(str(uuid4()))),
        ("PATCH", f"/v1/widgets/{one}/schedule", {"enabled": False}),
        ("POST", f"/v1/widgets/{one}/refresh", None),
    ):
        r = await api_client.request(method, path, headers=run, json=body)
        assert (r.status_code, r.json()["code"]) == (403, "run_not_allowed"), (method, path)


async def test_update_now_and_the_sweep_for_one_widget_queue_one_update_without_deadlocking(
    api_client, api_engine, user, agent, jobs
):
    """Both claims lock the widget first and insert the task after, so when one holds the widget
    the other just waits: a test-owned transaction holds it, "Update now" and the overdue sweep
    both queue up behind it, and when it lets go exactly one update is queued."""
    me, headers = user
    one = await widget(api_engine, me, agent, schedule=RULE, last_run_at=LONG_AGO)

    with capture_logs() as logs:
        async with api_engine.connect() as holder:
            async with holder.begin():
                await holder.execute(
                    text("SELECT id FROM widgets WHERE id = :i FOR UPDATE"), {"i": UUID(one)}
                )
                refresh = asyncio.create_task(
                    api_client.post(f"/v1/widgets/{one}/refresh", headers=headers)
                )
                sweep = asyncio.create_task(
                    service.claim_overdue_widgets(api_engine, datetime.now(UTC))
                )
                done, _ = await asyncio.wait({refresh, sweep}, timeout=1.5)
                assert not done, "a claim did not wait for the locked widget"
            answer, swept = await asyncio.wait_for(asyncio.gather(refresh, sweep), timeout=10)

    assert answer.status_code == 202
    assert (
        int(answer.json()["queued"]) + swept == 1
    )  # one of them queued it, the other found it taken
    assert await count(api_engine, "SELECT count(*) FROM agent_tasks") == 1
    assert [e for e in logs if e["log_level"] == "error"] == []


async def agent_delete_in_flight(engine, agent_id: str, then):
    """A test-owned transaction holding what an agent delete holds first (the agent row). `then`
    gets a function that reports whether a widget row is still free for anyone else to lock."""

    async def widget_is_free(widget_id: str) -> bool:
        async with engine.connect() as probe:
            try:
                await probe.execute(
                    text("SELECT 1 FROM widgets WHERE id = :i FOR UPDATE NOWAIT"),
                    {"i": UUID(widget_id)},
                )
            except Exception:
                return False
            return True

    async with engine.connect() as holder:
        async with holder.begin():
            await holder.execute(
                text("SELECT 1 FROM agents WHERE id = :a FOR UPDATE"), {"a": UUID(agent_id)}
            )
            await then(widget_is_free)


async def test_a_duplicate_takes_the_agent_before_any_widget(api_client, api_engine, user, agent):
    me, headers = user
    source = await widget(api_engine, me, agent)

    async def attempt(widget_is_free):
        request = asyncio.create_task(
            api_client.post(
                f"/v1/widgets/{source}/duplicate", headers=headers, json={"layout": None}
            )
        )
        done, _ = await asyncio.wait({request}, timeout=1.5)
        assert not done, "the duplicate did not wait for the agent"
        assert await widget_is_free(source), "the duplicate locked a widget before the agent"
        attempt.request = request

    await agent_delete_in_flight(api_engine, agent, attempt)
    assert (await asyncio.wait_for(attempt.request, timeout=10)).status_code == 201


async def test_a_pick_takes_the_agent_before_any_widget(
    api_client, api_engine, user, agent, dashboard
):
    me, headers = user
    existing = await widget(api_engine, me, agent)
    created = await propose(api_client, headers, agent)

    async def attempt(widget_is_free):
        request = asyncio.create_task(
            api_client.post(f"/v1/widgets/{created}/select", headers=headers, json=pick(dashboard))
        )
        done, _ = await asyncio.wait({request}, timeout=1.5)
        assert not done, "the pick did not wait for the agent"
        assert await widget_is_free(existing), "the pick locked a widget before the agent"
        attempt.request = request

    await agent_delete_in_flight(api_engine, agent, attempt)
    assert (await asyncio.wait_for(attempt.request, timeout=10)).status_code == 200


async def test_applying_an_edit_takes_the_agent_before_the_widget(
    api_client, api_engine, user, agent, dashboard
):
    me, headers = user
    target = await widget(api_engine, me, agent, dashboard)
    proposal = await edit_of(api_client, headers, agent, target, ["title"])

    async def attempt(widget_is_free):
        request = asyncio.create_task(
            api_client.post(f"/v1/widgets/{proposal}/select", headers=headers, json=pick())
        )
        done, _ = await asyncio.wait({request}, timeout=1.5)
        assert not done, "the apply did not wait for the agent"
        assert await widget_is_free(target), "the apply locked the widget before the agent"
        attempt.request = request

    await agent_delete_in_flight(api_engine, agent, attempt)
    assert (await asyncio.wait_for(attempt.request, timeout=10)).status_code == 200

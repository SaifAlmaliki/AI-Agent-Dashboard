import json
from datetime import datetime

import pytest
from sqlalchemy import insert, text
from tests.helpers import assert_not_found_for_bad_ids

from rca.db.app_tables import dashboards

pytestmark = pytest.mark.integration

DASHBOARD_FIELDS = {
    "id",
    "name",
    "icon",
    "color",
    "template",
    "appearance",
    "createdAt",
    "updatedAt",
}
NEW = {"name": "  Line 3  ", "icon": "rocket", "color": "blue", "template": "blank"}
NO_NAME = "Please give your dashboard a name."
TOO_LONG = "Name must be 40 characters or fewer."
GONE = "This dashboard no longer exists."

GRADIENT = {"kind": "gradient", "from": "#1d4ed8", "to": "#0891b2", "angle": 135}
IMAGE = {"kind": "image", "url": "https://example.com/a.jpg?x=1", "dim": 40}
APPEARANCES = [
    {"background": {"kind": "theme"}, "pattern": "none", "compact": True},
    {"background": {"kind": "solid", "color": "#0F172A"}, "pattern": "dots", "compact": False},
    {"background": GRADIENT, "pattern": "grid", "compact": True},
    {"background": IMAGE, "pattern": "none", "compact": False},
]


@pytest.fixture
async def user(make_user, login):
    account = await make_user()
    return account, await login(account)


async def stored_appearance(engine, dashboard_id: str):
    async with engine.connect() as conn:
        return (
            await conn.execute(
                text("SELECT appearance FROM dashboards WHERE id = :i"), {"i": dashboard_id}
            )
        ).scalar()


async def seed(engine, owner: dict, **over) -> str:
    async with engine.begin() as conn:
        result = await conn.execute(
            insert(dashboards)
            .values(
                user_id=owner["id"],
                **{"name": "Seeded", "icon": "bot", "color": "red", "template": "blank", **over},
            )
            .returning(dashboards.c.id)
        )
        return str(result.scalar_one())


async def test_every_route_needs_a_signed_in_user(api_client):
    for method, path, body in (
        ("GET", "/v1/dashboards", None),
        ("POST", "/v1/dashboards", NEW),
        (
            "PATCH",
            "/v1/dashboards/3f2b8c1e-0000-4000-8000-000000000000/appearance",
            {"appearance": None},
        ),
    ):
        r = await api_client.request(method, path, json=body)
        assert (r.status_code, r.json()["code"]) == (401, "unauthorized"), path


async def test_list_is_owner_scoped_oldest_first(api_client, api_engine, user, make_user):
    me, headers = user
    other = await make_user()
    assert (await api_client.get("/v1/dashboards", headers=headers)).json() == []
    first = await seed(api_engine, me, name="First")
    await seed(api_engine, other, name="Not mine")
    second = await seed(api_engine, me, name="Second")
    async with api_engine.begin() as conn:
        await conn.execute(
            text("UPDATE dashboards SET created_at = now() - interval '1 day' WHERE id = :i"),
            {"i": first},
        )

    r = await api_client.get("/v1/dashboards", headers=headers)
    assert r.status_code == 200
    listed = r.json()
    assert [d["id"] for d in listed] == [first, second]
    assert [d["name"] for d in listed] == ["First", "Second"]
    assert all(set(d) == DASHBOARD_FIELDS for d in listed)
    assert listed[0]["appearance"] is None
    datetime.fromisoformat(listed[0]["createdAt"])
    datetime.fromisoformat(listed[0]["updatedAt"])


async def test_create_returns_the_dashboard_trimmed(api_client, api_engine, user):
    me, headers = user
    r = await api_client.post("/v1/dashboards", headers=headers, json=NEW)
    assert r.status_code == 201
    body = r.json()
    assert set(body) == DASHBOARD_FIELDS
    assert (body["name"], body["icon"], body["color"], body["template"]) == (
        "Line 3",
        "rocket",
        "blue",
        "blank",
    )
    assert body["appearance"] is None
    async with api_engine.connect() as conn:
        owner = (
            await conn.execute(
                text("SELECT user_id FROM dashboards WHERE id = :i"), {"i": body["id"]}
            )
        ).scalar()
    assert owner == me["id"]
    listed = (await api_client.get("/v1/dashboards", headers=headers)).json()
    assert [d["id"] for d in listed] == [body["id"]]


async def test_create_validates_name(api_client, user):
    _, headers = user

    async def post(**over):
        return await api_client.post("/v1/dashboards", headers=headers, json={**NEW, **over})

    for blank in ("", "   ", "\t\n"):
        r = await post(name=blank)
        assert (r.status_code, r.json()) == (400, {"detail": NO_NAME, "code": "name_required"})
    r = await post(name="x" * 41)
    assert (r.status_code, r.json()) == (400, {"detail": TOO_LONG, "code": "name_too_long"})
    assert (
        await post(name=f"  {'x' * 40}  ")
    ).status_code == 201  # the limit is on the trimmed name


async def test_create_name_has_a_hard_cap_far_above_the_published_limit(api_client, user):
    _, headers = user
    long = await api_client.post(
        "/v1/dashboards", headers=headers, json={**NEW, "name": "x" * 1000}
    )
    assert (long.status_code, long.json()["code"]) == (400, "name_too_long")
    huge = await api_client.post(
        "/v1/dashboards", headers=headers, json={**NEW, "name": "x" * 1001}
    )
    assert (huge.status_code, huge.json()["code"]) == (422, "invalid_request")
    assert (await api_client.get("/v1/dashboards", headers=headers)).json() == []


async def test_create_refuses_keys_that_are_not_keys(api_client, user):
    _, headers = user
    for field, value in (
        ("icon", "Rocket"),
        ("icon", ""),
        ("color", "blue; drop"),
        ("template", "a" * 41),
        ("template", None),
    ):
        r = await api_client.post("/v1/dashboards", headers=headers, json={**NEW, field: value})
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request"), (field, value)
    assert (await api_client.get("/v1/dashboards", headers=headers)).json() == []


async def test_appearance_set_and_reset_to_null(api_client, api_engine, user):
    _, headers = user
    created = (await api_client.post("/v1/dashboards", headers=headers, json=NEW)).json()
    path = f"/v1/dashboards/{created['id']}/appearance"
    appearance = {
        "background": {"kind": "solid", "color": "#2563eb"},
        "pattern": "dots",
        "compact": False,
    }

    r = await api_client.patch(path, headers=headers, json={"appearance": appearance})
    assert (r.status_code, r.content) == (204, b"")
    assert await stored_appearance(api_engine, created["id"]) == appearance
    listed = (await api_client.get("/v1/dashboards", headers=headers)).json()[0]
    assert listed["appearance"] == appearance
    assert datetime.fromisoformat(listed["updatedAt"]) > datetime.fromisoformat(
        created["updatedAt"]
    )

    r = await api_client.patch(path, headers=headers, json={"appearance": None})
    assert (r.status_code, r.content) == (204, b"")
    assert await stored_appearance(api_engine, created["id"]) is None
    assert (await api_client.get("/v1/dashboards", headers=headers)).json()[0]["appearance"] is None


async def test_appearance_round_trips_unchanged(api_client, api_engine, user):
    """What the browser sends is what is stored (the same bytes as the zod-parsed object Node used
    to write) and what comes back: every background kind, the `from` key, no added nulls."""
    _, headers = user
    created = (await api_client.post("/v1/dashboards", headers=headers, json=NEW)).json()
    path = f"/v1/dashboards/{created['id']}/appearance"
    for appearance in APPEARANCES:
        r = await api_client.patch(path, headers=headers, json={"appearance": appearance})
        assert r.status_code == 204, appearance
        assert await stored_appearance(api_engine, created["id"]) == appearance
        listed = (await api_client.get("/v1/dashboards", headers=headers)).json()[0]
        assert listed["appearance"] == appearance
        assert json.dumps(listed["appearance"], sort_keys=True) == json.dumps(
            appearance, sort_keys=True
        )


async def test_appearance_fills_in_defaults_like_the_old_zod_schema(api_client, api_engine, user):
    _, headers = user
    created = (await api_client.post("/v1/dashboards", headers=headers, json=NEW)).json()
    path = f"/v1/dashboards/{created['id']}/appearance"
    defaults = {"background": {"kind": "theme"}, "pattern": "none", "compact": True}
    for sent, kept in (
        ({}, defaults),
        ({"pattern": "grid"}, {**defaults, "pattern": "grid"}),
        (
            {"background": {"kind": "solid", "color": "#abcdef"}, "extra": 1},
            {**defaults, "background": {"kind": "solid", "color": "#abcdef"}},
        ),
    ):
        r = await api_client.patch(path, headers=headers, json={"appearance": sent})
        assert r.status_code == 204, sent
        assert await stored_appearance(api_engine, created["id"]) == kept


async def test_appearance_refuses_what_the_old_schema_refused(api_client, user):
    _, headers = user
    created = (await api_client.post("/v1/dashboards", headers=headers, json=NEW)).json()
    path = f"/v1/dashboards/{created['id']}/appearance"
    bad = [
        {"background": {"kind": "solid", "color": "red"}},
        {"background": {"kind": "solid", "color": "#12345"}},
        {"background": {"kind": "solid"}},
        {"background": {"kind": "plaid"}},
        {"background": {**GRADIENT, "angle": 361}},
        {"background": {**GRADIENT, "angle": -1}},
        {"background": {**GRADIENT, "angle": 90.5}},
        {"background": {**GRADIENT, "from": "#fff"}},
        {"background": {**IMAGE, "url": "http://example.com/a.jpg"}},
        {"background": {**IMAGE, "url": "javascript:alert(1)"}},
        {"background": {**IMAGE, "url": "not a url"}},
        {"background": {**IMAGE, "url": "https://example.com/" + "a" * 2048}},
        {"background": {**IMAGE, "dim": 86}},
        {"background": {**IMAGE, "dim": -1}},
        {"pattern": "zigzag"},
        {"compact": "yes"},
    ]
    for appearance in bad:
        r = await api_client.patch(path, headers=headers, json={"appearance": appearance})
        assert (r.status_code, r.json()["code"]) == (422, "invalid_request"), appearance
    missing = await api_client.patch(path, headers=headers, json={})
    assert missing.status_code == 422  # null is allowed, absent is not


async def test_stored_appearance_is_read_leniently(api_client, api_engine, user):
    """A row written by older code: a missing field is filled in, one that no longer validates
    reads as the default look (null), never a 500."""
    me, headers = user
    partial = await seed(api_engine, me, appearance={"pattern": "dots"})
    broken = await seed(api_engine, me, appearance={"pattern": "zigzag", "compact": "x"})
    listed = {
        d["id"]: d["appearance"]
        for d in (await api_client.get("/v1/dashboards", headers=headers)).json()
    }
    assert listed[partial] == {"background": {"kind": "theme"}, "pattern": "dots", "compact": True}
    assert listed[broken] is None


async def test_malformed_and_foreign_ids_are_404(api_client, api_engine, user, make_user):
    _, headers = user
    other = await make_user()
    foreign = await seed(api_engine, other, name="Theirs")
    await assert_not_found_for_bad_ids(
        api_client,
        "PATCH",
        "/v1/dashboards/{id}/appearance",
        headers,
        foreign,
        json={"appearance": None},
    )
    r = await api_client.patch(
        f"/v1/dashboards/{foreign}/appearance",
        headers=headers,
        json={"appearance": APPEARANCES[1]},
    )
    assert r.json() == {"detail": GONE, "code": "not_found"}
    assert await stored_appearance(api_engine, foreign) is None  # nothing of theirs changed
    unknown = "3f2b8c1e-0000-4000-8000-000000000000"
    r = await api_client.patch(
        f"/v1/dashboards/{unknown}/appearance", headers=headers, json={"appearance": None}
    )
    assert (r.status_code, r.json()["code"]) == (404, "not_found")

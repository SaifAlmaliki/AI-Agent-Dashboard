import importlib
import inspect
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from sqlalchemy import Row, func, insert
from sqlalchemy.ext.asyncio import AsyncConnection

from rca.core.db import create_engine
from rca.db.app_tables import agent_schedules, users, widgets
from rca.domains.agents import repository as agents_repository
from rca.domains.auth import repository as auth
from rca.domains.browsers import repository as browsers_repository
from rca.domains.dashboards import repository as dashboards_repository
from rca.domains.messages import repository as messages_repository
from rca.domains.schedules import repository as schedules_repository
from rca.domains.tasks import repository as tasks_repository
from rca.domains.usage import repository as usage_repository
from rca.domains.users import repository as users_repository
from rca.domains.widgets import repository as widgets_repository

pytestmark = pytest.mark.integration

DOMAINS = Path(__file__).resolve().parents[2] / "src" / "rca" / "domains"

# "<domain>.<function>" -> a call that runs the repository function once against the migrated
# database. Each domain task adds its entries; a function without one fails the test below.
SMOKE_CALLS: dict[str, Callable[[AsyncConnection], Awaitable[object]]] = {
    "auth.find_user_by_email": lambda c: auth.find_user_by_email(c, "a@example.com"),
    "auth.register_failed_sign_in": lambda c: auth.register_failed_sign_in(
        c, "u1", max_failures=5, lock_for=timedelta(minutes=15)
    ),
    "auth.mark_signed_in": lambda c: auth.mark_signed_in(c, "u1"),
    "auth.create_session": lambda c: _create_session(c),
    "auth.find_session": lambda c: auth.find_session(c, "hash", datetime.now(UTC)),
    "auth.slide_session": lambda c: auth.slide_session(c, "hash", datetime.now(UTC)),
    "auth.delete_session": lambda c: auth.delete_session(c, "hash"),
    "auth.revoke_sessions": lambda c: auth.revoke_sessions(c, "u1", "hash"),
    "auth.password_hash": lambda c: auth.password_hash(c, "u1"),
    "auth.set_password": lambda c: auth.set_password(c, "u1", "x", must_change=False),
    "auth.is_user_active": lambda c: auth.is_user_active(c, "u1"),
    "auth.user_principal_row": lambda c: auth.user_principal_row(c, "u1"),
    "auth.has_active_admin": lambda c: auth.has_active_admin(c),
    "users.list_users": lambda c: users_repository.list_users(c),
    "users.insert_user": lambda c: users_repository.insert_user(
        c,
        name="N",
        email="n@example.com",
        role="operator",
        password_hash="x",
        must_change_password=True,
    ),
    "users.lock_active_admin_ids": lambda c: users_repository.lock_active_admin_ids(c),
    "users.find_user": lambda c: users_repository.find_user(c, "u1"),
    "users.set_role": lambda c: users_repository.set_role(c, "u1", "engineer"),
    "users.set_disabled": lambda c: users_repository.set_disabled(c, "u1", True),
    "users.promote_to_admin": lambda c: users_repository.promote_to_admin(c, "u1", "x"),
    "users.delete_user": lambda c: users_repository.delete_user(c, "u1"),
    "users.browsers_of": lambda c: users_repository.browsers_of(c, "u1"),
    "agents.list_agents": lambda c: agents_repository.list_agents(c, "u1"),
    "agents.find_agent": lambda c: agents_repository.find_agent(c, "u1", UUID(int=1)),
    "agents.hold_agent": lambda c: agents_repository.hold_agent(c, UUID(int=1)),
    "agents.insert_agent": lambda c: _insert_agent(c),
    "agents.update_agent": lambda c: agents_repository.update_agent(
        c, "u1", UUID(int=1), {"name": "N", "instructions": None}
    ),
    "agents.delete_agent": lambda c: agents_repository.delete_agent(c, "u1", UUID(int=1)),
    "messages.insert_messages": lambda c: _insert_messages(c),
    "messages.latest_messages": lambda c: messages_repository.latest_messages(
        c, "u1", UUID(int=1), 5, 11
    ),
    "messages.model_messages": lambda c: messages_repository.model_messages(c, "u1", UUID(int=1)),
    "messages.window_touched_private_data": lambda c: (
        messages_repository.window_touched_private_data(c, "u1", UUID(int=1))
    ),
    "messages.delete_messages": lambda c: messages_repository.delete_messages(c, "u1", UUID(int=1)),
    "messages.claim_approval": lambda c: _claim_approval(c),
    "messages.set_approval_result": lambda c: messages_repository.set_approval_result(
        c, "u1", UUID(int=1), UUID(int=2), True, "Done."
    ),
    "messages.approval_answers": lambda c: messages_repository.approval_answers(
        c, "u1", [UUID(int=2)]
    ),
    "messages.widget_proposal_states": lambda c: messages_repository.widget_proposal_states(
        c, "u1", [UUID(int=2)]
    ),
    "messages.schedule_states": lambda c: messages_repository.schedule_states(
        c, "u1", [UUID(int=2)]
    ),
    "browsers.find_state": lambda c: browsers_repository.find_state(c, "u1", UUID(int=1)),
    "browsers.insert_browser": lambda c: _insert_browser(c),
    "browsers.lease": lambda c: browsers_repository.lease(c, "u1", UUID(int=1), "agent", None),
    "browsers.confirm_lease": lambda c: browsers_repository.confirm_lease(
        c,
        "u1",
        UUID(int=1),
        session_id="s",
        live_view_url="https://live.example",
        timeout_seconds=60,
    ),
    "browsers.abort_lease": lambda c: browsers_repository.abort_lease(c, "u1", UUID(int=1)),
    "browsers.release_lease": lambda c: browsers_repository.release_lease(
        c, "u1", UUID(int=1), "s"
    ),
    "browsers.set_current_url": lambda c: browsers_repository.set_current_url(
        c, "u1", UUID(int=1), "s", "https://example.com"
    ),
    "browsers.add_signed_in_host": lambda c: browsers_repository.add_signed_in_host(
        c, "u1", UUID(int=1), "example.com"
    ),
    "browsers.delete_idle_browser": lambda c: browsers_repository.delete_idle_browser(
        c, "u1", UUID(int=1)
    ),
    "dashboards.list_dashboards": lambda c: dashboards_repository.list_dashboards(c, "u1"),
    "dashboards.insert_dashboard": lambda c: _insert_dashboard(c),
    "dashboards.set_appearance": lambda c: dashboards_repository.set_appearance(
        c, "u1", UUID(int=1), {"pattern": "dots"}
    ),
    "dashboards.dashboard_exists": lambda c: dashboards_repository.dashboard_exists(
        c, "u1", UUID(int=1)
    ),
    "widgets.list_widgets": lambda c: widgets_repository.list_widgets(
        c, "u1", UUID(int=1), UUID(int=2)
    ),
    "widgets.refreshing_ids": lambda c: widgets_repository.refreshing_ids(c, [UUID(int=1)]),
    "widgets.find_widget": lambda c: widgets_repository.find_widget(c, "u1", UUID(int=1)),
    "widgets.update_widget": lambda c: widgets_repository.update_widget(
        c, "u1", UUID(int=1), {"size": "large", "appearance": None, "locked": True}
    ),
    "widgets.delete_widget": lambda c: widgets_repository.delete_widget(c, "u1", UUID(int=1)),
    "widgets.lock_agent_widgets": lambda c: widgets_repository.lock_agent_widgets(
        c, "u1", UUID(int=1)
    ),
    "widgets.count_active": lambda c: widgets_repository.count_active(c, "u1", UUID(int=1)),
    "widgets.copy_widget": lambda c: widgets_repository.copy_widget(
        c, "u1", UUID(int=1), layout={"x": 0, "y": 0, "w": 4, "h": 2}, size="medium"
    ),
    "widgets.set_layout": lambda c: widgets_repository.set_layout(
        c, "u1", UUID(int=1), UUID(int=2), {"x": 0, "y": 0, "w": 4, "h": 2}, "medium"
    ),
    "widgets.lock_widget": lambda c: widgets_repository.lock_widget(c, "u1", UUID(int=1)),
    "widgets.lock_agent_active": lambda c: widgets_repository.lock_agent_active(
        c, "u1", UUID(int=1)
    ),
    "widgets.claim_proposal": lambda c: widgets_repository.claim_proposal(
        c, "u1", UUID(int=1), {"status": "active", "schedule": None, "chosen_design": 0}
    ),
    "widgets.insert_proposal": lambda c: _insert_proposal(c),
    "widgets.delete_stale_proposals": lambda c: widgets_repository.delete_stale_proposals(
        c, "u1", UUID(int=1)
    ),
    "widgets.overdue_candidates": lambda c: widgets_repository.overdue_candidates(c),
    "widgets.lock_due_widget": lambda c: _lock_due_widget(c),
    "widgets.hold_widget": lambda c: widgets_repository.hold_widget(
        c, "u1", UUID(int=1), UUID(int=2)
    ),
    "schedules.find_schedule": lambda c: schedules_repository.find_schedule(c, "u1", UUID(int=1)),
    "schedules.find_confirmed": lambda c: schedules_repository.find_confirmed(c, "u1", UUID(int=1)),
    "schedules.lock_confirmed": lambda c: schedules_repository.lock_confirmed(c, "u1", UUID(int=1)),
    "schedules.due_candidates": lambda c: schedules_repository.due_candidates(c),
    "schedules.lock_due_schedule": lambda c: schedules_repository.lock_due_schedule(
        c, SimpleNamespace(id=UUID(int=1), agent_id=UUID(int=2), due_since=None)
    ),
    "schedules.list_schedules": lambda c: schedules_repository.list_schedules(
        c, "u1", UUID(int=1), ("active", "finished")
    ),
    "schedules.count_active": lambda c: schedules_repository.count_active(c, "u1", UUID(int=1)),
    "schedules.lock_active": lambda c: schedules_repository.lock_active(c, "u1", UUID(int=1)),
    "schedules.insert_proposal": lambda c: _insert_schedule_proposal(c),
    "schedules.delete_stale_proposals": lambda c: schedules_repository.delete_stale_proposals(
        c, "u1", UUID(int=1)
    ),
    "schedules.claim_proposal": lambda c: schedules_repository.claim_proposal(
        c,
        "u1",
        UUID(int=1),
        {
            "status": "active",
            "rule": {"kind": "daily", "times": ["08:00"]},
            "due_since": func.now(),
        },
    ),
    "schedules.decline_proposal": lambda c: schedules_repository.decline_proposal(
        c, "u1", UUID(int=1)
    ),
    "schedules.update_confirmed": lambda c: schedules_repository.update_confirmed(
        c, "u1", UUID(int=1), {"enabled": False, "due_since": func.now()}
    ),
    "schedules.delete_confirmed": lambda c: schedules_repository.delete_confirmed(
        c, "u1", UUID(int=1)
    ),
    "schedules.delete_replaced": lambda c: schedules_repository.delete_replaced(
        c, "u1", UUID(int=1), UUID(int=2)
    ),
    "usage.insert_usage": lambda c: _insert_usage(c),
    "usage.totals": lambda c: usage_repository.totals(c, "u1", _START),
    "usage.tokens_per_day": lambda c: usage_repository.tokens_per_day(c, "u1", _START),
    "usage.by_agent": lambda c: usage_repository.by_agent(c, "u1", _START),
    "usage.by_model": lambda c: usage_repository.by_model(c, "u1", _START),
    "usage.by_source": lambda c: usage_repository.by_source(c, "u1", _START),
    "usage.by_kind": lambda c: usage_repository.by_kind(c, "u1", _START),
    "usage.activity": lambda c: usage_repository.activity(c, "u1", _START),
    "tasks.database_now": lambda c: tasks_repository.database_now(c),
    "tasks.lock_agent_tasks": lambda c: tasks_repository.lock_agent_tasks(c, UUID(int=1)),
    "tasks.lock_dispatch": lambda c: tasks_repository.lock_dispatch(c),
    "tasks.count_active_chat_tasks": lambda c: tasks_repository.count_active_chat_tasks(
        c, UUID(int=1)
    ),
    "tasks.insert_task": lambda c: _insert_task(c),
    "tasks.find_task": lambda c: tasks_repository.find_task(c, "u1", UUID(int=1)),
    "tasks.list_chat_tasks": lambda c: tasks_repository.list_chat_tasks(c, "u1", UUID(int=1), 10),
    "tasks.latest_run_per": lambda c: tasks_repository.latest_run_per(
        c, "u1", UUID(int=1), "schedule"
    ),
    "tasks.recent_runs": lambda c: tasks_repository.recent_runs(c, "u1", UUID(int=1), 21),
    "tasks.claim_task": lambda c: tasks_repository.claim_task(c, UUID(int=1), "u1"),
    "tasks.finish_task": lambda c: tasks_repository.finish_task(
        c,
        UUID(int=1),
        tasks_repository.Outcome(result="ok", actions_taken=[{"app": "a"}]),
        "u1",
    ),
    "tasks.set_widget_sync_error": lambda c: tasks_repository.set_widget_sync_error(
        c, "u1", UUID(int=1), "problem"
    ),
    "tasks.linked_widget": lambda c: tasks_repository.linked_widget(c, "u1", UUID(int=1)),
    "tasks.active_run": lambda c: tasks_repository.active_run(c, UUID(int=1)),
    "tasks.claim_widget_update": lambda c: _claim_widget_update(c),
    "tasks.claim_schedule_run": lambda c: _claim_schedule_run(c),
    "tasks.task_for_run": lambda c: tasks_repository.task_for_run(c, UUID(int=1)),
    "tasks.dead_running_tasks": lambda c: tasks_repository.dead_running_tasks(c, _START),
    "tasks.count_occupied_slots": lambda c: tasks_repository.count_occupied_slots(c, _START),
    "tasks.queued_for_disabled_owners": lambda c: tasks_repository.queued_for_disabled_owners(c),
    "tasks.exhausted_queued": lambda c: tasks_repository.exhausted_queued(c, _START),
    "tasks.queued_ready": lambda c: tasks_repository.queued_ready(c, _START, 3),
    "tasks.mark_dispatched": lambda c: tasks_repository.mark_dispatched(c, UUID(int=1), _START),
}
_START = datetime(2026, 1, 1, tzinfo=UTC)


async def _insert_agent(conn: AsyncConnection) -> None:
    """The agent needs an owner: a throwaway user, rolled back with the rest."""
    await conn.execute(
        insert(users).values(
            id="smoke-agent-owner", name="S", email="sa@example.com", password_hash="x"
        )
    )
    await agents_repository.insert_agent(
        conn, "smoke-agent-owner", name="N", avatar="bot", color="blue", instructions=None
    )


async def _smoke_agent(conn: AsyncConnection) -> UUID:
    """An agent of a throwaway user, rolled back with the rest."""
    await conn.execute(
        insert(users).values(id="smoke-chat", name="S", email="sc@example.com", password_hash="x")
    )
    row = await agents_repository.insert_agent(
        conn, "smoke-chat", name="N", avatar="bot", color="blue", instructions=None
    )
    return row.id


async def _insert_task(conn: AsyncConnection) -> None:
    agent_id = await _smoke_agent(conn)
    await tasks_repository.insert_task(
        conn, {"agent_id": agent_id, "user_id": "smoke-chat", "title": "T", "prompt": "P"}
    )


async def _active_widget(conn: AsyncConnection) -> Row:
    """An active widget with a brief, on an agent of a throwaway user: the rows the locking
    queries only get past their early returns with."""
    agent_id = await _smoke_agent(conn)
    return (
        await conn.execute(
            insert(widgets)
            .values(
                user_id="smoke-chat",
                agent_id=agent_id,
                status="active",
                title="W",
                data={},
                refresh_brief="b",
            )
            .returning(*widgets.c)
        )
    ).one()


async def _claim_widget_update(conn: AsyncConnection) -> None:
    task = await tasks_repository.claim_widget_update(conn, await _active_widget(conn))
    assert task is not None


async def _lock_due_widget(conn: AsyncConnection) -> None:
    locked = await widgets_repository.lock_due_widget(conn, await _active_widget(conn))
    assert locked is not None


async def _insert_proposal(conn: AsyncConnection) -> None:
    agent_id = await _smoke_agent(conn)
    await widgets_repository.insert_proposal(
        conn,
        {
            "user_id": "smoke-chat",
            "agent_id": agent_id,
            "title": "W",
            "data": {},
            "proposed_designs": [],
            "schedule": None,
        },
    )


async def _insert_schedule_proposal(conn: AsyncConnection) -> None:
    agent_id = await _smoke_agent(conn)
    await schedules_repository.insert_proposal(
        conn,
        {
            "user_id": "smoke-chat",
            "agent_id": agent_id,
            "title": "S",
            "brief": "b",
            "rule": {"kind": "daily", "times": ["08:00"]},
        },
    )


async def _claim_schedule_run(conn: AsyncConnection) -> None:
    agent_id = await _smoke_agent(conn)
    schedule = (
        await conn.execute(
            insert(agent_schedules)
            .values(user_id="smoke-chat", agent_id=agent_id, title="S", brief="b", rule={})
            .returning(*agent_schedules.c)
        )
    ).one()
    await tasks_repository.claim_schedule_run(conn, schedule)


async def _insert_browser(conn: AsyncConnection) -> None:
    agent_id = await _smoke_agent(conn)
    await browsers_repository.insert_browser(conn, "smoke-chat", agent_id, "ctx")


async def _insert_messages(conn: AsyncConnection) -> None:
    agent_id = await _smoke_agent(conn)
    await messages_repository.insert_messages(
        conn,
        "smoke-chat",
        agent_id,
        [{"role": "user", "content": "hi", "cards": [], "logins": [], "steps": []}],
    )


async def _claim_approval(conn: AsyncConnection) -> None:
    agent_id = await _smoke_agent(conn)
    await messages_repository.claim_approval(conn, "smoke-chat", agent_id, UUID(int=2), "approved")


async def _insert_dashboard(conn: AsyncConnection) -> None:
    """The dashboard needs an owner: a throwaway user, rolled back with the rest."""
    await conn.execute(
        insert(users).values(id="smoke-owner", name="S", email="so@example.com", password_hash="x")
    )
    await dashboards_repository.insert_dashboard(
        conn, "smoke-owner", name="N", icon="bot", color="blue", template="blank"
    )


async def _insert_usage(conn: AsyncConnection) -> None:
    """The usage needs an owner: a throwaway user, rolled back with the rest."""
    await conn.execute(
        insert(users).values(id="smoke-usage", name="S", email="su@example.com", password_hash="x")
    )
    entry = {
        "kind": "agent",
        "model": "m",
        "requests": 1,
        "input_tokens": 2,
        "output_tokens": 3,
        "cached_tokens": 0,
        "reasoning_tokens": 0,
    }
    await usage_repository.insert_usage(
        conn,
        "smoke-usage",
        run_id=UUID(int=3),
        agent_id=UUID(int=1),
        source="chat",
        entries=[entry],
    )


async def _create_session(conn: AsyncConnection) -> None:
    """The session needs an owner: a throwaway user, rolled back with the rest."""
    await conn.execute(
        insert(users).values(id="smoke-user", name="S", email="s@example.com", password_hash="x")
    )
    expires = datetime.now(UTC) + timedelta(days=1)
    await auth.create_session(conn, "smoke-user", "smoke-hash", expires)


def repository_modules(domains: Path) -> list[tuple[str, str]]:
    """(domain, dotted module) of every repository module: `repository.py`, a `repository/`
    package with its modules, and `repository_<part>.py` files next to it."""
    found = []
    for path in sorted(domains.glob("*/repository*")):
        domain = path.parent.name
        base = f"rca.domains.{domain}"
        if path.is_dir():
            found.append((domain, f"{base}.{path.name}"))
            found.extend(
                (domain, f"{base}.{path.name}.{part.stem}")
                for part in sorted(path.glob("*.py"))
                if part.stem != "__init__"
            )
        elif path.suffix == ".py" and re.fullmatch(r"repository(_\w+)?", path.stem):
            found.append((domain, f"{base}.{path.stem}"))
    return found


def repository_functions() -> set[str]:
    found = set()
    for domain, name in repository_modules(DOMAINS):
        module = importlib.import_module(name)
        for function_name, function in inspect.getmembers(module, inspect.iscoroutinefunction):
            if function.__module__ == module.__name__ and not function_name.startswith("_"):
                found.add(f"{domain}.{function_name}")
    return found


def test_repository_modules_are_found_in_every_layout(tmp_path):
    for relative in (
        "alpha/repository.py",
        "beta/repository/__init__.py",
        "beta/repository/reads.py",
        "gamma/repository_writes.py",
        "gamma/service.py",
        "delta/repository.txt",
    ):
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / relative).write_text("")
    assert repository_modules(tmp_path) == [
        ("alpha", "rca.domains.alpha.repository"),
        ("beta", "rca.domains.beta.repository"),
        ("beta", "rca.domains.beta.repository.reads"),
        ("gamma", "rca.domains.gamma.repository_writes"),
    ]


def test_every_repository_function_is_smoked():
    assert repository_functions() - set(SMOKE_CALLS) == set()


async def test_smoke_calls_run(database):
    """Every call once, as blyzk_api, in a transaction that is rolled back: catches SQL that no
    longer matches the schema (a renamed column, a wrong cast) before an endpoint does."""
    engine = create_engine(database.api_url)
    try:
        for key, call in SMOKE_CALLS.items():
            async with engine.connect() as conn:
                transaction = await conn.begin()
                try:
                    await call(conn)
                except Exception as exc:
                    raise AssertionError(f"smoke call {key} failed: {exc!r}") from exc
                finally:
                    await transaction.rollback()
    finally:
        await engine.dispose()

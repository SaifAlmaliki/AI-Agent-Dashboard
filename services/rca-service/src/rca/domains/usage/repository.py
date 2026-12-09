"""All SQL of the usage domain. Every query takes the owner's id; the report's queries also take the
first moment of its range."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, Row, and_, cast, func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncConnection

from rca.db.app_tables import (
    agent_messages,
    agent_schedules,
    agent_tasks,
    agents,
    ai_usage,
    widgets,
)

# The columns are int4: added as they are, two large counts overflow before they are summed. The
# sum of bigints is numeric, so it is cast back to bigint (a plain int in Python).
_TOTAL_TOKENS = cast(
    func.coalesce(
        func.sum(
            cast(ai_usage.c.input_tokens, BigInteger) + cast(ai_usage.c.output_tokens, BigInteger)
        ),
        0,
    ),
    BigInteger,
)
_RUNS = func.count(ai_usage.c.run_id.distinct())
# Literal text, not bound parameters: the same expression is selected and grouped by, and the
# database only treats the two as one when they read the same
_UTC_DAY = func.to_char(
    func.timezone(literal_column("'UTC'"), ai_usage.c.created_at), literal_column("'YYYY-MM-DD'")
)


def _sum(column):
    return func.coalesce(func.sum(column), 0)


def _in_range(user_id: str, start: datetime):
    return and_(ai_usage.c.user_id == user_id, ai_usage.c.created_at >= start)


async def insert_usage(
    conn: AsyncConnection,
    user_id: str,
    *,
    run_id: UUID,
    agent_id: UUID,
    source: str,
    entries: Sequence[dict],
) -> None:
    """One statement for the whole run."""
    await conn.execute(
        ai_usage.insert().values(
            [
                {
                    **entry,
                    "user_id": user_id,
                    "run_id": run_id,
                    "agent_id": agent_id,
                    "source": source,
                }
                for entry in entries
            ]
        )
    )


async def totals(conn: AsyncConnection, user_id: str, start: datetime) -> Row:
    result = await conn.execute(
        select(
            _sum(ai_usage.c.input_tokens).label("input_tokens"),
            _sum(ai_usage.c.output_tokens).label("output_tokens"),
            _sum(ai_usage.c.cached_tokens).label("cached_tokens"),
            _sum(ai_usage.c.reasoning_tokens).label("reasoning_tokens"),
            _sum(ai_usage.c.requests).label("requests"),
            _RUNS.label("runs"),
        ).where(_in_range(user_id, start))
    )
    return result.one()


async def tokens_per_day(conn: AsyncConnection, user_id: str, start: datetime) -> list[Row]:
    """Rows of (`day` as YYYY-MM-DD in UTC, `total_tokens`) for the days that have usage."""
    day = _UTC_DAY.label("day")
    result = await conn.execute(
        select(day, _TOTAL_TOKENS.label("total_tokens"))
        .where(_in_range(user_id, start))
        .group_by(day)
    )
    return list(result.all())


async def by_agent(conn: AsyncConnection, user_id: str, start: datetime) -> list[Row]:
    """Most tokens first. `name` is None for an agent that is gone, and for an id that is not one of
    this user's agents, so another user's agent name never reaches the report."""
    tokens = _TOTAL_TOKENS.label("total_tokens")
    result = await conn.execute(
        select(ai_usage.c.agent_id, agents.c.name, tokens, _RUNS.label("runs"))
        .select_from(
            ai_usage.outerjoin(
                agents, and_(agents.c.id == ai_usage.c.agent_id, agents.c.user_id == user_id)
            )
        )
        .where(_in_range(user_id, start))
        .group_by(ai_usage.c.agent_id, agents.c.name)
        .order_by(tokens.desc(), ai_usage.c.agent_id)
    )
    return list(result.all())


async def by_model(conn: AsyncConnection, user_id: str, start: datetime) -> list[Row]:
    tokens = _TOTAL_TOKENS.label("total_tokens")
    result = await conn.execute(
        select(
            ai_usage.c.model,
            _sum(ai_usage.c.input_tokens).label("input_tokens"),
            _sum(ai_usage.c.output_tokens).label("output_tokens"),
            _sum(ai_usage.c.requests).label("requests"),
            tokens,
        )
        .where(_in_range(user_id, start))
        .group_by(ai_usage.c.model)
        .order_by(tokens.desc(), ai_usage.c.model)
    )
    return list(result.all())


async def by_source(conn: AsyncConnection, user_id: str, start: datetime) -> list[Row]:
    tokens = _TOTAL_TOKENS.label("total_tokens")
    result = await conn.execute(
        select(ai_usage.c.source, tokens, _RUNS.label("runs"))
        .where(_in_range(user_id, start))
        .group_by(ai_usage.c.source)
        .order_by(tokens.desc(), ai_usage.c.source)
    )
    return list(result.all())


async def by_kind(conn: AsyncConnection, user_id: str, start: datetime) -> list[Row]:
    tokens = _TOTAL_TOKENS.label("total_tokens")
    result = await conn.execute(
        select(ai_usage.c.kind, tokens, _sum(ai_usage.c.requests).label("requests"))
        .where(_in_range(user_id, start))
        .group_by(ai_usage.c.kind)
        .order_by(tokens.desc(), ai_usage.c.kind)
    )
    return list(result.all())


async def activity(conn: AsyncConnection, user_id: str, start: datetime) -> Row:
    """What the user did in the range (messages sent, background runs and how many failed) and what
    they have now (agents, active widgets, schedules that are active and not paused)."""
    sent = (
        select(func.count())
        .where(
            agent_messages.c.user_id == user_id,
            agent_messages.c.role == "user",
            agent_messages.c.created_at >= start,
        )
        .scalar_subquery()
    )
    task_counts = (
        select(
            func.count().label("runs"),
            func.count().filter(agent_tasks.c.status == "failed").label("failed"),
        )
        .where(agent_tasks.c.user_id == user_id, agent_tasks.c.created_at >= start)
        .subquery("task_counts")
    )
    agent_count = select(func.count()).where(agents.c.user_id == user_id).scalar_subquery()
    widget_count = (
        select(func.count())
        .where(widgets.c.user_id == user_id, widgets.c.status == "active")
        .scalar_subquery()
    )
    schedule_count = (
        select(func.count())
        .where(
            agent_schedules.c.user_id == user_id,
            agent_schedules.c.status == "active",
            agent_schedules.c.enabled.is_(True),
        )
        .scalar_subquery()
    )
    result = await conn.execute(
        select(
            sent.label("messages_sent"),
            task_counts.c.runs.label("background_runs"),
            task_counts.c.failed.label("failed_runs"),
            agent_count.label("agents"),
            widget_count.label("active_widgets"),
            schedule_count.label("active_schedules"),
        ).select_from(task_counts)
    )
    return result.one()

"""Recording what a run used, and the report of it: who may read whose, and the day buckets."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncEngine

from rca.core.auth import Principal
from rca.core.errors import NO_ACCESS, Forbidden, NotFound
from rca.core.permissions import Permission
from rca.domains.agents.service import MISSING_AGENT
from rca.domains.usage import repository
from rca.domains.usage.schemas import (
    DEFAULT_RANGE,
    USAGE_RANGES,
    AgentUsage,
    DailyUsage,
    KindUsage,
    ModelUsage,
    SourceUsage,
    UsageActivity,
    UsageIn,
    UsageReport,
    UsageTotals,
)

DELETED_AGENT = "Deleted agent"


def utc_now() -> datetime:
    """The report's "now"; tests replace it so they never depend on the wall clock."""
    return datetime.now(UTC)


def parse_range(value: str | None) -> int:
    """7, 30 or 90 days; anything else is 30, so a mistyped link still shows a page."""
    try:
        days = float(value) if value is not None else None
    except ValueError:
        return DEFAULT_RANGE
    return int(days) if days in USAGE_RANGES else DEFAULT_RANGE


def range_start(now: datetime, days: int) -> datetime:
    """Midnight UTC of the first of the last `days` days, today included."""
    today = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return today - timedelta(days=days - 1)


async def record(engine: AsyncEngine, principal: Principal, body: UsageIn) -> None:
    """Saves one run's usage for the caller. A background run sees only the agent it runs for;
    any other is as good as missing, like a foreign id in a path."""
    if principal.kind == "run" and principal.agent_id != str(body.agent_id):
        raise NotFound(MISSING_AGENT)
    if not body.entries:
        return
    entries = [entry.model_dump() for entry in body.entries]
    async with engine.begin() as conn:
        await repository.insert_usage(
            conn,
            principal.sub,
            run_id=body.run_id,
            agent_id=body.agent_id,
            source=body.source,
            entries=entries,
        )


async def report(
    engine: AsyncEngine, principal: Principal, days: str | None, user_id: str | None
) -> UsageReport:
    """The last `days` days of the caller's usage, or of `user_id`'s for whoever may read all."""
    user_id = user_id or None  # `?userId=` with nothing in it is not asking for anyone else
    if (
        user_id is not None
        and user_id != principal.sub
        and Permission.USAGE_READ_ALL not in principal.permissions
    ):
        raise Forbidden(NO_ACCESS)
    owner = user_id or principal.sub
    count = parse_range(days)
    start = range_start(utc_now(), count)
    async with engine.connect() as conn:
        totals = await repository.totals(conn, owner, start)
        per_day = await repository.tokens_per_day(conn, owner, start)
        agents = await repository.by_agent(conn, owner, start)
        models = await repository.by_model(conn, owner, start)
        sources = await repository.by_source(conn, owner, start)
        kinds = await repository.by_kind(conn, owner, start)
        activity = await repository.activity(conn, owner, start)

    tokens_on = {row.day: row.total_tokens for row in per_day}
    daily = []
    for offset in range(count):
        date = (start + timedelta(days=offset)).date().isoformat()
        daily.append(DailyUsage(date=date, tokens=tokens_on.get(date, 0)))

    return UsageReport(
        days=count,
        from_=start.date().isoformat(),
        totals=UsageTotals(
            input_tokens=totals.input_tokens,
            output_tokens=totals.output_tokens,
            total_tokens=totals.input_tokens + totals.output_tokens,
            cached_tokens=totals.cached_tokens,
            reasoning_tokens=totals.reasoning_tokens,
            requests=totals.requests,
            runs=totals.runs,
        ),
        daily=daily,
        by_agent=[
            AgentUsage(
                agent_id=row.agent_id,
                name=row.name or DELETED_AGENT,
                total_tokens=row.total_tokens,
                runs=row.runs,
            )
            for row in agents
        ],
        by_model=[ModelUsage.model_validate(row) for row in models],
        by_source=[SourceUsage.model_validate(row) for row in sources],
        by_kind=[KindUsage.model_validate(row) for row in kinds],
        activity=UsageActivity.model_validate(activity),
    )

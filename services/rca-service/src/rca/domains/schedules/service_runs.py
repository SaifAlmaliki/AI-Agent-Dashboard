"""Starting a schedule's runs: "Run now", and what the worker queues when a schedule comes due.

A run is a task (`source = 'schedule'`) in the queue; rca-jobs hands it to the web app. When a
schedule comes due is `rule.py`, the one implementation. Locks as in `repository.py`: the agent,
then the schedule row, then the task."""

from datetime import datetime

from sqlalchemy import Row
from sqlalchemy.ext.asyncio import AsyncEngine

from rca.api.deps import Runtime, get_engine
from rca.core.errors import NotFound
from rca.core.sweep import Reported, claim_each
from rca.domains.agents import repository as agents
from rca.domains.schedules import repository
from rca.domains.schedules.rule import next_run_after, once_moment
from rca.domains.schedules.schemas import Once
from rca.domains.schedules.service import MISSING_SCHEDULE, parse_schedule_id
from rca.domains.tasks import repository as tasks
from rca.domains.tasks.service import kick_jobs
from rca.domains.widgets.service import read_rule

_UNREADABLE = Reported()


async def run_now(runtime: Runtime, user_id: str, schedule_id: str) -> bool:
    """The Run now button: queues a run of a confirmed schedule, paused or finished too, since the
    user asked. False when a run is already queued or running (a schedule has one at a time)."""
    found = parse_schedule_id(schedule_id)
    async with get_engine(runtime).begin() as conn:
        current = await repository.find_confirmed(conn, user_id, found)
        if current is None or not await agents.hold_agent(conn, current.agent_id):
            raise NotFound(MISSING_SCHEDULE)
        # locked before the run is inserted: a delete that commits first is a 404, not a
        # foreign-key failure
        row = await repository.lock_confirmed(conn, user_id, found)
        if row is None:
            raise NotFound(MISSING_SCHEDULE)
        queued = await tasks.claim_schedule_run(conn, row) is not None
    if queued:
        kick_jobs(runtime)
    return queued


async def claim_due_schedules(engine: AsyncEngine, now: datetime) -> int:
    """Queues a run for every active, unpaused schedule whose next time (counted from `due_since`)
    has come, and returns how many were queued. One with a run already queued or running is not
    run again. A one-time schedule is over as soon as it is due, whether or not a run could be
    queued. A schedule that can't be read (a timezone or rule the engine can't work with) is
    logged once and left, and never stops the others. Each is claimed in a transaction of its own.

    A one-time rule is due at its own moment (`once_moment`), not "after `due_since`": Run now
    moves `due_since` past the moment, and counting from there would never see it again, leaving
    the schedule active for ever. It is finished when the moment has come; a run is queued for it
    only if `due_since` is still before the moment (no run has covered it)."""
    async with engine.connect() as conn:
        candidates = await repository.due_candidates(conn)

    async def claim(row: Row) -> bool:
        rule = read_rule(row.rule)
        if rule is None:
            raise ValueError("The stored rule can't be read")
        if isinstance(rule, Once):
            moment = once_moment(rule, row.timezone)
            if moment is None or moment > now:
                return False
            runs = row.due_since < moment
        else:
            due = next_run_after(rule, row.timezone, str(row.id), row.due_since)
            # Due exactly at `now` counts as due here, while the widgets' sweep says not yet
            # (`now <= due`): deliberate parity with what the old TS did for each, and harmless
            # with a 15-second poll. Don't change only one of the two.
            if due is None or due > now:
                return False
            runs = True
        async with engine.begin() as conn:
            # what was listed may have been paused, edited, run or deleted since: the locked row
            # decides (a Run now in between moved `due_since`: the next pass sees it), and the run
            # is made from it
            current = await repository.lock_due_schedule(conn, row)
            if current is None:
                return False
            if isinstance(rule, Once):
                await repository.update_confirmed(
                    conn, current.user_id, current.id, {"status": "finished"}
                )
            return runs and await tasks.claim_schedule_run(conn, current) is not None

    return await claim_each(candidates, claim, event="schedule_claim_failed", reported=_UNREADABLE)

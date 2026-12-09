"""Background tasks: starting a chat task, a run's claim and finish, and what the finish adds (the
chat message, a widget's sync error, the update of the widget a schedule feeds)."""

from datetime import timedelta
from uuid import UUID

import structlog
from sqlalchemy import Row
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from rca.api.deps import Runtime, get_engine
from rca.core.auth import Principal
from rca.core.errors import Conflict, LimitReached, NotFound
from rca.core.ids import parse_uuid
from rca.domains.agents import repository as agents
from rca.domains.agents.schemas import AgentOut
from rca.domains.agents.service import owned_agent
from rca.domains.messages import repository as messages
from rca.domains.tasks import repository
from rca.domains.tasks.repository import Outcome
from rca.domains.tasks.schemas import (
    FinishIn,
    ScheduleForRun,
    TaskForRun,
    TaskRef,
    TaskSummary,
    WidgetForRun,
)
from rca.domains.widgets import repository as widgets

# Each active task holds a job slot and blocks the agent's one browser, so keep them few
MAX_ACTIVE_TASKS = 3
# A run is over this long after its timeout (the web app stops it a little before)
DEAD_RUN_GRACE = timedelta(seconds=60)

MISSING_TASK = "This task no longer exists."
LIMIT_REACHED = "This agent already has the most background tasks it can run at once."
ALREADY_CLAIMED = "This task was already started."
WIDGET_FAILED = "The last update couldn't get new data, so this may be out of date."
WIDGET_STOPPED = "The last update stopped before it finished, so this may be out of date."
# What a task that never finished ends with, by source: the error, and a widget's sync error
STOPPED = {
    "chat": "The task ran out of time or stopped before it finished.",
    "schedule": "The run ran out of time or stopped before it finished.",
    "widget": WIDGET_STOPPED,
}

log = structlog.get_logger()


def task_message_text(title: str, result: str | None, error: str | None, source: str | None) -> str:
    """How a finished task reads in the conversation. `taskMessageText` in
    lib/agent-runtime/protocol.ts is the same text for the chat's own task rows; the shared
    vectors `task_message_vectors.json` keep the two equal."""
    name = "Scheduled task" if source == "schedule" else "Background task"
    if error:
        return f'{name} "{title}" failed: {error}'
    return f'{name} "{title}" finished:\n\n{result or ""}'


def _summary(row: Row) -> TaskSummary:
    return TaskSummary.model_validate(row)


async def list_tasks(
    engine: AsyncEngine, principal: Principal, agent_id: str, limit: int
) -> list[TaskSummary]:
    """A pure read: the agent's latest chat tasks, newest first."""
    async with engine.connect() as conn:
        agent = await owned_agent(conn, principal, agent_id)
        rows = await repository.list_chat_tasks(conn, principal.sub, agent.id, limit)
    return [_summary(row) for row in rows]


async def start_chat_task(
    runtime: Runtime, principal: Principal, agent_id: str, title: str, prompt: str
) -> TaskSummary:
    async with get_engine(runtime).begin() as conn:
        agent = await owned_agent(conn, principal, agent_id)
        await repository.lock_agent_tasks(conn, agent.id)
        if await repository.count_active_chat_tasks(conn, agent.id) >= MAX_ACTIVE_TASKS:
            raise LimitReached(LIMIT_REACHED)
        row = await repository.insert_task(
            conn,
            {"agent_id": agent.id, "user_id": principal.sub, "title": title, "prompt": prompt},
        )
    kick_jobs(runtime)
    return _summary(row)


def kick_jobs(runtime: Runtime) -> None:
    if runtime.jobs is not None:
        runtime.jobs.kick()


def _run_task_id(principal: Principal, task_id: str) -> UUID:
    """The task a background run may touch: only the one its token was made for."""
    found = parse_uuid(task_id)
    if found is None or principal.kind != "run" or principal.task_id != str(found):
        raise NotFound(MISSING_TASK)
    return found


def _for_run(bundle: repository.TaskForRunRow) -> TaskForRun:
    return TaskForRun(
        task=TaskRef.model_validate(bundle.task),
        agent=AgentOut.model_validate(bundle.agent),
        widget=None if bundle.widget is None else WidgetForRun.model_validate(bundle.widget),
        schedule=(
            None if bundle.schedule is None else ScheduleForRun.model_validate(bundle.schedule)
        ),
    )


async def claim(runtime: Runtime, principal: Principal, task_id: str) -> TaskForRun:
    """queued -> running for the run the token was made for, with what the run reads. Of two
    claims exactly one wins; the other is 409."""
    found = _run_task_id(principal, task_id)
    async with get_engine(runtime).begin() as conn:
        if await repository.claim_task(conn, found, user_id=principal.sub) is None:
            if await repository.find_task(conn, principal.sub, found) is None:
                raise NotFound(MISSING_TASK)
            raise Conflict(ALREADY_CLAIMED, code="already_claimed")
        bundle = await repository.task_for_run(conn, found)
        if bundle is None:
            # the agent went after the claim: undo it, so no task is left running without a run
            raise NotFound(MISSING_TASK)
    return _for_run(bundle)


async def _hold_what_the_finish_queues(
    conn: AsyncConnection, task_id: UUID, outcome: Outcome
) -> UUID | None:
    """The first thing every ending does (`finish`, `end_dead_runs` and the dispatcher's give-up
    all come through `settle`). Two endings write to a widget: a scheduled run that succeeds
    queues an update of the widget it feeds, and an update that fails marks its widget
    (`sync_error`). Both take the agent (`FOR KEY SHARE`), then the widget row (`FOR UPDATE`), and
    only then the task: the one lock order of `repository.claim_widget_update`, which "Update now"
    and the sweeps follow. A finish that held its task row and then wanted the widget would
    deadlock with an "Update now" that holds the widget and waits for that task's slot. So the
    widget is locked here, before the task row is touched, from an unlocked read of what the run
    feeds. Returns the widget it locked (None for any other ending, which locks nothing extra)."""
    run = await repository.active_run(conn, task_id)
    if run is None:
        return None
    failed = outcome.error is not None
    if run.source == "widget" and failed and run.widget_id is not None:
        owner, agent_id, widget_id = run.user_id, run.agent_id, run.widget_id
    elif run.source == "schedule" and not failed and run.schedule_id is not None:
        widget = await repository.linked_widget(conn, run.user_id, run.schedule_id)
        if widget is None:
            return None
        owner, agent_id, widget_id = widget.user_id, widget.agent_id, widget.id
    else:
        return None
    if not await agents.hold_agent(conn, agent_id):
        return None
    return widget_id if await widgets.lock_widget(conn, owner, widget_id) is not None else None


async def settle(
    conn: AsyncConnection,
    task_id: UUID,
    outcome: Outcome,
    *,
    user_id: str | None = None,
    touched_private_data: bool = False,
    sync_error: str | None = None,
) -> Row | None:
    """Ends the task, and in the same transaction does what its ending means: a chat or
    schedule task joins the conversation, a failed widget update marks the widget (`sync_error`,
    or the usual text), a schedule's success queues an update of the widget it feeds. None when
    the task had already ended, and then nothing else happens."""
    held = await _hold_what_the_finish_queues(conn, task_id, outcome)
    row = await repository.finish_task(conn, task_id, outcome, user_id=user_id)
    if row is None:
        return None
    failed = outcome.error is not None
    if row.source == "widget":
        # A widget's updates land on the widget; in the chat they would bury the conversation
        if failed and row.widget_id is not None:
            await repository.set_widget_sync_error(
                conn, row.user_id, row.widget_id, sync_error or WIDGET_FAILED
            )
        return row
    await messages.insert_messages(
        conn,
        row.user_id,
        row.agent_id,
        [
            {
                "role": "agent",
                "content": task_message_text(row.title, outcome.result, outcome.error, row.source),
                "failed": failed,
                "touched_private_data": touched_private_data,
            }
        ],
    )
    if row.source == "schedule" and not failed and row.schedule_id is not None:
        widget = await repository.linked_widget(conn, row.user_id, row.schedule_id)
        # Only the widget locked before the task row: had the schedule been pointed at another one
        # meanwhile, locking that now would break the lock order. Its own schedule updates it.
        if widget is not None and widget.id == held:
            await repository.claim_widget_update(conn, widget)
    return row


async def finish(runtime: Runtime, principal: Principal, task_id: str, body: FinishIn) -> None:
    """Records how the run ended. Only the first outcome counts; a repeat (or a task the sweeper
    already ended) is answered the same way, without a change."""
    found = _run_task_id(principal, task_id)
    outcome = Outcome(
        result=body.result,
        error=body.error,
        used_browser=body.used_browser,
        actions_taken=[
            taken.model_dump(mode="json", by_alias=True) for taken in body.actions_taken
        ],
    )
    async with get_engine(runtime).begin() as conn:
        settled = await settle(
            conn,
            found,
            outcome,
            user_id=principal.sub,
            touched_private_data=body.touched_private_data,
        )
        if settled is None and await repository.find_task(conn, principal.sub, found) is None:
            raise NotFound(MISSING_TASK)
    kick_jobs(runtime)


async def fail_queued(conn: AsyncConnection, rows: list[Row], error: str) -> int:
    """Ends queued tasks the dispatcher gives up on. One that can't be ended is logged and
    left, in its own savepoint, so the others still are."""
    failed = 0
    for row in rows:
        try:
            async with conn.begin_nested():
                if await settle(conn, row.id, Outcome(error=error)) is not None:
                    failed += 1
        except Exception as exc:
            log.error("dispatch_skip_failed", task_id=str(row.id), error=repr(exc))
    return failed


async def end_dead_runs(engine: AsyncEngine, timeout_s: int) -> int:
    """Ends the running tasks nothing will report back from: past the timeout and a minute
    more. Each ends in its own transaction, so one that fails is logged and the sweep goes on."""
    async with engine.connect() as conn:
        now = await repository.database_now(conn)
        dead = await repository.dead_running_tasks(
            conn, now - timedelta(seconds=timeout_s) - DEAD_RUN_GRACE
        )
    ended = 0
    for row in dead:
        error = STOPPED[row.source]
        try:
            async with engine.begin() as conn:
                # a widget's own error text doubles as what its card shows
                settled = await settle(conn, row.id, Outcome(error=error), sync_error=error)
            ended += settled is not None
        except Exception as exc:
            log.error("end_dead_run_failed", task_id=str(row.id), error=repr(exc))
    return ended

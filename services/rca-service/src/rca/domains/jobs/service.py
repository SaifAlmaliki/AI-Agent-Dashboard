"""The background-task dispatcher: hands queued tasks to a `JobDispatcher` within the concurrency
cap, sends them again when they were not taken, and gives up (with a clear error) after three
tries. The worker calls `tick`; the API calls `kick` when it queues something."""

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime
from typing import TypeVar

import structlog
from sqlalchemy.ext.asyncio import AsyncEngine

from rca.core.security import sign_run_token
from rca.core.settings import Settings
from rca.domains.jobs.dispatcher import JobDispatcher
from rca.domains.tasks import repository
from rca.domains.tasks import service as tasks

# A run token outlives the run by this much, so the run can still report back when it ends
RUN_TOKEN_MARGIN_S = 120
DISABLED_OWNER = "Skipped: this account is disabled."
UNREACHED = "The background service couldn't be reached."

# Finds work that is due and queues it: `(engine, now) -> how many were queued`. Widgets and
# schedules add theirs here.
DueWork = Callable[[AsyncEngine, datetime], Awaitable[int]]
DUE_WORK: list[DueWork] = []

T = TypeVar("T")
log = structlog.get_logger()


async def claim_each(
    rows: Iterable[T], claim: Callable[[T], Awaitable[bool]], *, event: str
) -> int:
    """Runs `claim` for every row and counts the ones that queued something. A row that raises
    (a rule the engine can't read, say) is logged as `event` and skipped: it never stops the
    others, and it is tried again on the next pass."""
    queued = 0
    for row in rows:
        try:
            queued += bool(await claim(row))
        except Exception as exc:
            log.error(event, row=str(getattr(row, "id", row)), error=repr(exc))
    return queued


async def _guarded(event: str, name: str, step: Awaitable[object]) -> None:
    try:
        await step
    except Exception as exc:
        log.error(event, hook=name, error=repr(exc))


class JobsService:
    def __init__(
        self,
        engine: AsyncEngine,
        dispatcher: JobDispatcher,
        settings: Settings,
        due_work: Iterable[DueWork] | None = None,
    ) -> None:
        self._engine = engine
        self._dispatcher = dispatcher
        self._settings = settings
        self._due_work = list(DUE_WORK if due_work is None else due_work)
        self._background: set[asyncio.Task] = set()

    async def tick(self) -> None:
        """One pass of the worker: end the dead runs, queue what is due, dispatch. A step that
        fails is logged and the next one still runs."""
        await _guarded("tick_step_failed", "end_dead_runs", self._end_dead_runs())
        for hook in self._due_work:
            await _guarded(
                "due_work_failed", getattr(hook, "__name__", repr(hook)), self._due(hook)
            )
        await _guarded("tick_step_failed", "dispatch_ready", self.dispatch_ready())

    async def _end_dead_runs(self) -> int:
        return await tasks.end_dead_runs(self._engine, self._settings.JOBS_TIMEOUT_SECONDS)

    async def _due(self, hook: DueWork) -> int:
        async with self._engine.connect() as conn:
            now = await repository.database_now(conn)
        return await hook(self._engine, now)

    def kick(self) -> None:
        """Dispatches in the background, now: a task was just queued, or a slot just freed. Never
        raises; the worker's next tick covers anything this misses."""
        try:
            task = asyncio.get_running_loop().create_task(self._kicked())
        except RuntimeError:
            return  # no event loop: the next tick will do it
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def _kicked(self) -> None:
        try:
            await self.dispatch_ready()
        except Exception as exc:
            log.error("kick_failed", error=repr(exc))

    async def dispatch_ready(self, now: datetime | None = None) -> int:
        """Gives the dispatcher the queued tasks that are ready and fit under the cap, and returns
        how many. `now` defaults to the database clock.

        One transaction, under the dispatch lock: tasks of disabled owners and tasks sent three
        times without being taken are ended, then the free slots (those not held by a running task
        or by one sent in the last minute) are filled oldest first and each pick is marked as sent.
        Sending comes after the commit, so a task is never sent before it is marked, and the web
        app never claims a row this transaction still holds."""
        settings = self._settings
        async with self._engine.begin() as conn:
            await repository.lock_dispatch(conn)
            now = now or await repository.database_now(conn)
            await tasks.fail_queued(
                conn, await repository.queued_for_disabled_owners(conn), DISABLED_OWNER
            )
            await tasks.fail_queued(conn, await repository.exhausted_queued(conn, now), UNREACHED)
            free = settings.JOBS_MAX_RUNNING - await repository.count_occupied_slots(conn, now)
            ready = await repository.queued_ready(conn, now, free) if free > 0 else []
            marked = [
                row
                for row in [await repository.mark_dispatched(conn, task.id, now) for task in ready]
                if row is not None
            ]
        await asyncio.gather(*(self._send(row) for row in marked))
        return len(marked)

    async def _send(self, task) -> bool:
        secret = self._settings.RCA_SHARED_SECRET.get_secret_value()
        token = sign_run_token(
            user_id=task.user_id,
            agent_id=str(task.agent_id),
            task_id=str(task.id),
            secret=secret,
            ttl_s=self._settings.JOBS_TIMEOUT_SECONDS + RUN_TOKEN_MARGIN_S,
        )
        try:
            return await self._dispatcher.dispatch(str(task.id), token)
        except Exception as exc:
            log.error("dispatch_failed", task_id=str(task.id), error=repr(exc))
            return False

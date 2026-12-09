import asyncio
import time
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import text
from structlog.testing import capture_logs
from tests.fixtures.builders import seed_agent, seed_schedule, seed_task, seed_widget

from rca.core.lock import JOBS_LOCK_KEY, InMemoryWriterLock, LockLost, WriterLock
from rca.core.security import verify_run_token
from rca.core.settings import Settings
from rca.core.sweep import claim_each
from rca.domains.jobs.service import DUE_WORK, JobsService
from rca.domains.schedules.rule import next_run_after
from rca.domains.schedules.schemas import Daily
from rca.domains.schedules.service_runs import claim_due_schedules
from rca.domains.tasks import service as tasks_service
from rca.domains.widgets.service import claim_overdue_widgets
from rca.workers.jobs import JobsWorker

pytestmark = pytest.mark.integration

SECRET = "x" * 32
TIMEOUT_S = 300
UNREACHED = "The background service couldn't be reached."
DISABLED = "Skipped: this account is disabled."
WIDGET_FAILED = "The last update couldn't get new data, so this may be out of date."
WIDGET_STOPPED = "The last update stopped before it finished, so this may be out of date."


def settings(**over) -> Settings:
    return Settings(
        _env_file=None,
        RCA_DATABASE_URL="postgresql+asyncpg://u:p@localhost/db",
        RCA_SHARED_SECRET=SECRET,
        JOBS_TIMEOUT_SECONDS=TIMEOUT_S,
        **over,
    )


class Recorder:
    """A dispatcher that remembers what it was given, and what the database said at that moment."""

    def __init__(self, engine=None, answer: bool = True) -> None:
        self.engine = engine
        self.answer = answer
        self.sent: list[tuple[str, str]] = []
        self.attempts_seen: list[int] = []

    async def dispatch(self, task_id: str, run_token: str) -> bool:
        self.sent.append((task_id, run_token))
        if self.engine is not None:
            row = await task_row(self.engine, task_id)
            self.attempts_seen.append(row["dispatch_attempts"])
        return self.answer

    @property
    def ids(self) -> list[str]:
        return [task_id for task_id, _ in self.sent]


@pytest.fixture
async def user(make_user):
    return await make_user()


@pytest.fixture
async def agent(api_engine, user) -> str:
    return await seed_agent(api_engine, user["id"])


async def rows(engine, sql: str, **params) -> list[dict]:
    async with engine.connect() as conn:
        return [dict(r) for r in (await conn.execute(text(sql), params)).mappings()]


async def task_row(engine, task_id: str) -> dict:
    (row,) = await rows(engine, "SELECT * FROM agent_tasks WHERE id = :id", id=UUID(task_id))
    return row


async def database_now(engine) -> datetime:
    return (await rows(engine, "SELECT now() AS now"))[0]["now"]


def hours_ago(hours: float) -> datetime:
    return datetime.now(UTC) - timedelta(hours=hours)


def service(engine, dispatcher, **over) -> JobsService:
    return JobsService(engine, dispatcher, settings(**over))


async def test_dispatch_respects_cap(api_engine, user, agent):
    base = hours_ago(1)
    await seed_task(api_engine, user["id"], agent, status="running", source="widget")
    queued = [
        await seed_task(
            api_engine, user["id"], agent, title=f"t{n}", created_at=base + timedelta(minutes=n)
        )
        for n in range(5)
    ]
    recorder = Recorder()

    sent = await service(api_engine, recorder, JOBS_MAX_RUNNING=3).dispatch_ready()

    assert sent == 2 and recorder.ids == queued[:2]  # oldest first
    async with api_engine.begin() as conn:  # the web app claims what it was sent
        await conn.execute(
            text("UPDATE agent_tasks SET status = 'running' WHERE id = ANY(:ids)"),
            {"ids": [UUID(task) for task in recorder.ids]},
        )
    assert await service(api_engine, recorder, JOBS_MAX_RUNNING=3).dispatch_ready() == 0
    assert await service(api_engine, recorder, JOBS_MAX_RUNNING=1).dispatch_ready() == 0
    assert recorder.ids == queued[:2]
    assert await service(api_engine, recorder, JOBS_MAX_RUNNING=4).dispatch_ready() == 1
    assert recorder.ids == queued[:3]


async def test_dispatched_but_unclaimed_tasks_keep_their_slots_for_a_minute(
    api_engine, user, agent
):
    for n in range(5):
        await seed_task(
            api_engine,
            user["id"],
            agent,
            title=f"t{n}",
            created_at=hours_ago(2) + timedelta(minutes=n),
        )
    recorder = Recorder()
    jobs = service(api_engine, recorder, JOBS_MAX_RUNNING=3)
    t0 = await database_now(api_engine)

    assert await jobs.dispatch_ready(now=t0) == 3
    # nobody claimed them (the web app is slow or down): the three still occupy the three slots
    assert await jobs.dispatch_ready(now=t0) == 0
    assert await jobs.dispatch_ready(now=t0 + timedelta(seconds=30)) == 0
    assert len(recorder.sent) == 3

    # a minute on they are sent again, and the other two still wait
    assert await jobs.dispatch_ready(now=t0 + timedelta(seconds=61)) == 3
    assert len(set(recorder.ids)) == 3


async def test_redispatch_after_60s_then_fail_after_3(api_engine, user, agent):
    task = await seed_task(api_engine, user["id"], agent)
    recorder = Recorder(answer=False)
    jobs = service(api_engine, recorder)
    t0 = await database_now(api_engine)

    assert await jobs.dispatch_ready(now=t0) == 1
    assert await jobs.dispatch_ready(now=t0 + timedelta(seconds=30)) == 0
    assert await jobs.dispatch_ready(now=t0 + timedelta(seconds=61)) == 1
    assert await jobs.dispatch_ready(now=t0 + timedelta(seconds=90)) == 0
    assert await jobs.dispatch_ready(now=t0 + timedelta(seconds=122)) == 1
    row = await task_row(api_engine, task)
    assert (row["status"], row["dispatch_attempts"]) == ("queued", 3)

    assert await jobs.dispatch_ready(now=t0 + timedelta(seconds=150)) == 0
    assert (await task_row(api_engine, task))["status"] == "queued"

    assert await jobs.dispatch_ready(now=t0 + timedelta(seconds=183)) == 0
    row = await task_row(api_engine, task)
    assert (row["status"], row["error"], row["dispatch_attempts"]) == ("failed", UNREACHED, 3)
    assert row["finished_at"] is not None
    assert recorder.ids == [task] * 3
    (message,) = await rows(api_engine, "SELECT * FROM agent_messages")
    assert message["failed"] is True
    assert message["content"] == f'Background task "Crawl prices" failed: {UNREACHED}'


async def test_dispatch_marks_before_sending(api_engine, user, agent):
    task = await seed_task(api_engine, user["id"], agent)
    recorder = Recorder(api_engine)

    await service(api_engine, recorder).dispatch_ready()

    assert recorder.ids == [task] and recorder.attempts_seen == [1]
    row = await task_row(api_engine, task)
    assert row["status"] == "queued" and row["dispatched_at"] is not None


async def test_the_run_token_is_for_this_task_and_outlives_the_run(api_engine, user, agent):
    task = await seed_task(api_engine, user["id"], agent)
    recorder = Recorder()

    await service(api_engine, recorder).dispatch_ready()

    ((sent_id, token),) = recorder.sent
    claims = verify_run_token(token, SECRET)
    assert (sent_id, claims.task_id, claims.sub, claims.agent_id) == (
        task,
        task,
        user["id"],
        agent,
    )
    assert TIMEOUT_S + 110 <= claims.exp - time.time() <= TIMEOUT_S + 120


async def test_a_delivered_task_that_stays_queued_is_not_sent_again_inside_the_minute(
    api_engine, user, agent
):
    await seed_task(api_engine, user["id"], agent)
    recorder = Recorder()
    jobs = service(api_engine, recorder)
    assert await jobs.dispatch_ready() == 1
    assert await jobs.dispatch_ready() == 0
    assert len(recorder.sent) == 1


async def test_concurrent_dispatches_send_each_task_once(api_engine, user, agent):
    for _ in range(2):
        await seed_task(api_engine, user["id"], agent)
    recorder = Recorder()
    counts = await asyncio.gather(
        *(service(api_engine, recorder).dispatch_ready() for _ in range(4))
    )
    assert sum(counts) == 2 and len(recorder.sent) == 2 and len(set(recorder.ids)) == 2


async def test_a_dispatcher_that_raises_does_not_stop_the_others(api_engine, user, agent):
    first = await seed_task(api_engine, user["id"], agent, created_at=hours_ago(2))
    second = await seed_task(api_engine, user["id"], agent, created_at=hours_ago(1))

    class Flaky(Recorder):
        async def dispatch(self, task_id: str, run_token: str) -> bool:
            if task_id == first:
                raise RuntimeError("boom")
            return await super().dispatch(task_id, run_token)

    recorder = Flaky()
    with capture_logs() as logs:
        assert await service(api_engine, recorder).dispatch_ready() == 2
    assert recorder.ids == [second]
    assert [e["event"] for e in logs if e["log_level"] == "error"] == ["dispatch_failed"]


async def test_disabled_owner_task_is_failed_by_the_dispatcher(api_engine, make_user):
    gone = await make_user(disabled=True)
    agent = await seed_agent(api_engine, gone["id"])
    chat = await seed_task(api_engine, gone["id"], agent)
    widget_id = await seed_widget(api_engine, gone["id"], agent)
    widget = await seed_task(
        api_engine, gone["id"], agent, source="widget", widget_id=UUID(widget_id)
    )
    recorder = Recorder()

    assert await service(api_engine, recorder).dispatch_ready() == 0

    assert recorder.sent == []
    for task in (chat, widget):
        row = await task_row(api_engine, task)
        assert (row["status"], row["error"]) == ("failed", DISABLED)
    (message,) = await rows(api_engine, "SELECT content FROM agent_messages")
    assert message["content"] == f'Background task "Crawl prices" failed: {DISABLED}'
    (marked,) = await rows(api_engine, "SELECT sync_error FROM widgets")
    assert marked["sync_error"] == WIDGET_FAILED


async def test_dead_running_tasks_are_failed_per_source(api_engine, user, agent):
    owner = user["id"]
    old = hours_ago(1)
    widget_id = await seed_widget(api_engine, owner, agent)
    schedule_id = await seed_schedule(api_engine, owner, agent)
    chat = await seed_task(api_engine, owner, agent, status="running", created_at=old)
    scheduled = await seed_task(
        api_engine,
        owner,
        agent,
        status="running",
        created_at=old,
        source="schedule",
        schedule_id=UUID(schedule_id),
        title="Morning report",
    )
    widget = await seed_task(
        api_engine,
        owner,
        agent,
        status="running",
        created_at=old,
        source="widget",
        widget_id=UUID(widget_id),
    )
    # alive: recent, or recently dispatched, or not running at all
    recent = await seed_task(api_engine, owner, agent, status="running")
    redispatched = await seed_task(
        api_engine, owner, agent, status="running", created_at=old, dispatched_at=hours_ago(0.001)
    )
    waiting = await seed_task(api_engine, owner, agent, status="queued", created_at=old)
    done = await seed_task(api_engine, owner, agent, status="succeeded", created_at=old)

    assert await tasks_service.end_dead_runs(api_engine, TIMEOUT_S) == 3

    errors = {t: (await task_row(api_engine, t))["error"] for t in (chat, scheduled, widget)}
    assert errors == {
        chat: "The task ran out of time or stopped before it finished.",
        scheduled: "The run ran out of time or stopped before it finished.",
        widget: WIDGET_STOPPED,
    }
    for task in (chat, scheduled, widget):
        row = await task_row(api_engine, task)
        assert row["status"] == "failed" and row["finished_at"] is not None
    for task, status in ((recent, "running"), (redispatched, "running"), (waiting, "queued")):
        assert (await task_row(api_engine, task))["status"] == status
    assert (await task_row(api_engine, done))["error"] is None
    (marked,) = await rows(api_engine, "SELECT sync_error FROM widgets")
    assert marked["sync_error"] == WIDGET_STOPPED
    messages = await rows(api_engine, "SELECT content, failed FROM agent_messages ORDER BY seq")
    assert sorted(m["content"] for m in messages) == [
        'Background task "Crawl prices" failed: '
        "The task ran out of time or stopped before it finished.",
        'Scheduled task "Morning report" failed: '
        "The run ran out of time or stopped before it finished.",
    ]
    assert all(m["failed"] for m in messages)
    assert await tasks_service.end_dead_runs(api_engine, TIMEOUT_S) == 0


async def test_a_run_gets_its_whole_timeout_and_a_minute_more(api_engine, user, agent):
    inside = await seed_task(
        api_engine,
        user["id"],
        agent,
        status="running",
        created_at=datetime.now(UTC) - timedelta(seconds=TIMEOUT_S + 50),
    )
    outside = await seed_task(
        api_engine,
        user["id"],
        agent,
        status="running",
        created_at=datetime.now(UTC) - timedelta(seconds=TIMEOUT_S + 70),
    )
    assert await tasks_service.end_dead_runs(api_engine, TIMEOUT_S) == 1
    assert (await task_row(api_engine, inside))["status"] == "running"
    assert (await task_row(api_engine, outside))["status"] == "failed"


async def test_one_bad_task_does_not_stop_the_sweep(api_engine, user, agent, monkeypatch):
    old = hours_ago(1)
    ids = [
        await seed_task(api_engine, user["id"], agent, status="running", created_at=old)
        for _ in range(3)
    ]
    real = tasks_service.settle

    async def flaky(conn, task_id, *args, **kwargs):
        if str(task_id) == ids[1]:
            raise ValueError("a bad row")
        return await real(conn, task_id, *args, **kwargs)

    monkeypatch.setattr(tasks_service, "settle", flaky)
    with capture_logs() as logs:
        assert await tasks_service.end_dead_runs(api_engine, TIMEOUT_S) == 2

    statuses = {t: (await task_row(api_engine, t))["status"] for t in ids}
    assert statuses == {ids[0]: "failed", ids[1]: "running", ids[2]: "failed"}
    assert [e["event"] for e in logs if e["log_level"] == "error"] == ["end_dead_run_failed"]


async def test_one_bad_task_does_not_stop_the_dispatcher_failing_the_others(
    api_engine, make_user, monkeypatch
):
    gone = await make_user(disabled=True)
    agent = await seed_agent(api_engine, gone["id"])
    ids = [await seed_task(api_engine, gone["id"], agent) for _ in range(3)]
    real = tasks_service.settle

    async def flaky(conn, task_id, *args, **kwargs):
        if str(task_id) == ids[0]:
            raise ValueError("a bad row")
        return await real(conn, task_id, *args, **kwargs)

    monkeypatch.setattr(tasks_service, "settle", flaky)
    healthy = await make_user()
    healthy_agent = await seed_agent(api_engine, healthy["id"])
    fine = await seed_task(api_engine, healthy["id"], healthy_agent)
    recorder = Recorder()

    with capture_logs() as logs:
        assert await service(api_engine, recorder).dispatch_ready() == 1

    assert recorder.ids == [fine]
    statuses = {t: (await task_row(api_engine, t))["status"] for t in ids}
    assert statuses == {ids[0]: "queued", ids[1]: "failed", ids[2]: "failed"}
    assert any(e["event"] == "dispatch_skip_failed" for e in logs)


async def test_tick_ends_dead_runs_runs_the_hooks_then_dispatches(api_engine, user, agent):
    dead = await seed_task(api_engine, user["id"], agent, status="running", created_at=hours_ago(1))
    queued = await seed_task(api_engine, user["id"], agent)
    calls: list[tuple[object, datetime]] = []

    async def failing(_engine, _now) -> int:
        raise ValueError("a schedule rule the engine can't read")

    async def counting(engine, now) -> int:
        calls.append((engine, now))
        return 1

    recorder = Recorder()
    jobs = JobsService(api_engine, recorder, settings(), due_work=[failing, counting])

    with capture_logs() as logs:
        await jobs.tick()

    assert (await task_row(api_engine, dead))["status"] == "failed"
    assert recorder.ids == [queued]
    ((seen_engine, seen_now),) = calls
    assert seen_engine is api_engine and seen_now.tzinfo is not None
    assert [e["hook"] for e in logs if e["event"] == "due_work_failed"] == ["failing"]


async def test_claim_each_logs_and_skips_a_row_that_raises():
    handled: list[int] = []

    async def claim(row: int) -> bool:
        if row == 2:
            raise ValueError("legacy offset timezone")
        handled.append(row)
        return row != 3

    with capture_logs() as logs:
        assert await claim_each([1, 2, 3, 4], claim, event="schedule_claim_failed") == 2

    assert handled == [1, 3, 4]
    (failure,) = [e for e in logs if e["event"] == "schedule_claim_failed"]
    assert failure["error"] == "ValueError('legacy offset timezone')"


async def test_kick_dispatches_in_the_background_and_never_raises(api_engine, user, agent):
    task = await seed_task(api_engine, user["id"], agent)
    recorder = Recorder()
    jobs = service(api_engine, recorder)
    jobs.kick()
    for _ in range(100):
        if recorder.sent:
            break
        await asyncio.sleep(0.05)
    assert recorder.ids == [task]

    class Broken(Recorder):
        async def dispatch(self, task_id: str, run_token: str) -> bool:
            raise RuntimeError("down")

    broken_task = await seed_task(api_engine, user["id"], agent)
    with capture_logs() as logs:
        service(api_engine, Broken()).kick()
        for _ in range(100):
            if any(e["event"] == "dispatch_failed" for e in logs):
                break
            await asyncio.sleep(0.05)
    failures = [e for e in logs if e["event"] == "dispatch_failed"]
    assert [e["task_id"] for e in failures] == [broken_task]
    row = await task_row(api_engine, broken_task)
    assert (row["status"], row["dispatch_attempts"]) == ("queued", 1)


def test_kick_outside_an_event_loop_is_harmless():
    JobsService(None, Recorder(), settings()).kick()


class CountingJobs:
    def __init__(self, fail_first: bool = False) -> None:
        self.ticks = 0
        self._fail_first = fail_first

    async def tick(self) -> None:
        self.ticks += 1
        if self._fail_first and self.ticks == 1:
            raise ConnectionError("db down")


class Stop(Exception):
    pass


def stopping_after(sleeps: int):
    calls = 0

    async def sleep(_seconds: float) -> None:
        nonlocal calls
        calls += 1
        if calls >= sleeps:
            raise Stop

    return sleep


async def test_a_bad_tick_is_logged_and_retried_next_interval():
    jobs = CountingJobs(fail_first=True)
    worker = JobsWorker(jobs, InMemoryWriterLock(), 15, sleep=stopping_after(3))
    with capture_logs() as logs, pytest.raises(Stop):
        await worker.run()
    assert jobs.ticks == 3
    assert [e["event"] for e in logs if e["log_level"] == "error"] == ["jobs_tick_failed"]


async def test_the_worker_sleeps_the_poll_interval():
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        if len(slept) == 2:
            raise Stop

    with pytest.raises(Stop):
        await JobsWorker(CountingJobs(), InMemoryWriterLock(), 15, sleep=sleep).run()
    assert slept == [15, 15]


async def test_a_lost_lock_ends_the_worker():
    lock = InMemoryWriterLock()
    jobs = CountingJobs()

    async def sleep(_seconds: float) -> None:
        lock.lose()

    with pytest.raises(LockLost):
        await JobsWorker(jobs, lock, 15, sleep=sleep).run()
    assert jobs.ticks == 1 and lock.held is False


class FlakyLock(InMemoryWriterLock):
    """Fails to ask the database for the lock `failures` times, like a database that is starting."""

    def __init__(self, failures: int) -> None:
        super().__init__()
        self.failures = failures
        self.attempts = 0

    async def acquire(self) -> bool:
        self.attempts += 1
        if self.attempts <= self.failures:
            raise ConnectionError("db starting")
        return await super().acquire()


async def test_a_failing_lock_attempt_is_like_a_busy_lock_and_is_retried():
    jobs = CountingJobs()
    lock = FlakyLock(failures=2)
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        if jobs.ticks >= 1:
            raise Stop

    with capture_logs() as logs, pytest.raises(Stop):
        await JobsWorker(jobs, lock, 15, sleep=sleep).run()

    assert lock.attempts == 3 and jobs.ticks == 1 and slept[:2] == [15, 15]
    failed = [e for e in logs if e["event"] == "jobs_lock_failed"]
    assert len(failed) == 2 and "ConnectionError" in failed[0]["error"]


async def test_a_tick_that_hangs_is_cut_off_logged_and_the_next_one_runs():
    ticks = 0

    class Hanging:
        async def tick(self) -> None:
            nonlocal ticks
            ticks += 1
            if ticks == 1:
                await asyncio.Event().wait()

    worker = JobsWorker(Hanging(), InMemoryWriterLock(), 0.01, sleep=stopping_after(3))
    assert worker.tick_timeout_s == pytest.approx(0.01 * 4)
    with capture_logs() as logs, pytest.raises(Stop):
        await worker.run()

    assert ticks == 3
    errors = [e for e in logs if e["event"] == "jobs_tick_failed"]
    assert len(errors) == 1 and "TimeoutError" in errors[0]["error"]


async def test_two_workers_one_lock(api_engine):
    first_jobs, second_jobs = CountingJobs(), CountingJobs()
    first = JobsWorker(first_jobs, WriterLock(api_engine, JOBS_LOCK_KEY), 0.02)
    second = JobsWorker(second_jobs, WriterLock(api_engine, JOBS_LOCK_KEY), 0.02)

    async def until(condition) -> None:
        async with asyncio.timeout(10):
            while not condition():
                await asyncio.sleep(0.02)

    running = asyncio.create_task(first.run())
    await until(lambda: first_jobs.ticks >= 2)
    with capture_logs() as logs:
        waiting = asyncio.create_task(second.run())
        await asyncio.sleep(0.3)
        assert second_jobs.ticks == 0
        assert [e["event"] for e in logs].count("jobs_lock_busy") == 1

        running.cancel()
        await asyncio.gather(running, return_exceptions=True)
        await until(lambda: second_jobs.ticks >= 2)
    waiting.cancel()
    await asyncio.gather(waiting, return_exceptions=True)
    ticks = first_jobs.ticks
    await asyncio.sleep(0.1)
    assert first_jobs.ticks == ticks


RULE = {"kind": "daily", "times": ["08:00", "18:00"]}


async def seed_updating_widget(engine, owner: dict, agent_id: str, **over) -> str:
    """An active widget with an update task and a schedule, last run two days ago."""
    values = {"schedule": RULE, "last_run_at": hours_ago(48), **over}
    return await seed_widget(engine, owner["id"], agent_id, **values)


async def update_tasks(engine) -> list[dict]:
    return await rows(
        engine, "SELECT * FROM agent_tasks WHERE source = 'widget' ORDER BY created_at"
    )


def test_the_widget_sweep_is_registered_as_due_work():
    assert claim_overdue_widgets in DUE_WORK


def test_the_schedule_sweep_is_registered_as_due_work():
    assert claim_due_schedules in DUE_WORK


async def test_a_due_schedule_is_queued_and_dispatched_in_one_tick(api_engine, user, agent):
    due = await seed_schedule(api_engine, user["id"], agent, due_since=hours_ago(48))
    not_due = await seed_schedule(api_engine, user["id"], agent, enabled=False)
    recorder = Recorder()

    await service(api_engine, recorder).tick()

    (task,) = await rows(api_engine, "SELECT * FROM agent_tasks WHERE source = 'schedule'")
    assert (task["schedule_id"], task["status"]) == (UUID(due), "queued")
    assert recorder.ids == [str(task["id"])]
    assert (
        await rows(api_engine, "SELECT 1 FROM agent_tasks WHERE schedule_id = :i", i=UUID(not_due))
    ) == []


async def test_overdue_widget_is_claimed_once_by_the_worker(api_engine, user, agent, make_user):
    overdue = await seed_updating_widget(api_engine, user, agent)
    await seed_updating_widget(api_engine, user, agent, last_run_at=hours_ago(0.1))  # not due yet
    await seed_updating_widget(api_engine, user, agent, schedule_enabled=False)  # paused
    await seed_updating_widget(api_engine, user, agent, refresh_brief=None)  # a snapshot
    await seed_updating_widget(api_engine, user, agent, schedule=None)  # no schedule
    await seed_updating_widget(api_engine, user, agent, status="proposed", design=None)
    sleeper = await make_user(disabled=True)
    sleeper_agent = await seed_agent(api_engine, sleeper["id"])
    await seed_updating_widget(api_engine, sleeper, sleeper_agent)
    recorder = Recorder()
    jobs = service(api_engine, recorder)

    await jobs.tick()

    (task,) = await update_tasks(api_engine)
    assert (task["widget_id"], task["status"], task["title"]) == (
        UUID(overdue),
        "queued",
        "Update: Sales",
    )
    assert (task["user_id"], task["prompt"]) == (user["id"], "Read today's sales.")
    assert recorder.ids == [str(task["id"])]  # dispatched in the same tick
    claimed = (
        await rows(api_engine, "SELECT last_run_at FROM widgets WHERE id = :i", i=UUID(overdue))
    )[0]
    assert claimed["last_run_at"] > hours_ago(0.1)  # the clock restarts at the claim

    # while an update is queued or running, a later tick queues no second one
    await jobs.tick()
    await jobs.tick()
    assert len(await update_tasks(api_engine)) == 1
    async with api_engine.begin() as conn:
        await conn.execute(
            text("UPDATE agent_tasks SET status = 'running' WHERE id = :i"), {"i": task["id"]}
        )
    await jobs.tick()
    assert len(await update_tasks(api_engine)) == 1

    # once it has finished it is not due again until its next time
    async with api_engine.begin() as conn:
        await conn.execute(
            text("UPDATE agent_tasks SET status = 'succeeded', finished_at = now() WHERE id = :i"),
            {"i": task["id"]},
        )
    await jobs.tick()
    assert len(await update_tasks(api_engine)) == 1


async def test_a_widget_is_overdue_once_now_passes_its_next_time(api_engine, user, agent):
    last = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    first = await seed_updating_widget(api_engine, user, agent, last_run_at=last)
    due = next_run_after(
        Daily(kind="daily", times=["08:00", "18:00"]), "UTC", first, last
    )  # the 18:00 after noon
    assert due == datetime(2026, 12, 8, 18, 0, tzinfo=UTC)

    assert await claim_overdue_widgets(api_engine, due) == 0  # exactly then: not yet
    assert await claim_overdue_widgets(api_engine, due + timedelta(seconds=1)) == 1
    assert await claim_overdue_widgets(api_engine, due + timedelta(hours=5)) == 0  # one at a time
    assert len(await update_tasks(api_engine)) == 1


async def test_a_widget_that_never_ran_counts_from_its_creation(api_engine, user, agent):
    created = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    await seed_updating_widget(api_engine, user, agent, last_run_at=None, created_at=created)
    assert await claim_overdue_widgets(api_engine, created + timedelta(hours=5)) == 0
    assert await claim_overdue_widgets(api_engine, created + timedelta(hours=7)) == 1


def changing_after_the_listing(monkeypatch, sql: str, **params) -> None:
    """The widgets are listed, then `sql` runs (someone paused, updated or deleted one), then the
    sweep goes on to claim: the window the claim has to re-check."""
    from rca.domains.widgets import repository

    real = repository.overdue_candidates

    async def listed_then_changed(conn):
        found = await real(conn)
        async with conn.engine.begin() as other:
            await other.execute(text(sql), params)
        return found

    monkeypatch.setattr(repository, "overdue_candidates", listed_then_changed)


async def test_a_widget_paused_after_the_listing_is_skipped(api_engine, user, agent, monkeypatch):
    one = await seed_updating_widget(api_engine, user, agent)
    changing_after_the_listing(
        monkeypatch, "UPDATE widgets SET schedule_enabled = false WHERE id = :i", i=UUID(one)
    )
    assert await claim_overdue_widgets(api_engine, datetime.now(UTC)) == 0
    assert await update_tasks(api_engine) == []


async def test_a_widget_updated_after_the_listing_is_skipped(api_engine, user, agent, monkeypatch):
    """An update that was queued (or "Update now") between the listing and the claim moved
    `last_run_at`: the due time was worked out from the old one, so the widget is not due."""
    one = await seed_updating_widget(api_engine, user, agent)
    changing_after_the_listing(
        monkeypatch, "UPDATE widgets SET last_run_at = now() WHERE id = :i", i=UUID(one)
    )
    assert await claim_overdue_widgets(api_engine, datetime.now(UTC)) == 0
    assert await update_tasks(api_engine) == []


async def test_a_widget_deleted_after_the_listing_is_skipped_without_an_error(
    api_engine, user, agent, monkeypatch
):
    one = await seed_updating_widget(api_engine, user, agent)
    other = await seed_updating_widget(api_engine, user, agent)
    changing_after_the_listing(monkeypatch, "DELETE FROM widgets WHERE id = :i", i=UUID(one))
    with capture_logs() as logs:
        assert await claim_overdue_widgets(api_engine, datetime.now(UTC)) == 1
    assert [e for e in logs if e["log_level"] == "error"] == []
    (task,) = await update_tasks(api_engine)
    assert task["widget_id"] == UUID(other)


async def test_an_agent_delete_waits_for_a_claim_instead_of_deadlocking(api_engine, user, agent):
    """A claim holds the widget and then inserts a task that names the agent; a delete of the
    agent locks the agent and then wants its widgets. The claim holds the agent first, so the
    delete waits for it and nobody is chosen as a deadlock victim."""
    from rca.domains.tasks import repository as tasks_repository
    from rca.domains.widgets import repository

    await seed_updating_widget(api_engine, user, agent)
    async with api_engine.connect() as claimer:
        async with claimer.begin():
            (listed,) = await repository.overdue_candidates(claimer)
            current = await repository.lock_due_widget(claimer, listed)
            assert current is not None
            delete = asyncio.create_task(delete_agent(api_engine, agent))
            done, _ = await asyncio.wait({delete}, timeout=1.5)
            assert not done, "the delete did not wait for the claim"
            assert await tasks_repository.claim_widget_update(claimer, current) is not None
        await asyncio.wait_for(delete, timeout=10)
    assert await rows(api_engine, "SELECT id FROM agents") == []


async def delete_agent(engine, agent_id: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM agents WHERE id = :i"), {"i": UUID(agent_id)})


async def test_the_listing_leaves_out_what_the_sweep_does_not_need(api_engine, user, agent):
    from rca.domains.widgets import repository

    await seed_updating_widget(api_engine, user, agent)
    async with api_engine.connect() as conn:
        (row,) = await repository.overdue_candidates(conn)
    assert "data" not in row._fields and "design" not in row._fields


async def test_one_unreadable_widget_does_not_stop_the_sweep(api_engine, user, agent):
    odd_zone = await seed_updating_widget(api_engine, user, agent, timezone="Mars/Olympus")
    not_a_rule = await seed_updating_widget(api_engine, user, agent, schedule={"kind": "x"})
    fine = await seed_updating_widget(api_engine, user, agent)

    with capture_logs() as logs:
        assert await claim_overdue_widgets(api_engine, datetime.now(UTC)) == 1

    (task,) = await update_tasks(api_engine)
    assert task["widget_id"] == UUID(fine)
    failed = {e["row"]: e["error"] for e in logs if e["event"] == "widget_overdue_failed"}
    # an unreadable timezone and an unreadable rule are reported the same way as for schedules
    assert set(failed) == {odd_zone, not_a_rule}
    assert all("ValueError" in error for error in failed.values())


async def test_an_unreadable_widget_is_logged_once_until_it_changes(api_engine, user, agent):
    odd_zone = await seed_updating_widget(api_engine, user, agent, timezone="Mars/Olympus")

    def errors(logs):
        return [
            e["row"]
            for e in logs
            if e["event"] == "widget_overdue_failed" and e["log_level"] == "error"
        ]

    with capture_logs() as logs:
        for _ in range(3):  # three 15-second passes
            assert await claim_overdue_widgets(api_engine, datetime.now(UTC)) == 0
    assert errors(logs) == [odd_zone]

    async with api_engine.begin() as conn:  # edited, and still wrong: said again
        await conn.execute(
            text("UPDATE widgets SET timezone = 'Mars/Phobos' WHERE id = :i"), {"i": UUID(odd_zone)}
        )
    with capture_logs() as logs:
        assert await claim_overdue_widgets(api_engine, datetime.now(UTC)) == 0
        assert await claim_overdue_widgets(api_engine, datetime.now(UTC)) == 0
    assert errors(logs) == [odd_zone]

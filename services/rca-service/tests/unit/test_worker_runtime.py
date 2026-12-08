import asyncio

import pytest
from structlog.testing import capture_logs

from rca.workers.runtime import QUEUE_END, Supervisor, shut_down, write_with_retry


class Died(RuntimeError):
    pass


async def test_write_with_retry_retries_after_half_one_and_two_seconds_then_gives_up():
    sleeps: list[float] = []
    calls = 0

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async def write() -> None:
        nonlocal calls
        calls += 1
        raise ConnectionError("db down")

    with capture_logs() as logs:
        assert await write_with_retry(write, sleep=sleep, what="stop") is False

    assert calls == 4 and sleeps == [0.5, 1.0, 2.0]
    dropped = [e for e in logs if e["event"] == "write_dropped"]
    assert len(dropped) == 1 and dropped[0]["what"] == "stop"


async def test_write_with_retry_returns_true_after_a_late_success():
    failures = 2

    async def sleep(_seconds: float) -> None:
        return None

    async def write() -> None:
        nonlocal failures
        if failures:
            failures -= 1
            raise ConnectionError("db down")

    assert await write_with_retry(write, sleep=sleep) is True


async def test_write_with_retry_times_a_hung_write_out():
    async def sleep(_seconds: float) -> None:
        return None

    async def write() -> None:
        await asyncio.Event().wait()

    assert await write_with_retry(write, sleep=sleep, timeout_s=0.01) is False


async def test_a_dead_task_cancels_the_run_and_raises_the_worker_error():
    supervisor = Supervisor("demo", Died)

    async def boom() -> None:
        raise ValueError("bug")

    with capture_logs() as logs, pytest.raises(Died, match="bug"):
        async with supervisor:
            supervisor.spawn(boom(), "boom")
            await asyncio.Event().wait()

    died = [e for e in logs if e["event"] == "demo_task_died"]
    assert [e["task"] for e in died] == ["boom"]


async def test_an_outside_cancellation_is_not_swallowed():
    supervisor = Supervisor("demo", Died)

    async def run() -> None:
        async with supervisor:
            await asyncio.Event().wait()

    task = asyncio.create_task(run())
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_a_task_that_dies_while_draining_is_logged_but_not_fatal():
    supervisor = Supervisor("demo", Died)

    async def boom() -> None:
        raise ValueError("late")

    with capture_logs() as logs:
        async with supervisor:
            supervisor.draining = True
            task = supervisor.spawn(boom(), "boom")
            await asyncio.gather(task, return_exceptions=True)
            await asyncio.sleep(0)

    assert [e["event"] for e in logs] == ["demo_task_died"]


async def test_shut_down_cancels_helpers_lets_the_drained_tasks_finish_and_stops_draining_alarms():
    supervisor = Supervisor("demo", Died)
    queue: asyncio.Queue = asyncio.Queue()
    written: list[int] = []

    async def writer() -> None:
        while (item := await queue.get()) is not QUEUE_END:
            written.append(item)

    async def helper() -> None:
        await asyncio.Event().wait()

    queue.put_nowait(1)
    drain = [asyncio.create_task(writer())]
    helpers = [asyncio.create_task(helper())]

    await shut_down(
        supervisor, helpers=helpers, drain=drain, finish=lambda: queue.put_nowait(QUEUE_END)
    )

    assert written == [1] and supervisor.draining
    assert helpers[0].cancelled() and drain[0].done() and not drain[0].cancelled()


async def test_shut_down_cancels_a_drained_task_that_does_not_finish_in_time():
    supervisor = Supervisor("demo", Died)

    async def stuck() -> None:
        await asyncio.Event().wait()

    drain = [asyncio.create_task(stuck())]

    await shut_down(supervisor, helpers=[], drain=drain, finish=lambda: None, drain_timeout_s=0.01)

    assert drain[0].cancelled()

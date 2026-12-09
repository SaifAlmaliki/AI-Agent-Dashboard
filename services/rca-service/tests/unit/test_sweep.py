from types import SimpleNamespace

from structlog.testing import capture_logs

from rca.core.sweep import Reported, claim_each


async def _fails(_row) -> bool:
    raise ValueError("a rule the engine can't read")


def row(id_: str, rule: str = "x") -> SimpleNamespace:
    return SimpleNamespace(id=id_, rule=rule)


async def test_a_failing_row_is_an_error_the_first_time_and_a_debug_line_after():
    reported = Reported()
    levels = []
    for _ in range(3):
        with capture_logs() as logs:
            await claim_each([row("a")], _fails, event="sweep_failed", reported=reported)
        levels.append([e["log_level"] for e in logs if e["event"] == "sweep_failed"])
    assert levels == [["error"], ["debug"], ["debug"]]


async def test_a_row_that_changed_or_another_row_is_reported_again():
    reported = Reported()
    with capture_logs() as logs:
        await claim_each([row("a"), row("b")], _fails, event="sweep_failed", reported=reported)
        await claim_each(
            [row("a"), row("b", "edited")], _fails, event="sweep_failed", reported=reported
        )
    errors = [(e["row"]) for e in logs if e["log_level"] == "error"]
    assert errors == ["a", "b", "b"]


async def test_the_memory_of_reported_rows_is_bounded():
    reported = Reported(limit=3)
    for n in range(10):
        await claim_each([row(str(n))], _fails, event="sweep_failed", reported=reported)
    assert len(reported) <= 3


async def test_without_a_memory_every_failure_is_an_error():
    with capture_logs() as logs:
        for _ in range(2):
            await claim_each([row("a")], _fails, event="sweep_failed")
    assert [e["log_level"] for e in logs] == ["error", "error"]

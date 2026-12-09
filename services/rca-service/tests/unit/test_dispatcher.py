import json
from pathlib import Path

import httpx
import pytest
from structlog.testing import capture_logs

from rca.core.settings import Settings
from rca.domains.jobs.dispatcher import (
    SIGNATURE_HEADER,
    LocalHttpDispatcher,
    NullDispatcher,
    dispatcher_for,
)

VECTOR = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures" / "job_signature_vector.json").read_text()
)
TASK_ID = "11111111-1111-4111-8111-111111111111"
RUN_TOKEN = "header.payload.signature"


def dispatcher(handler, **over) -> LocalHttpDispatcher:
    return LocalHttpDispatcher(
        "http://web:3000/",
        VECTOR["secret"],
        transport=httpx.MockTransport(handler),
        clock=lambda: VECTOR["t"],
        **over,
    )


async def test_signature_is_hmac_of_t_dot_body():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(202, json={"accepted": True})

    assert await dispatcher(handler).dispatch(TASK_ID, RUN_TOKEN) is True

    (request,) = seen
    assert request.method == "POST"
    assert str(request.url) == "http://web:3000/api/jobs/agent-tasks"
    assert request.content.decode() == VECTOR["body"]
    assert json.loads(request.content) == {"taskId": TASK_ID, "runToken": RUN_TOKEN}
    assert request.headers["content-type"] == "application/json"
    assert request.headers[SIGNATURE_HEADER] == f"t={VECTOR['t']},v1={VECTOR['v1']}"


@pytest.mark.parametrize("status", [200, 202, 204, 409])
async def test_a_2xx_or_409_counts_as_delivered(status):
    assert await dispatcher(lambda _r: httpx.Response(status)).dispatch(TASK_ID, RUN_TOKEN) is True


@pytest.mark.parametrize("status", [301, 400, 401, 404, 500, 503])
async def test_any_other_answer_is_not_delivered(status):
    assert await dispatcher(lambda _r: httpx.Response(status)).dispatch(TASK_ID, RUN_TOKEN) is False


async def test_network_error_is_false():
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    assert await dispatcher(handler).dispatch(TASK_ID, RUN_TOKEN) is False


async def test_a_timeout_is_false():
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    assert await dispatcher(handler).dispatch(TASK_ID, RUN_TOKEN) is False


async def test_the_log_never_holds_the_token_or_the_signature():
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"refused {RUN_TOKEN}")

    with capture_logs() as logs:
        await dispatcher(handler).dispatch(TASK_ID, RUN_TOKEN)

    assert logs and RUN_TOKEN not in repr(logs) and VECTOR["v1"] not in repr(logs)


async def test_null_dispatcher_says_so_once_and_delivers_nothing():
    null = NullDispatcher()
    with capture_logs() as logs:
        assert await null.dispatch(TASK_ID, RUN_TOKEN) is False
        assert await null.dispatch(TASK_ID, RUN_TOKEN) is False
    assert [entry["event"] for entry in logs] == ["dispatch_disabled"]


def settings(**over) -> Settings:
    return Settings(
        _env_file=None,
        RCA_DATABASE_URL="postgresql+asyncpg://u:p@localhost/db",
        RCA_SHARED_SECRET="x" * 32,
        **over,
    )


def test_the_dispatcher_needs_both_the_target_and_the_secret():
    both = settings(JOBS_TARGET_URL="http://web:3000", JOBS_SIGNING_SECRET="s" * 32)
    assert isinstance(dispatcher_for(both), LocalHttpDispatcher)
    assert isinstance(dispatcher_for(settings()), NullDispatcher)
    assert isinstance(dispatcher_for(settings(JOBS_TARGET_URL="http://web:3000")), NullDispatcher)
    assert isinstance(dispatcher_for(settings(JOBS_SIGNING_SECRET="s" * 32)), NullDispatcher)
    assert isinstance(
        dispatcher_for(settings(JOBS_TARGET_URL="", JOBS_SIGNING_SECRET="s" * 32)), NullDispatcher
    )


def test_a_short_signing_secret_is_refused():
    with pytest.raises(ValueError, match="JOBS_SIGNING_SECRET"):
        settings(JOBS_SIGNING_SECRET="short")


def test_the_run_time_must_be_between_two_minutes_and_half_an_hour():
    assert settings().JOBS_TIMEOUT_SECONDS == 300
    for bad in (119, 1801):
        with pytest.raises(ValueError, match="JOBS_TIMEOUT_SECONDS"):
            settings(JOBS_TIMEOUT_SECONDS=bad)
    assert settings(JOBS_TIMEOUT_SECONDS=120).JOBS_TIMEOUT_SECONDS == 120
    assert settings(JOBS_TIMEOUT_SECONDS=1800).JOBS_TIMEOUT_SECONDS == 1800

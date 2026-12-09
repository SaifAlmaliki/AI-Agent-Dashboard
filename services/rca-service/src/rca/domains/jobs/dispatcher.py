"""How a queued task reaches the code that runs it. The one implementation today calls the web
app's run route; another (a queue and a container job) would implement the same `JobDispatcher`
and leave the run route as it is."""

import hashlib
import hmac
import json
import time
from collections.abc import Callable
from typing import Protocol

import httpx
import structlog

from rca.core.settings import Settings

SIGNATURE_HEADER = "x-blyzk-signature"
RUN_PATH = "/api/jobs/agent-tasks"
# What the web app answers when the task was already taken: delivered all the same
ALREADY_TAKEN = 409

log = structlog.get_logger()


class JobDispatcher(Protocol):
    async def dispatch(self, task_id: str, run_token: str) -> bool:
        """Starts the queued task now. True when it was delivered (accepted, or already taken)."""
        ...


def sign(secret: str, body: str, issued_at: int) -> str:
    """The `x-blyzk-signature` value: `t=<unix>,v1=<hex HMAC-SHA256 of "t.body">`."""
    digest = hmac.new(secret.encode(), f"{issued_at}.{body}".encode(), hashlib.sha256).hexdigest()
    return f"t={issued_at},v1={digest}"


class LocalHttpDispatcher:
    """POSTs `{taskId, runToken}`, signed, to the web app's run route; the route answers once it
    has claimed the task and runs it after the response."""

    def __init__(
        self,
        target_url: str,
        secret: str,
        timeout_s: float = 10,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._url = f"{target_url.rstrip('/')}{RUN_PATH}"
        self._secret = secret
        self._timeout_s = timeout_s
        self._transport = transport
        self._clock = clock

    async def dispatch(self, task_id: str, run_token: str) -> bool:
        body = json.dumps({"taskId": task_id, "runToken": run_token}, separators=(",", ":"))
        headers = {
            "content-type": "application/json",
            SIGNATURE_HEADER: sign(self._secret, body, int(self._clock())),
        }
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=self._timeout_s) as web:
                response = await web.post(self._url, content=body, headers=headers)
        except httpx.HTTPError as exc:
            # the error text can quote the request, so only its kind is logged
            log.warning("dispatch_unreachable", task_id=task_id, error=type(exc).__name__)
            return False
        delivered = response.is_success or response.status_code == ALREADY_TAKEN
        if not delivered:
            log.warning("dispatch_refused", task_id=task_id, status=response.status_code)
        return delivered


class NullDispatcher:
    """Used when no target or signing secret is set: nothing is delivered, so queued tasks end
    as unreachable instead of waiting forever."""

    def __init__(self) -> None:
        self._said = False

    async def dispatch(self, task_id: str, run_token: str) -> bool:
        if not self._said:
            self._said = True
            log.warning(
                "dispatch_disabled", reason="JOBS_TARGET_URL or JOBS_SIGNING_SECRET not set"
            )
        return False


def dispatcher_for(settings: Settings) -> JobDispatcher:
    secret = settings.JOBS_SIGNING_SECRET
    if not settings.JOBS_TARGET_URL or secret is None:
        return NullDispatcher()
    return LocalHttpDispatcher(settings.JOBS_TARGET_URL, secret.get_secret_value())

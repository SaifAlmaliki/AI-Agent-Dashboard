import asyncio

import structlog
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status

from rca.api.deps import Runtime
from rca.core.auth import AuthError, verify_stream_token
from rca.ingest.hub import ClientQueue, HelloMessage, StreamFilter, stream_json

router = APIRouter()
log = structlog.get_logger()


@router.websocket("/stream")
async def stream(websocket: WebSocket, token: str = "", assets: str = "") -> None:
    """Live feed: a `hello` with every stacker state, then tag, alarm, mode, state, incident and
    anomaly messages.

    Auth is the `token` query parameter (a stream token from `POST /v1/auth/stream-token`, valid
    for 60 s, one per connection); a bad token or a disallowed `Origin` is closed with 1008 before
    the handshake completes. `assets` is a comma-separated list of asset path prefixes whose tag
    values are forwarded; without it no tag messages are sent. The messages are the
    `StreamMessage` schemas.
    """
    runtime: Runtime = websocket.app.state.runtime
    reason = _reject_reason(websocket, runtime, token)
    if reason is not None:
        log.warning("ws_rejected", reason=reason)
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    queue = runtime.hub.register(
        StreamFilter(assets=[a.strip() for a in assets.split(",") if a.strip()])
    )
    try:
        hello = HelloMessage(
            source_mode=runtime.settings.TWIN_SOURCE_MODE, states=runtime.plant.tracker.snapshot()
        )
        await websocket.send_text(stream_json(hello))
        await _forward(websocket, queue)
    except WebSocketDisconnect:
        pass
    finally:
        runtime.hub.unregister(queue)


def _reject_reason(websocket: WebSocket, runtime: Runtime, token: str) -> str | None:
    try:
        verify_stream_token(token, runtime.settings.RCA_SHARED_SECRET.get_secret_value())
    except AuthError:
        return "token"
    origin = websocket.headers.get("origin")
    if origin is not None and origin.rstrip("/") not in runtime.settings.allowed_origins:
        return "origin"
    return None


async def _send_loop(websocket: WebSocket, queue: ClientQueue) -> None:
    try:
        while True:
            await websocket.send_text(stream_json(await queue.get()))
    except (WebSocketDisconnect, RuntimeError):
        pass  # the client is gone; the receive loop sees the disconnect and ends the handler
    except Exception as exc:
        log.error("ws_send_failed", error=repr(exc), exc_info=exc)
        await websocket.close(code=status.WS_1011_INTERNAL_ERROR)


async def _forward(websocket: WebSocket, queue: ClientQueue) -> None:
    """Send queued messages until the client goes away, which only reading its side reveals.

    Nothing is awaited after the disconnect: the handler ends at once and the send task is
    cancelled in the background.
    """
    sender = asyncio.create_task(_send_loop(websocket, queue))
    try:
        while (await websocket.receive())["type"] != "websocket.disconnect":
            pass
    finally:
        sender.cancel()

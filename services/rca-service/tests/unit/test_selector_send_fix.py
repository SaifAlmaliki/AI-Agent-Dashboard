"""CPython's selector socket transport (the Windows loop aiomqtt needs, which has no sendmsg) pops a
buffer before it knows send() took it. `use_windows_selector_loop` installs a fix; these tests drive
the transport with a socket whose send() blocks or sends part of a buffer.

They run only where the fix is installed: Windows on a CPython whose `_write_send` is the source it
was checked against (3.13.1, 3.14.6). On another Windows Python (unknown source, or one that fixed
the bug, 3.15) they are skipped with that reason, so on the verified versions they are a tripwire
for the fix itself and an upgrade to another version shows up as skips, not as failures."""

import asyncio
import socket
import sys
from asyncio import selector_events

import pytest
from structlog.testing import capture_logs

from rca.workers import runtime

windows_only = pytest.mark.skipif(
    sys.platform != "win32" or runtime.STOCK_WRITE_SEND is None,
    reason=(
        "needs Windows (the transport has no sendmsg there) on a CPython whose _write_send is "
        "the source the fix was checked against; this one is unknown or already fixed"
    ),
)
BUFFERS = [b"AAAA", b"BBBB", b"CCCC"]


class FlakySocket:
    """Wraps a socket; each `send` follows the script: "block", a byte limit, or normal."""

    def __init__(self, sock: socket.socket, script: list) -> None:
        self._sock = sock
        self._script = script

    def send(self, data) -> int:
        step = self._script.pop(0) if self._script else None
        if step == "block":
            raise BlockingIOError
        if isinstance(step, int):
            data = bytes(data)[:step]
        return self._sock.send(data)

    def __getattr__(self, name):
        return getattr(self._sock, name)


async def deliver(script: list) -> bytes:
    """Writes BUFFERS with one `writelines` through a transport whose socket follows `script`;
    returns what the peer received."""
    loop = asyncio.get_running_loop()
    ours, peer = socket.socketpair()
    ours.setblocking(False)
    peer.setblocking(False)
    transport, _ = await loop.create_connection(asyncio.Protocol, sock=ours)
    transport._sock = FlakySocket(transport._sock, script)
    transport.writelines(BUFFERS)
    received = b""
    deadline = loop.time() + 3
    while len(received) < sum(map(len, BUFFERS)) and loop.time() < deadline:
        await asyncio.sleep(0.01)
        try:
            received += peer.recv(100)
        except BlockingIOError:
            pass
    transport.abort()
    peer.close()
    return received


@windows_only
async def test_a_blocked_send_keeps_the_buffer_it_could_not_send():
    assert await deliver(["block", "block"]) == b"".join(BUFFERS)


@windows_only
async def test_a_partial_send_keeps_the_rest_of_the_buffer_in_order():
    assert await deliver([2, "block", 3]) == b"".join(BUFFERS)


@windows_only
async def test_the_stock_transport_loses_the_buffer_that_met_a_blocked_send(monkeypatch):
    """The control: without the fix the first buffer is gone (what this fix exists for)."""
    assert runtime.STOCK_WRITE_SEND is not None
    monkeypatch.setattr(
        selector_events._SelectorSocketTransport, "_write_send", runtime.STOCK_WRITE_SEND
    )

    assert await deliver(["block"]) == b"BBBBCCCC"


def test_an_unknown_transport_source_is_left_alone_with_a_warning():
    class Other:
        def _write_send(self):
            return "not the code that was checked"

    original = Other._write_send
    with capture_logs() as logs:
        assert runtime.install_selector_send_fix(Other) is False

    assert Other._write_send is original
    assert [e["event"] for e in logs] == ["selector_send_fix_skipped"]
    assert logs[0]["log_level"] == "warning"


@windows_only
def test_the_fix_is_installed_once_and_only_on_the_checked_source():
    assert runtime.install_selector_send_fix() is True  # already installed: reported, not redone
    patched = selector_events._SelectorSocketTransport._write_send
    assert patched is not runtime.STOCK_WRITE_SEND
    assert runtime.install_selector_send_fix() is True
    assert selector_events._SelectorSocketTransport._write_send is patched

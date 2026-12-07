"""The internal bus and the replay publish, so they may only target a local broker.

Source clients (MQTT subscriber, OPC UA reader) never publish. Everything that does publish
checks its host here first, so a mistyped or copied production host cannot receive a write.
"""

import os

LOCAL_BROKER_HOSTS = frozenset({"mosquitto", "localhost", "127.0.0.1", "::1"})
OVERRIDE_VAR = "TWIN_ALLOW_NONLOCAL_BUS"


def is_local_broker(host: str) -> bool:
    return host.strip().strip("[]").lower() in LOCAL_BROKER_HOSTS


def nonlocal_override_set() -> bool:
    """Read from the process environment on purpose, never from a .env file."""
    return os.environ.get(OVERRIDE_VAR) == "1"


def require_local_broker(host: str, setting: str) -> None:
    if is_local_broker(host) or nonlocal_override_set():
        return
    raise ValueError(
        f"{setting}={host!r} is not a local broker "
        f"({', '.join(sorted(LOCAL_BROKER_HOSTS))}); "
        f"set {OVERRIDE_VAR}=1 in the process environment to allow it"
    )

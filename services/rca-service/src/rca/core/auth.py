import argparse
import os
import time
from datetime import datetime
from typing import Any, Literal

import jwt
from pydantic import BaseModel, ConfigDict

from rca.core.permissions import ROLES, Permission, permissions_for
from rca.core.settings import get_settings

ALGORITHM = "HS256"
ISSUER = "blyzk"
STREAM_AUDIENCE = "blyzk-stream"
STREAM_USE = "stream"
LEEWAY_S = 5
STREAM_TTL_S = 60
STREAM_REQUIRED_CLAIMS = ["exp", "iat", "sub", "role", "use"]


class AuthError(Exception):
    pass


class Principal(BaseModel):
    """Who is calling. `kind` is how they got in: a `session` bearer or a background `run` token."""

    model_config = ConfigDict(frozen=True)

    sub: str
    name: str
    role: str
    kind: Literal["session", "run"] = "session"
    email: str = ""
    image: str | None = None
    must_change_password: bool = False
    session_expires_at: datetime | None = None
    session_id: str | None = None
    task_id: str | None = None
    agent_id: str | None = None

    @property
    def permissions(self) -> frozenset[Permission]:
        return permissions_for(self.role)


def _number(claims: dict[str, Any], key: str) -> float:
    value = claims[key]
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise AuthError(f"claim {key!r} must be a number")
    return float(value)


def decode_token(
    token: str,
    secret: str,
    *,
    audience: str,
    required: list[str],
    now: float | None = None,
) -> dict[str, Any]:
    """Verify an HS256 token of ours and return its claims; `now` (epoch seconds) is only for tests.

    PyJWT cannot take a clock: it checks signature, issuer, audience and required claims, and
    exp/iat/nbf are checked here against `now`, so tests and production share one code path.
    """
    now = time.time() if now is None else now
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM],
            audience=audience,
            issuer=ISSUER,
            leeway=LEEWAY_S,
            options={
                "require": required,
                "verify_exp": False,
                "verify_iat": False,
                "verify_nbf": False,
            },
        )
    except jwt.PyJWTError as exc:
        raise AuthError(str(exc) or type(exc).__name__) from exc

    if _number(claims, "exp") <= now - LEEWAY_S:
        raise AuthError("token expired")
    if _number(claims, "iat") > now + LEEWAY_S:
        raise AuthError("token issued in the future")
    if "nbf" in claims and _number(claims, "nbf") > now + LEEWAY_S:
        raise AuthError("token not yet valid")
    return claims


def issue_token(
    claims: dict[str, Any], secret: str, *, audience: str, ttl_s: int, now: float | None = None
) -> str:
    issued = int(time.time() if now is None else now)
    body = {**claims, "iat": issued, "exp": issued + ttl_s, "iss": ISSUER, "aud": audience}
    return jwt.encode(body, secret, algorithm=ALGORITHM)


def unverified_audience(token: str) -> str | None:
    """The `aud` a token claims, without trusting it: only to pick which verifier to use."""
    try:
        audience = jwt.decode(token, options={"verify_signature": False}).get("aud")
    except jwt.PyJWTError:
        return None
    return audience if isinstance(audience, str) else None


def verify_stream_token(token: str, secret: str, now: float | None = None) -> Principal:
    """The WebSocket's credential: its own audience and a `use` claim, so it is never a bearer."""
    claims = decode_token(
        token, secret, audience=STREAM_AUDIENCE, required=STREAM_REQUIRED_CLAIMS, now=now
    )
    if claims["use"] != STREAM_USE:
        raise AuthError("not a stream token")
    if claims["role"] not in ROLES:
        raise AuthError("unknown role")
    name = claims.get("name", claims["sub"])
    if not isinstance(name, str):
        raise AuthError("claim 'name' must be a string")
    return Principal(sub=claims["sub"], name=name, role=claims["role"])


def sign_stream_token(principal: Principal, secret: str, now: float | None = None) -> str:
    claims = {
        "sub": principal.sub,
        "name": principal.name,
        "role": principal.role,
        "use": STREAM_USE,
    }
    return issue_token(claims, secret, audience=STREAM_AUDIENCE, ttl_s=STREAM_TTL_S, now=now)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m rca.core.auth")
    commands = parser.add_subparsers(dest="command", required=True)
    dev = commands.add_parser(
        "dev-token", help="print a 60 s stream token (WebSocket only) signed with RCA_SHARED_SECRET"
    )
    dev.add_argument("--role", choices=sorted(ROLES), default="engineer")
    dev.add_argument("--name", default="dev")
    dev.add_argument("--sub", default="dev")
    args = parser.parse_args(argv)
    # Only the shared secret matters here. On the host (`uv run python -m rca.core.auth dev-token`)
    # there is no database password, so Settings must not insist on one.
    os.environ.setdefault("RCA_DATABASE_URL", "postgresql+asyncpg://unused@localhost/unused")
    secret = get_settings().RCA_SHARED_SECRET.get_secret_value()
    print(sign_stream_token(Principal(sub=args.sub, name=args.name, role=args.role), secret))


if __name__ == "__main__":
    main()

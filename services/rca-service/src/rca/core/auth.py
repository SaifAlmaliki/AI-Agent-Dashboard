import argparse
import os
import time
from typing import Any, Literal, get_args

import jwt
from pydantic import BaseModel, ConfigDict

from rca.core.settings import get_settings

ALGORITHM = "HS256"
ISSUER = "blyzk"
AUDIENCE = "rca-api"
LEEWAY_S = 5
TOKEN_TTL_S = 60
REQUIRED_CLAIMS = ["exp", "iat", "sub", "role"]

Role = Literal["admin", "engineer", "operator", "member"]  # "member" goes in Phase 5
ROLES = frozenset(get_args(Role))


class AuthError(Exception):
    pass


class Principal(BaseModel):
    model_config = ConfigDict(frozen=True)

    sub: str
    name: str
    role: Role


def _number(claims: dict[str, Any], key: str) -> float:
    value = claims[key]
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise AuthError(f"claim {key!r} must be a number")
    return float(value)


def verify_token(token: str, secret: str, now: float | None = None) -> Principal:
    """Verify an HS256 token; `now` (epoch seconds) is only for tests.

    PyJWT cannot take a clock: it checks signature, issuer, audience and required claims, and
    exp/iat/nbf are checked here against `now`, so tests and production share one code path.
    """
    now = time.time() if now is None else now
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM],
            audience=AUDIENCE,
            issuer=ISSUER,
            leeway=LEEWAY_S,
            options={
                "require": REQUIRED_CLAIMS,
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
    if claims["role"] not in ROLES:
        raise AuthError("unknown role")
    name = claims.get("name", claims["sub"])
    if not isinstance(name, str):
        raise AuthError("claim 'name' must be a string")
    return Principal(sub=claims["sub"], name=name, role=claims["role"])


def sign_token(principal: Principal, secret: str, now: float | None = None) -> str:
    issued = int(time.time() if now is None else now)
    return jwt.encode(
        {
            "sub": principal.sub,
            "name": principal.name,
            "role": principal.role,
            "iat": issued,
            "exp": issued + TOKEN_TTL_S,
            "iss": ISSUER,
            "aud": AUDIENCE,
        },
        secret,
        algorithm=ALGORITHM,
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m rca.core.auth")
    commands = parser.add_subparsers(dest="command", required=True)
    dev = commands.add_parser("dev-token", help="print a 60 s token signed with RCA_SHARED_SECRET")
    dev.add_argument("--role", choices=sorted(ROLES), default="engineer")
    dev.add_argument("--name", default="dev")
    dev.add_argument("--sub", default="dev")
    args = parser.parse_args(argv)
    # Only the shared secret matters here. `docker compose exec` skips the entrypoint that builds
    # RCA_DATABASE_URL, so don't require it.
    os.environ.setdefault("RCA_DATABASE_URL", "postgresql+asyncpg://unused@localhost/unused")
    secret = get_settings().RCA_SHARED_SECRET.get_secret_value()
    print(sign_token(Principal(sub=args.sub, name=args.name, role=args.role), secret))


if __name__ == "__main__":
    main()

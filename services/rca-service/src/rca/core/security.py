"""Passwords, session tokens and run tokens. The password hash is byte-compatible with the one
`lib/auth/password.ts` made, so existing users keep their passwords."""

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from functools import cache

from rca.core.auth import AuthError, decode_token, issue_token

SCRYPT_N = 2**15
SCRYPT_R = 8
SCRYPT_P = 1
SALT_BYTES = 16
KEY_BYTES = 64
MAXMEM = 64 * 1024 * 1024
# What verify accepts from a stored hash, far above what we make: a damaged row can't make a
# sign-in cost seconds
MAX_N = 2**16
MAX_R = 16
MAX_P = 4
MAX_KEY_BYTES = 128

MIN_LENGTH = 8
MAX_LENGTH = 128
PASSWORD_ALPHABET = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
GENERATED_LENGTH = 16

RUN_AUDIENCE = "blyzk-run"
RUN_SCOPE = "run"
RUN_REQUIRED_CLAIMS = ["exp", "iat", "sub", "agentId", "taskId", "scope"]


def _scrypt(plain: str, salt: bytes, n: int, r: int, p: int, length: int) -> bytes:
    return hashlib.scrypt(plain.encode(), salt=salt, n=n, r=r, p=p, maxmem=MAXMEM, dklen=length)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def hash_password(plain: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    key = _scrypt(plain, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P, KEY_BYTES)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(key)}"


def _parameter(text: str) -> int:
    if not (text.isascii() and text.isdigit()):
        raise ValueError(text)
    value = int(text)
    if value < 1:
        raise ValueError(text)
    return value


def verify_password(plain: str, stored: str) -> bool:
    """Constant-time check; False for anything that isn't a well-formed scrypt hash."""
    try:
        scheme, n, r, p, salt, key = stored.split("$")
        if scheme != "scrypt":
            return False
        salt_bytes = base64.b64decode(salt, validate=True)
        expected = base64.b64decode(key, validate=True)
        if not salt_bytes or not expected or len(expected) > MAX_KEY_BYTES:
            return False
        params = (_parameter(n), _parameter(r), _parameter(p))
        if any(value > limit for value, limit in zip(params, (MAX_N, MAX_R, MAX_P), strict=True)):
            return False
        actual = _scrypt(plain, salt_bytes, *params, len(expected))
    except (ValueError, OverflowError):
        return False
    return hmac.compare_digest(actual, expected)


@cache
def dummy_password_hash() -> str:
    """A valid hash of a random value, so an unknown email costs the same as a wrong password.
    Made on first use: importing this module costs nothing."""
    return hash_password(secrets.token_hex(32))


def password_problem(plain: str) -> str | None:
    if len(plain) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters."
    if len(plain) > MAX_LENGTH:
        return f"Use at most {MAX_LENGTH} characters."
    return None


def generate_password() -> str:
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(GENERATED_LENGTH))


def new_session_token() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class RunClaims:
    sub: str
    agent_id: str
    task_id: str
    exp: int


def sign_run_token(
    *,
    user_id: str,
    agent_id: str,
    task_id: str,
    secret: str,
    ttl_s: int,
    now: float | None = None,
) -> str:
    claims = {"sub": user_id, "agentId": agent_id, "taskId": task_id, "scope": RUN_SCOPE}
    return issue_token(claims, secret, audience=RUN_AUDIENCE, ttl_s=ttl_s, now=now)


def verify_run_token(token: str, secret: str, now: float | None = None) -> RunClaims:
    claims = decode_token(
        token, secret, audience=RUN_AUDIENCE, required=RUN_REQUIRED_CLAIMS, now=now
    )
    if claims["scope"] != RUN_SCOPE:
        raise AuthError("not a run token")
    values = (claims["sub"], claims["agentId"], claims["taskId"])
    if not all(isinstance(value, str) and value for value in values):
        raise AuthError("run token claims must be strings")
    return RunClaims(*values, exp=int(claims["exp"]))

"""Sign-in, sessions and password changes. Sessions are opaque 32-byte tokens; only their SHA-256
is stored. `AuthPrincipalSource` is what `require_principal` asks to turn a bearer into a user."""

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import Row
from sqlalchemy.ext.asyncio import AsyncEngine

from rca.api.deps import PrincipalSource
from rca.core.auth import Principal
from rca.core.errors import Locked, Unauthorized, Unavailable, Validation
from rca.core.security import (
    RunClaims,
    dummy_password_hash,
    hash_password,
    hash_token,
    new_session_token,
    password_problem,
    verify_password,
)
from rca.domains.auth import repository
from rca.domains.auth.schemas import SignInOut

SESSION_DAYS = 7
MAX_FAILED_SIGN_INS = 5
LOCK_MINUTES = 15

SESSION_LENGTH = timedelta(days=SESSION_DAYS)
SLIDE_BELOW = SESSION_LENGTH / 2
LOCK_FOR = timedelta(minutes=LOCK_MINUTES)

BAD_CREDENTIALS = "Email or password is incorrect."
TOO_MANY_ATTEMPTS = "Too many attempts. Try again in a few minutes."


def normalize_email(raw: str) -> str:
    return raw.strip().lower()


def _now() -> datetime:
    return datetime.now(UTC)


def _is_locked(locked_until: datetime | None, now: datetime) -> bool:
    return locked_until is not None and locked_until > now


async def _matches(password: str, stored: str) -> bool:
    """scrypt is deliberately slow: keep it off the event loop."""
    return await asyncio.to_thread(verify_password, password, stored)


async def _spend_a_verify(password: str) -> None:
    await asyncio.to_thread(lambda: verify_password(password, dummy_password_hash()))


async def sign_in(engine: AsyncEngine, email: str, password: str) -> SignInOut:
    async with engine.connect() as conn:
        user = await repository.find_user_by_email(conn, normalize_email(email))
    if user is None:
        await _spend_a_verify(password)
        raise Unauthorized(BAD_CREDENTIALS, code="bad_credentials")
    if _is_locked(user.locked_until, _now()):
        raise Locked(TOO_MANY_ATTEMPTS)

    if not await _matches(password, user.password_hash):
        async with engine.begin() as conn:
            locked_until = await repository.register_failed_sign_in(
                conn, user.id, max_failures=MAX_FAILED_SIGN_INS, lock_for=LOCK_FOR
            )
        # Read back from the row: attempts that started before the lock was set must not get a
        # plain "incorrect" once it is in force
        if _is_locked(locked_until, _now()):
            raise Locked(TOO_MANY_ATTEMPTS)
        raise Unauthorized(BAD_CREDENTIALS, code="bad_credentials")
    if user.disabled_at is not None:
        raise Unauthorized(BAD_CREDENTIALS, code="bad_credentials")

    token = new_session_token()
    expires_at = _now() + SESSION_LENGTH
    async with engine.begin() as conn:
        if not await repository.mark_signed_in(conn, user.id):
            raise Locked(TOO_MANY_ATTEMPTS)
        await repository.create_session(conn, user.id, hash_token(token), expires_at)
    return SignInOut(
        token=token, expires_at=expires_at, must_change_password=user.must_change_password
    )


async def has_admin(engine: AsyncEngine) -> bool:
    async with engine.connect() as conn:
        return await repository.has_active_admin(conn)


async def sign_out(engine: AsyncEngine, principal: Principal) -> None:
    if principal.session_id is None:
        return
    async with engine.begin() as conn:
        await repository.delete_session(conn, principal.session_id)


async def change_password(
    engine: AsyncEngine, principal: Principal, current: str, new: str
) -> None:
    async with engine.connect() as conn:
        stored = await repository.password_hash(conn, principal.sub)
    if stored is None or not await _matches(current, stored):
        raise Validation("Your current password is incorrect.", code="wrong_password")
    if (problem := password_problem(new)) is not None:
        raise Validation(problem, code="weak_password")
    if new == current:
        raise Validation("Choose a password you haven't used here.", code="same_password")

    hashed = await asyncio.to_thread(hash_password, new)
    async with engine.begin() as conn:
        await repository.set_password(conn, principal.sub, hashed, must_change=False)
        await repository.revoke_sessions(conn, principal.sub, principal.session_id)


def _principal(row: Row, **fields) -> Principal:
    return Principal(
        sub=row.user_id,
        name=row.name,
        email=row.email,
        image=row.image,
        role=row.role,
        must_change_password=row.must_change_password,
        **fields,
    )


class AuthPrincipalSource(PrincipalSource):
    """Resolves session and run bearers against the database. It sets `kind` on what it returns;
    `require_principal` stamps it again from the bearer it verified. Without an engine (an app
    built from injected stores, as in unit tests) every lookup answers `Unavailable`."""

    def __init__(self, engine: AsyncEngine | None) -> None:
        self._engine = engine

    @property
    def engine(self) -> AsyncEngine:
        if self._engine is None:
            raise Unavailable("The database isn't available.")
        return self._engine

    async def for_session(self, token: str) -> Principal | None:
        now = _now()
        session_id = hash_token(token)
        async with self.engine.begin() as conn:
            row = await repository.find_session(conn, session_id, now)
            if row is None:
                return None
            expires_at = row.expires_at
            if expires_at - now < SLIDE_BELOW:
                expires_at = now + SESSION_LENGTH
                await repository.slide_session(conn, session_id, expires_at)
        return _principal(row, kind="session", session_id=session_id, session_expires_at=expires_at)

    async def for_run(self, claims: RunClaims) -> Principal | None:
        async with self.engine.connect() as conn:
            row = await repository.user_principal_row(conn, claims.sub)
        if row is None:
            return None
        return _principal(row, kind="run", task_id=claims.task_id, agent_id=claims.agent_id)

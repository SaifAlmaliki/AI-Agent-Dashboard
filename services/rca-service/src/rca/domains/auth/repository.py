"""All SQL of the auth domain: users' sign-in state and the sessions table."""

from datetime import datetime, timedelta

from sqlalchemy import Row, case, delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncConnection

from rca.db.app_tables import sessions, users

_PRINCIPAL_COLUMNS = (
    users.c.id.label("user_id"),
    users.c.name,
    users.c.email,
    users.c.image,
    users.c.role,
    users.c.must_change_password,
)


async def find_user_by_email(conn: AsyncConnection, email: str) -> Row | None:
    """The user with this (already normalised) email, with everything sign-in decides on."""
    result = await conn.execute(
        select(
            users.c.id,
            users.c.password_hash,
            users.c.must_change_password,
            users.c.disabled_at,
            users.c.locked_until,
        ).where(users.c.email == email)
    )
    return result.first()


async def register_failed_sign_in(
    conn: AsyncConnection, user_id: str, *, max_failures: int, lock_for: timedelta
) -> datetime | None:
    """Counts one failure in SQL, so parallel guesses can't all write the same stale count; the
    failure that reaches `max_failures` resets the counter and sets the lock. Returns the row's
    `locked_until` after the update (an old, past lock if this failure did not lock)."""
    reached = users.c.failed_sign_ins + 1 >= max_failures
    result = await conn.execute(
        update(users)
        .where(users.c.id == user_id)
        .values(
            failed_sign_ins=case((reached, 0), else_=users.c.failed_sign_ins + 1),
            locked_until=case((reached, func.now() + lock_for), else_=users.c.locked_until),
        )
        .returning(users.c.locked_until)
    )
    return result.scalar_one_or_none()


async def mark_signed_in(conn: AsyncConnection, user_id: str) -> bool:
    """Resets the failure counter and stamps the sign-in, but only while the account is not
    locked: a correct guess that raced the lock can't sign in."""
    result = await conn.execute(
        update(users)
        .where(
            users.c.id == user_id,
            (users.c.locked_until.is_(None)) | (users.c.locked_until <= func.now()),
        )
        .values(failed_sign_ins=0, locked_until=None, last_sign_in_at=func.now())
        .returning(users.c.id)
    )
    return result.first() is not None


async def create_session(
    conn: AsyncConnection, user_id: str, token_hash: str, expires_at: datetime
) -> None:
    await conn.execute(
        delete(sessions).where(sessions.c.user_id == user_id, sessions.c.expires_at < func.now())
    )
    await conn.execute(
        insert(sessions).values(id=token_hash, user_id=user_id, expires_at=expires_at)
    )


async def find_session(conn: AsyncConnection, token_hash: str, now: datetime) -> Row | None:
    """The live session with its (not disabled) user."""
    result = await conn.execute(
        select(sessions.c.id.label("session_id"), sessions.c.expires_at, *_PRINCIPAL_COLUMNS)
        .join(users, users.c.id == sessions.c.user_id)
        .where(
            sessions.c.id == token_hash, sessions.c.expires_at > now, users.c.disabled_at.is_(None)
        )
    )
    return result.first()


async def slide_session(conn: AsyncConnection, session_id: str, expires_at: datetime) -> None:
    await conn.execute(
        update(sessions).where(sessions.c.id == session_id).values(expires_at=expires_at)
    )


async def delete_session(conn: AsyncConnection, token_hash: str) -> None:
    await conn.execute(delete(sessions).where(sessions.c.id == token_hash))


async def revoke_sessions(
    conn: AsyncConnection, user_id: str, except_session_id: str | None = None
) -> None:
    condition = sessions.c.user_id == user_id
    if except_session_id is not None:
        condition = condition & (sessions.c.id != except_session_id)
    await conn.execute(delete(sessions).where(condition))


async def password_hash(conn: AsyncConnection, user_id: str) -> str | None:
    result = await conn.execute(select(users.c.password_hash).where(users.c.id == user_id))
    return result.scalar_one_or_none()


async def set_password(
    conn: AsyncConnection,
    user_id: str,
    password_hash: str,
    *,
    must_change: bool,
    clear_lockout: bool = False,
) -> None:
    values: dict[str, object] = {
        "password_hash": password_hash,
        "must_change_password": must_change,
        "updated_at": func.now(),
    }
    if clear_lockout:
        values |= {"failed_sign_ins": 0, "locked_until": None}
    await conn.execute(update(users).where(users.c.id == user_id).values(**values))


async def has_active_admin(conn: AsyncConnection) -> bool:
    result = await conn.execute(
        select(users.c.id).where(users.c.role == "admin", users.c.disabled_at.is_(None)).limit(1)
    )
    return result.first() is not None


async def is_user_active(conn: AsyncConnection, user_id: str) -> bool:
    result = await conn.execute(
        select(users.c.id).where(users.c.id == user_id, users.c.disabled_at.is_(None))
    )
    return result.first() is not None


async def user_principal_row(conn: AsyncConnection, user_id: str) -> Row | None:
    """What a principal is made of, for an active user (None for a disabled or unknown one)."""
    result = await conn.execute(
        select(*_PRINCIPAL_COLUMNS).where(users.c.id == user_id, users.c.disabled_at.is_(None))
    )
    return result.first()

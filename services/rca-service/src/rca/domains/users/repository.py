"""All SQL of the users domain. Sessions and passwords are the auth repository's."""

from sqlalchemy import Row, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from rca.db.app_tables import agent_browsers, users

_ADMIN_COLUMNS = (
    users.c.id,
    users.c.name,
    users.c.email,
    users.c.role,
    users.c.disabled_at,
    users.c.must_change_password,
    users.c.created_at,
    users.c.last_sign_in_at,
)


async def list_users(conn: AsyncConnection) -> list[Row]:
    """Oldest first."""
    result = await conn.execute(select(*_ADMIN_COLUMNS).order_by(users.c.created_at, users.c.id))
    return list(result.all())


async def insert_user(
    conn: AsyncConnection,
    *,
    name: str,
    email: str,
    role: str,
    password_hash: str,
    must_change_password: bool,
) -> Row | None:
    """None when the email is taken."""
    result = await conn.execute(
        insert(users)
        .values(
            name=name,
            email=email,
            role=role,
            password_hash=password_hash,
            must_change_password=must_change_password,
        )
        .on_conflict_do_nothing(index_elements=[users.c.email])
        .returning(*_ADMIN_COLUMNS)
    )
    return result.first()


async def lock_active_admin_ids(conn: AsyncConnection) -> list[str]:
    """Locks every active admin until the transaction ends (in id order, so two changes can't
    deadlock) and returns their ids: what a change counts and acts on can't move meanwhile."""
    result = await conn.execute(
        select(users.c.id)
        .where(users.c.role == "admin", users.c.disabled_at.is_(None))
        .order_by(users.c.id)
        .with_for_update()
    )
    return list(result.scalars())


async def find_user(conn: AsyncConnection, user_id: str) -> Row | None:
    """The user, locked until the transaction ends."""
    result = await conn.execute(
        select(users.c.id, users.c.role, users.c.disabled_at)
        .where(users.c.id == user_id)
        .with_for_update()
    )
    return result.first()


async def set_role(conn: AsyncConnection, user_id: str, role: str) -> None:
    await conn.execute(
        update(users).where(users.c.id == user_id).values(role=role, updated_at=func.now())
    )


async def set_disabled(conn: AsyncConnection, user_id: str, disabled: bool) -> None:
    """Disabling keeps the time of an earlier disable."""
    value = func.coalesce(users.c.disabled_at, func.now()) if disabled else None
    await conn.execute(
        update(users).where(users.c.id == user_id).values(disabled_at=value, updated_at=func.now())
    )


async def promote_to_admin(conn: AsyncConnection, user_id: str, password_hash: str) -> None:
    """An admin with this password, enabled and no longer locked out."""
    await conn.execute(
        update(users)
        .where(users.c.id == user_id)
        .values(
            role="admin",
            password_hash=password_hash,
            must_change_password=False,
            disabled_at=None,
            failed_sign_ins=0,
            locked_until=None,
            updated_at=func.now(),
        )
    )


async def delete_user(conn: AsyncConnection, user_id: str) -> None:
    """Everything the user owns goes with them (the foreign keys cascade)."""
    await conn.execute(delete(users).where(users.c.id == user_id))


async def browsers_of(conn: AsyncConnection, user_id: str) -> list[Row]:
    """The cloud browser logins of the user's agents, which Node removes at the provider."""
    result = await conn.execute(
        select(
            agent_browsers.c.agent_id,
            agent_browsers.c.context_id,
            agent_browsers.c.session_id,
        )
        .where(agent_browsers.c.user_id == user_id)
        .order_by(agent_browsers.c.agent_id)
    )
    return list(result.all())

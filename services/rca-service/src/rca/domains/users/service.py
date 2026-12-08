"""Managing accounts: the rules for who may change whom, and the two-step delete.

Every change that could take away an admin runs in one transaction that holds a lock on all
active admins, so two admins demoting each other can't both pass the "last admin" check."""

import asyncio
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import Row
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from rca.core.auth import Principal
from rca.core.errors import Conflict, DomainError, NotFound, Validation
from rca.core.permissions import Role
from rca.core.security import hash_password, password_problem
from rca.domains.auth import repository as auth_repository
from rca.domains.auth.service import normalize_email
from rca.domains.users import repository
from rca.domains.users.schemas import BrowserRef, CreateUserIn, UserAdminOut, UserCleanup

UserChange = Literal["demote", "disable", "delete", "promote", "enable", "reset-password"]

MISSING_USER = "That user no longer exists."
EMAIL_TAKEN = "An account with this email already exists."
NOT_DISABLED = "Disable the account first."
LAST_ADMIN = "There must be at least one active admin."
OWN_ACCOUNT = {
    "demote": "You can't remove your own admin access.",
    "disable": "You can't disable your own account.",
    "delete": "You can't delete your own account.",
}


@dataclass(frozen=True)
class Target:
    id: str
    role: str
    disabled: bool


def check_user_change(
    actor_id: str, target: Target, change: UserChange, active_admins: int
) -> str | None:
    """The message that refuses the change, or None when it is allowed."""
    if change not in OWN_ACCOUNT:
        return None
    if actor_id == target.id:
        return OWN_ACCOUNT[change]
    if target.role == "admin" and not target.disabled and active_admins <= 1:
        return LAST_ADMIN
    return None


async def _hashed(password: str) -> str:
    """scrypt is deliberately slow: keep it off the event loop."""
    if (problem := password_problem(password)) is not None:
        raise Validation(problem, code="weak_password")
    return await asyncio.to_thread(hash_password, password)


def _admin_out(row: Row) -> UserAdminOut:
    return UserAdminOut(
        id=row.id,
        name=row.name,
        email=row.email,
        role=row.role,
        disabled=row.disabled_at is not None,
        must_change_password=row.must_change_password,
        created_at=row.created_at,
        last_sign_in_at=row.last_sign_in_at,
    )


async def list_users(engine: AsyncEngine) -> list[UserAdminOut]:
    async with engine.connect() as conn:
        return [_admin_out(row) for row in await repository.list_users(conn)]


async def _create(
    engine: AsyncEngine,
    *,
    name: str,
    email: str,
    role: Role,
    password: str,
    must_change_password: bool,
) -> UserAdminOut:
    name = name.strip()
    email = normalize_email(email)
    if not name:
        raise Validation("Enter a name.", code="name_required")
    if "@" not in email:
        raise Validation("Enter a valid email address.", code="invalid_email")
    password_hash = await _hashed(password)
    async with engine.begin() as conn:
        row = await repository.insert_user(
            conn,
            name=name,
            email=email,
            role=role,
            password_hash=password_hash,
            must_change_password=must_change_password,
        )
    if row is None:
        raise Conflict(EMAIL_TAKEN, code="email_taken")
    return _admin_out(row)


async def create_user(engine: AsyncEngine, body: CreateUserIn) -> UserAdminOut:
    return await _create(
        engine,
        name=body.name,
        email=body.email,
        role=body.role,
        password=body.password,
        must_change_password=True,
    )


async def create_admin(
    engine: AsyncEngine, *, name: str, email: str, password: str
) -> UserAdminOut:
    """For the command line: an admin who doesn't have to change the password they were given."""
    return await _create(
        engine,
        name=name,
        email=email,
        role="admin",
        password=password,
        must_change_password=False,
    )


async def email_exists(engine: AsyncEngine, email: str) -> bool:
    async with engine.connect() as conn:
        return await auth_repository.find_user_by_email(conn, normalize_email(email)) is not None


async def promote_to_admin(engine: AsyncEngine, *, email: str, password: str) -> None:
    """An existing account becomes an enabled admin with this password, signed out everywhere."""
    password_hash = await _hashed(password)
    async with engine.begin() as conn:
        user = await auth_repository.find_user_by_email(conn, normalize_email(email))
        if user is None:
            raise NotFound(MISSING_USER)
        await repository.promote_to_admin(conn, user.id, password_hash)
        await auth_repository.revoke_sessions(conn, user.id)


async def _lock_target(conn: AsyncConnection, user_id: str) -> tuple[Target, int]:
    """Locks the active admins, then the user; returns the user and how many admins there are."""
    admins = await repository.lock_active_admin_ids(conn)
    row = await repository.find_user(conn, user_id)
    if row is None:
        raise NotFound(MISSING_USER)
    return Target(row.id, row.role, row.disabled_at is not None), len(admins)


def _allow(actor: Principal, target: Target, change: UserChange, active_admins: int) -> None:
    refusal = check_user_change(actor.sub, target, change, active_admins)
    if refusal is not None:
        code = "last_admin" if refusal == LAST_ADMIN else "self_change"
        raise DomainError(refusal, code=code)


async def reset_password(engine: AsyncEngine, user_id: str, password: str) -> None:
    password_hash = await _hashed(password)
    async with engine.begin() as conn:
        if await repository.find_user(conn, user_id) is None:
            raise NotFound(MISSING_USER)
        await auth_repository.set_password(
            conn, user_id, password_hash, must_change=True, clear_lockout=True
        )
        await auth_repository.revoke_sessions(conn, user_id)


async def set_role(engine: AsyncEngine, actor: Principal, user_id: str, role: Role) -> None:
    async with engine.begin() as conn:
        target, admins = await _lock_target(conn, user_id)
        _allow(actor, target, "promote" if role == "admin" else "demote", admins)
        if target.role == role:
            return
        await repository.set_role(conn, target.id, role)
        await auth_repository.revoke_sessions(conn, target.id)


async def disable(
    engine: AsyncEngine, actor: Principal, user_id: str, intent: Literal["disable", "delete"]
) -> UserCleanup:
    """Stops the account. With intent `delete` it also returns the cloud browsers Node has to
    remove before `delete` is called."""
    async with engine.begin() as conn:
        target, admins = await _lock_target(conn, user_id)
        _allow(actor, target, intent, admins)
        await repository.set_disabled(conn, target.id, True)
        await auth_repository.revoke_sessions(conn, target.id)
        rows = await repository.browsers_of(conn, target.id) if intent == "delete" else []
    return UserCleanup(
        browsers=[
            BrowserRef(agent_id=str(r.agent_id), context_id=r.context_id, session_id=r.session_id)
            for r in rows
        ]
    )


async def enable(engine: AsyncEngine, actor: Principal, user_id: str) -> None:
    async with engine.begin() as conn:
        target, admins = await _lock_target(conn, user_id)
        _allow(actor, target, "enable", admins)
        await repository.set_disabled(conn, target.id, False)


async def delete(engine: AsyncEngine, actor: Principal, user_id: str) -> None:
    async with engine.begin() as conn:
        target, admins = await _lock_target(conn, user_id)
        _allow(actor, target, "delete", admins)
        if not target.disabled:
            raise Conflict(NOT_DISABLED, code="not_disabled")
        await repository.delete_user(conn, target.id)

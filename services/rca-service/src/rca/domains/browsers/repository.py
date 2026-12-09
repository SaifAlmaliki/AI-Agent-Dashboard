"""All SQL of the browsers domain. Every query takes the owner's id.

The lease is the row's `session_id`: set while a session is open or starting. Every change to it
is one statement that checks what it expects to find, so of two callers only one gets through.
Times come from the database clock (`now()`), the one clock every caller shares.
"""

from datetime import timedelta
from uuid import UUID

from sqlalchemy import Row, and_, any_, delete, func, literal, literal_column, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from rca.db.app_tables import agent_browsers, agents

# `session_id` while a session is being created, and how long that may take
STARTING = "starting"
STARTING_LEASE = timedelta(seconds=60)

_OF = agent_browsers.c


def _mine(user_id: str, agent_id: UUID):
    return and_(_OF.agent_id == agent_id, _OF.user_id == user_id)


async def find_state(conn: AsyncConnection, user_id: str, agent_id: UUID) -> Row | None:
    """The browser of the user's agent: None when the user has no such agent, a row with
    `context_id` None when the agent has no browser yet. One cheap read, which the sign-in
    dialog repeats every two seconds."""
    is_open = and_(
        _OF.session_id.is_not(None), _OF.session_id != STARTING, _OF.lease_expires_at > func.now()
    )
    result = await conn.execute(
        select(
            _OF.context_id,
            func.coalesce(_OF.signed_in_hosts, literal_column("'{}'::text[]")).label(
                "signed_in_hosts"
            ),
            _OF.session_id,
            _OF.session_kind,
            _OF.live_view_url,
            _OF.current_url,
            _OF.lease_expires_at,
            _OF.last_session_ended_at,
            func.coalesce(is_open, False).label("open"),
        )
        .select_from(agents.outerjoin(agent_browsers, _OF.agent_id == agents.c.id))
        .where(agents.c.id == agent_id, agents.c.user_id == user_id)
    )
    return result.first()


async def insert_browser(
    conn: AsyncConnection, user_id: str, agent_id: UUID, context_id: str
) -> bool:
    """False when the agent already had a browser."""
    result = await conn.execute(
        insert(agent_browsers)
        .values(agent_id=agent_id, user_id=user_id, context_id=context_id)
        .on_conflict_do_nothing()
        .returning(_OF.agent_id)
    )
    return result.first() is not None


async def lease(
    conn: AsyncConnection, user_id: str, agent_id: UUID, kind: str, held: str | None
) -> bool:
    """Takes the browser if its session is still `held` (None: no session). False when it moved."""
    result = await conn.execute(
        update(agent_browsers)
        .where(
            _mine(user_id, agent_id),
            _OF.session_id.is_(None) if held is None else _OF.session_id == held,
        )
        .values(
            session_id=STARTING,
            session_kind=kind,
            live_view_url=None,
            current_url=None,
            lease_expires_at=func.now() + STARTING_LEASE,
        )
        .returning(_OF.agent_id)
    )
    return result.first() is not None


async def confirm_lease(
    conn: AsyncConnection,
    user_id: str,
    agent_id: UUID,
    *,
    session_id: str,
    live_view_url: str,
    timeout_seconds: int,
) -> bool:
    """Puts the created session in the place of `starting`. False, and nothing changes, when
    the lease moved on (it ran out and another run took the browser)."""
    result = await conn.execute(
        update(agent_browsers)
        .where(_mine(user_id, agent_id), _OF.session_id == STARTING)
        .values(
            session_id=session_id,
            live_view_url=live_view_url,
            lease_expires_at=func.now() + timedelta(seconds=timeout_seconds),
        )
        .returning(_OF.agent_id)
    )
    return result.first() is not None


async def abort_lease(conn: AsyncConnection, user_id: str, agent_id: UUID) -> None:
    """Gives the browser back after a session failed to start."""
    await conn.execute(
        update(agent_browsers)
        .where(_mine(user_id, agent_id), _OF.session_id == STARTING)
        .values(session_id=None, session_kind=None, lease_expires_at=None)
    )


async def release_lease(
    conn: AsyncConnection, user_id: str, agent_id: UUID, session_id: str
) -> None:
    """Ends that session's lease; a session that is no longer the row's is left alone."""
    await conn.execute(
        update(agent_browsers)
        .where(_mine(user_id, agent_id), _OF.session_id == session_id)
        .values(
            session_id=None,
            session_kind=None,
            live_view_url=None,
            current_url=None,
            lease_expires_at=None,
            last_session_ended_at=func.now(),
        )
    )


async def set_current_url(
    conn: AsyncConnection, user_id: str, agent_id: UUID, session_id: str, url: str
) -> None:
    await conn.execute(
        update(agent_browsers)
        .where(_mine(user_id, agent_id), _OF.session_id == session_id)
        .values(current_url=url)
    )


async def add_signed_in_host(
    conn: AsyncConnection, user_id: str, agent_id: UUID, host: str
) -> None:
    """Appends the host unless the row has it. One statement: two at once can't both append."""
    await conn.execute(
        update(agent_browsers)
        .where(_mine(user_id, agent_id), ~(literal(host) == any_(_OF.signed_in_hosts)))
        .values(signed_in_hosts=func.array_append(_OF.signed_in_hosts, host))
    )


async def delete_idle_browser(conn: AsyncConnection, user_id: str, agent_id: UUID) -> str | None:
    """Removes the row when no session holds it (none, or its lease ran out) and returns its
    context. None when the row is held, or missing."""
    result = await conn.execute(
        delete(agent_browsers)
        .where(
            _mine(user_id, agent_id),
            _OF.session_id.is_(None) | (_OF.lease_expires_at < func.now()),
        )
        .returning(_OF.context_id)
    )
    return result.scalar_one_or_none()

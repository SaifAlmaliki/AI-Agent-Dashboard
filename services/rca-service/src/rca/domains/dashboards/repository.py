"""All SQL of the dashboards domain. Every query takes the owner's id."""

from uuid import UUID

from sqlalchemy import Row, func, null, select, update
from sqlalchemy.ext.asyncio import AsyncConnection

from rca.db.app_tables import dashboards

_COLUMNS = (
    dashboards.c.id,
    dashboards.c.name,
    dashboards.c.icon,
    dashboards.c.color,
    dashboards.c.template,
    dashboards.c.appearance,
    dashboards.c.created_at,
    dashboards.c.updated_at,
)


async def list_dashboards(conn: AsyncConnection, user_id: str) -> list[Row]:
    """Oldest first."""
    result = await conn.execute(
        select(*_COLUMNS)
        .where(dashboards.c.user_id == user_id)
        .order_by(dashboards.c.created_at, dashboards.c.id)
    )
    return list(result.all())


async def dashboard_exists(conn: AsyncConnection, user_id: str, dashboard_id: UUID) -> bool:
    result = await conn.execute(
        select(dashboards.c.id).where(
            dashboards.c.id == dashboard_id, dashboards.c.user_id == user_id
        )
    )
    return result.first() is not None


async def insert_dashboard(
    conn: AsyncConnection, user_id: str, *, name: str, icon: str, color: str, template: str
) -> Row:
    result = await conn.execute(
        dashboards.insert()
        .values(user_id=user_id, name=name, icon=icon, color=color, template=template)
        .returning(*_COLUMNS)
    )
    return result.one()


async def set_appearance(
    conn: AsyncConnection, user_id: str, dashboard_id: UUID, appearance: dict | None
) -> bool:
    """False when the user has no such dashboard. None is SQL NULL, the default look."""
    result = await conn.execute(
        update(dashboards)
        .where(dashboards.c.id == dashboard_id, dashboards.c.user_id == user_id)
        .values(
            appearance=null() if appearance is None else appearance,
            updated_at=func.now(),
        )
        .returning(dashboards.c.id)
    )
    return result.first() is not None

"""A user's dashboards: validating a new one and saving how it looks."""

from pydantic import ValidationError
from sqlalchemy import Row
from sqlalchemy.ext.asyncio import AsyncEngine

from rca.core.errors import NotFound, Validation
from rca.core.ids import parse_uuid
from rca.domains.dashboards import repository
from rca.domains.dashboards.schemas import (
    DASHBOARD_NAME_MAX,
    CreateDashboardIn,
    DashboardAppearance,
    DashboardOut,
)

NAME_REQUIRED = "Please give your dashboard a name."
NAME_TOO_LONG = f"Name must be {DASHBOARD_NAME_MAX} characters or fewer."
MISSING_DASHBOARD = "This dashboard no longer exists."


def _read_appearance(raw: object) -> DashboardAppearance | None:
    """What a row holds, read leniently like the page always did: a missing field is filled in,
    and a value that no longer validates reads as the default look (None)."""
    if raw is None:
        return None
    try:
        return DashboardAppearance.model_validate(raw)
    except ValidationError:
        return None


def _out(row: Row) -> DashboardOut:
    return DashboardOut(
        id=row.id,
        name=row.name,
        icon=row.icon,
        color=row.color,
        template=row.template,
        appearance=_read_appearance(row.appearance),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def list_dashboards(engine: AsyncEngine, user_id: str) -> list[DashboardOut]:
    async with engine.connect() as conn:
        return [_out(row) for row in await repository.list_dashboards(conn, user_id)]


async def create_dashboard(
    engine: AsyncEngine, user_id: str, body: CreateDashboardIn
) -> DashboardOut:
    name = body.name.strip()
    if not name:
        raise Validation(NAME_REQUIRED, code="name_required")
    if len(name) > DASHBOARD_NAME_MAX:
        raise Validation(NAME_TOO_LONG, code="name_too_long")
    async with engine.begin() as conn:
        row = await repository.insert_dashboard(
            conn, user_id, name=name, icon=body.icon, color=body.color, template=body.template
        )
    return _out(row)


async def set_appearance(
    engine: AsyncEngine, user_id: str, dashboard_id: str, appearance: DashboardAppearance | None
) -> None:
    """Stores the appearance with every default filled in, as the zod-parsed object always was."""
    found = parse_uuid(dashboard_id)
    if found is None:
        raise NotFound(MISSING_DASHBOARD)
    stored = None if appearance is None else appearance.model_dump(mode="json", by_alias=True)
    async with engine.begin() as conn:
        if not await repository.set_appearance(conn, user_id, found, stored):
            raise NotFound(MISSING_DASHBOARD)

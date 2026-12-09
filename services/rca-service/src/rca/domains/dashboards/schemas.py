from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, StrictBool

from rca.core.app_model import AppModel
from rca.core.appearance import Background, ThemeBackground
from rca.core.keys import Key

DASHBOARD_NAME_MAX = 40
# The form limit is checked on the trimmed name by the service (with today's message); the
# schema only bounds the raw text so a huge body is refused before any work
NAME_HARD_MAX = 1000


class DashboardAppearance(AppModel):
    """The user's background and grid settings; mirrors `dashboardAppearanceSchema` in
    lib/widgets/appearance.ts field for field, defaults included."""

    background: Background = ThemeBackground(kind="theme")
    pattern: Literal["none", "dots", "grid"] = "none"
    compact: StrictBool = True


class DashboardOut(AppModel):
    id: UUID
    name: str
    icon: str
    color: str
    template: str
    appearance: DashboardAppearance | None
    created_at: datetime
    updated_at: datetime


class CreateDashboardIn(AppModel):
    # the published limit is the form's; see NAME_HARD_MAX
    name: str = Field(max_length=NAME_HARD_MAX, json_schema_extra={"maxLength": DASHBOARD_NAME_MAX})
    icon: Key
    color: Key
    template: Key


class SetAppearanceIn(AppModel):
    """`appearance: null` goes back to the default look."""

    appearance: DashboardAppearance | None

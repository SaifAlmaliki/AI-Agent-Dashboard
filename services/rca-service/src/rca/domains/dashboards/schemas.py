from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field, StrictBool, StrictInt, field_validator

from rca.core.app_model import AppModel

DASHBOARD_NAME_MAX = 40
# icon, color and template are keys of the display lists in lib/dashboard-options.ts; the API
# only keeps them to a safe shape
KEY_PATTERN = r"^[a-z0-9-]{1,40}$"
Key = Annotated[str, Field(pattern=KEY_PATTERN)]
Hex = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
IMAGE_URL_MAX = 2048
IMAGE_DIM_MAX = 85
MAX_ANGLE = 360


class ThemeBackground(AppModel):
    """The app's plain background."""

    kind: Literal["theme"]


class SolidBackground(AppModel):
    kind: Literal["solid"]
    color: Hex


class GradientBackground(AppModel):
    kind: Literal["gradient"]
    from_: Hex = Field(alias="from")
    to: Hex
    angle: StrictInt = Field(ge=0, le=MAX_ANGLE)


class ImageBackground(AppModel):
    """`dim` darkens the picture, in percent, so text on it stays readable."""

    kind: Literal["image"]
    url: str = Field(max_length=IMAGE_URL_MAX)
    dim: StrictInt = Field(ge=0, le=IMAGE_DIM_MAX)

    @field_validator("url")
    @classmethod
    def _https_only(cls, value: str) -> str:
        """Only https images, so a page served over https never loads mixed content."""
        try:
            parts = urlsplit(value)
        except ValueError:
            parts = None
        if parts is None or parts.scheme != "https" or not parts.hostname:
            raise ValueError("an image link must be https")
        return value


Background = Annotated[
    ThemeBackground | SolidBackground | GradientBackground | ImageBackground,
    Field(discriminator="kind"),
]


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
    # the limit is checked on the trimmed name by the service (with today's message), so the
    # schema only publishes it for the form
    name: str = Field(json_schema_extra={"maxLength": DASHBOARD_NAME_MAX})
    icon: Key
    color: Key
    template: Key


class SetAppearanceIn(AppModel):
    """`appearance: null` goes back to the default look."""

    appearance: DashboardAppearance | None

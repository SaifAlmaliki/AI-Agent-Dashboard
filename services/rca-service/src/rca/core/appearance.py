"""The background a dashboard (and, later, a widget) can have; mirrors `backgroundSchema` in
lib/widgets/appearance.ts field for field."""

from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, StrictInt, field_validator

from rca.core.app_model import AppModel

Hex = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
IMAGE_URL_MAX = 2048
IMAGE_DIM_MAX = 85
MAX_ANGLE = 360


class ThemeBackground(AppModel):
    """The widget's theme, or the app's plain background on a dashboard."""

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

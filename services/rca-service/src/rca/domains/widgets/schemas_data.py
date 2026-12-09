"""The JSON a widget stores: its data, its design and the user's restyling. They mirror `WidgetData`
and `WidgetDesign` in lib/widgets/spec.ts and `widgetAppearanceSchema` in lib/widgets/appearance.ts.
The widget cards of a conversation hold the same data and designs, so those models are shared with
`messages.schemas_cards`.

A design and its data are stored as the app wrote them and read back unchanged: the routes that
return them use `response_model_exclude_unset`, so a field the stored JSON doesn't have (an
`illustration` on an older design, `goals` before they existed) stays missing instead of gaining
a `null`. The keys of themes, icons, forms and styles are checked by the web app's lists; here
they only have to be text."""

from typing import Annotated, Literal, Self

from pydantic import Field, StrictBool, StrictInt, ValidationError

from rca.core.app_model import AppModel, Stored
from rca.core.appearance import Background, Hex, ThemeBackground

Number = int | float


def stored_json(model: Stored) -> dict:
    """What a data or design is saved as: the JSON the web app sent, with no field it left out
    gaining a null."""
    return model.model_dump(mode="json", by_alias=True, exclude_unset=True)


class WidgetFigure(Stored):
    label: str
    value: str
    delta: str | None
    direction: str | None
    sentiment: str | None
    icon: str | None = None


class WidgetItem(Stored):
    """Everything after `icon` is missing on items saved before it existed."""

    title: str
    subtitle: str | None
    meta: str | None
    url: str | None
    icon: str | None
    value: str | None = None
    delta: str | None = None
    direction: str | None = None
    sentiment: str | None = None
    status: str | None = None
    done: bool | None = None
    trend: list[Number] | None = None
    logo: str | None = None


class SeriesPoint(Stored):
    label: str
    value: Number


class WidgetSeries(Stored):
    label: str
    points: list[SeriesPoint]


class WidgetPart(Stored):
    label: str
    value: Number
    display: str | None


class WidgetProgress(Stored):
    label: str
    value: Number
    max: Number
    caption: str | None


class WidgetGoal(Stored):
    label: str
    value: Number
    max: Number
    display: str | None
    icon: str | None


class WidgetData(Stored):
    headline: WidgetFigure | None
    stats: list[WidgetFigure]
    series: WidgetSeries | None
    items: list[WidgetItem]
    parts: list[WidgetPart]
    progress: WidgetProgress | None
    goals: list[WidgetGoal] | None = None
    note: str | None


class WidgetDesign(Stored):
    """`form`, `style` and `illustration` are missing on designs saved before they existed, which
    may also still hold `layouts` and `medium` (kept as extra fields)."""

    name: str
    form: str | None = None
    style: str | None = None
    theme: str
    icon: str
    illustration: str | None = None
    logo: str | None
    pattern: str


class WidgetAppearance(AppModel):
    """How the user restyled a widget. Each field has a default, so a saved appearance missing a
    newer field still reads, and a partial one fills in."""

    background: Background = ThemeBackground(kind="theme")
    text_color: Hex | None = None
    radius: Annotated[StrictInt, Field(ge=0, le=32)] = 16
    shadow: Literal["theme", "none", "soft", "medium", "large", "floating"] = "theme"
    border_width: Annotated[StrictInt, Field(ge=0, le=4)] | None = None
    border_color: Hex | None = None
    padding: Annotated[StrictInt, Field(ge=4, le=28)] = 12
    header_align: Literal["start", "center", "end"] = "start"
    font_scale: Annotated[float, Field(strict=True, ge=0.8, le=1.4)] = 1
    font_family: Literal["sans", "serif", "mono"] = "sans"
    title_weight: Literal["medium", "semibold", "bold", "extrabold"] = "semibold"
    title_italic: StrictBool = False
    title_uppercase: StrictBool = False
    show_title: StrictBool = True
    show_icon: StrictBool = True
    show_updated: StrictBool = True

    @classmethod
    def read(cls, raw: object) -> Self:
        """What a saved column holds, read leniently: anything that no longer validates is the
        default look. Every field is filled in and marked as set, as `readWidgetAppearance` does."""
        try:
            parsed = cls.model_validate(raw or {})
        except ValidationError:
            parsed = cls()
        return cls.model_validate(parsed.model_dump())

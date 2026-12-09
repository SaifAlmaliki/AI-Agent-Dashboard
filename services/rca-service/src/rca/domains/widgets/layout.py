"""Where a widget sits on its dashboard, in grid cells: the part of lib/widgets/layout.ts that
decides what is stored. The TS keeps `sizeForBox` for drawing while a widget is dragged; the shared
vectors `layout_vectors.json` keep the two equal."""

from typing import Annotated, Literal

from pydantic import Field, StrictInt, ValidationError

from rca.core.app_model import AppModel

GRID_COLS = 12
MIN_W = 2
MIN_H = 2
MAX_H = 8
MAX_Y = 10_000

WidgetSize = Literal["small", "medium", "large"]


class WidgetBox(AppModel):
    """Mirrors `boxSchema` in lib/widgets/layout.ts."""

    x: Annotated[StrictInt, Field(ge=0, le=GRID_COLS - MIN_W)]
    y: Annotated[StrictInt, Field(ge=0, le=MAX_Y)]
    w: Annotated[StrictInt, Field(ge=MIN_W, le=GRID_COLS)]
    h: Annotated[StrictInt, Field(ge=MIN_H, le=MAX_H)]


def size_for_box(w: int, h: int) -> WidgetSize:
    """Which of the three designs a box draws: wide enough for Medium, big both ways for Large."""
    if w >= 4 and h >= 4:
        return "large"
    if w >= 3:
        return "medium"
    return "small"


def clamp_box(box: WidgetBox) -> WidgetBox:
    """The box moved left until it fits the columns."""
    return WidgetBox(x=min(box.x, GRID_COLS - box.w), y=box.y, w=box.w, h=box.h)


def read_box(raw: object) -> WidgetBox | None:
    """What a `layout` column holds, read leniently: None when it isn't a box."""
    try:
        return clamp_box(WidgetBox.model_validate(raw))
    except ValidationError:
        return None

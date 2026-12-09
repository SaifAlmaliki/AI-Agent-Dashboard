from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, StrictBool, model_validator

from rca.core.app_model import AppModel
from rca.domains.schedules.schemas import ScheduleRule
from rca.domains.widgets.layout import WidgetBox, WidgetSize
from rca.domains.widgets.schemas_data import WidgetAppearance, WidgetData, WidgetDesign

MAX_LAYOUT_ITEMS = 200

WidgetStatus = Literal["proposed", "active", "applied"]


class WidgetRecord(AppModel):
    """A widget as the browser gets it: `WidgetRecord` in lib/widgets/spec.ts, plus when it next
    updates. `schedule` is None for a snapshot that never updates."""

    id: UUID
    agent_id: UUID
    title: str
    subtitle: str | None
    design: WidgetDesign
    data: WidgetData
    size: WidgetSize
    layout: WidgetBox | None
    appearance: WidgetAppearance
    locked: bool
    schedule: ScheduleRule | None
    schedule_enabled: bool
    timezone: str
    data_updated_at: datetime
    sync_error: str | None
    refreshing: bool
    next_run_at: datetime | None


class WidgetDetail(AppModel):
    """Every column of the owner's (or the run's) widget, whatever its status: what the agent's
    tools read. `design` is None until a proposal is picked."""

    id: UUID
    agent_id: UUID
    dashboard_id: UUID | None
    status: WidgetStatus
    edits_widget_id: UUID | None
    edit_fields: list[str] | None
    title: str
    subtitle: str | None
    data: WidgetData
    proposed_designs: list[WidgetDesign]
    chosen_design: int | None
    design: WidgetDesign | None
    size: WidgetSize
    layout: WidgetBox | None
    appearance: WidgetAppearance
    locked: bool
    schedule: ScheduleRule | None
    schedule_enabled: bool
    refresh_brief: str | None
    timezone: str
    private_brief: bool
    private_data: bool
    data_updated_at: datetime
    last_run_at: datetime | None
    sync_error: str | None
    created_at: datetime


class PatchWidgetIn(AppModel):
    """What to change; `appearance: null` goes back to the design as picked. At least one field."""

    size: WidgetSize | None = None
    appearance: WidgetAppearance | None = None
    locked: StrictBool | None = None

    @model_validator(mode="after")
    def _something_to_change(self) -> Self:
        sent = self.model_fields_set
        if not sent & {"size", "appearance", "locked"}:
            raise ValueError("send at least one of size, appearance and locked")
        if (self.size is None and "size" in sent) or (self.locked is None and "locked" in sent):
            raise ValueError("size and locked can't be null")
        return self


class DuplicateWidgetIn(AppModel):
    """Where the copy goes; no `layout` lets the grid place it."""

    layout: WidgetBox | None = None


class LayoutItem(AppModel):
    id: UUID
    box: WidgetBox


class SaveLayoutIn(AppModel):
    items: Annotated[list[LayoutItem], Field(max_length=MAX_LAYOUT_ITEMS)]

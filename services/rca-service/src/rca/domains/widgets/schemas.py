from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, StrictBool, StrictInt, model_validator

from rca.core.app_model import AppModel
from rca.domains.schedules.schemas import ScheduleRule
from rca.domains.widgets.layout import WidgetBox, WidgetSize
from rca.domains.widgets.schemas_data import WidgetAppearance, WidgetData, WidgetDesign

MAX_LAYOUT_ITEMS = 200
MAX_TIMEZONE_LENGTH = 64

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


WidgetEditField = Literal["title", "subtitle", "data", "design", "schedule"]
# The most designs a card offers at once (MAX_PROPOSED_DESIGNS in lib/widgets/spec.ts)
MAX_PROPOSED_DESIGNS = 4


class EditTarget(AppModel):
    """The widget a proposal changes, and which of its parts."""

    widget_id: UUID
    fields: Annotated[list[WidgetEditField], Field(min_length=1, max_length=5)]


class ProposeWidgetIn(AppModel):
    """Designs waiting for the user's pick. With `edit`, picking one changes that widget instead
    of adding a new one."""

    title: str
    subtitle: str | None
    data: WidgetData
    designs: Annotated[list[WidgetDesign], Field(min_length=1, max_length=MAX_PROPOSED_DESIGNS)]
    schedule: ScheduleRule | None
    refresh_brief: str | None
    timezone: Annotated[str, Field(max_length=MAX_TIMEZONE_LENGTH)]
    is_private: StrictBool
    edit: EditTarget | None = None


class ProposalCreated(AppModel):
    id: UUID


class SelectDesignIn(AppModel):
    """The pick. `resolvedDesign` is the picked design with its form settled for the data it will
    show (display logic that stays in the web app). `dashboardId` is where a new widget goes."""

    design: Annotated[StrictInt, Field(ge=0, lt=MAX_PROPOSED_DESIGNS)]
    resolved_design: WidgetDesign
    dashboard_id: UUID | None = None


class SelectedWidget(AppModel):
    kind: Literal["added", "edited"]
    widget: WidgetRecord


class WriteDataIn(AppModel):
    """New values from an update run or the chat. `appendSeries` adds `data.series.points` to the
    chart's history instead of replacing it."""

    data: WidgetData
    is_private: StrictBool
    append_series: StrictBool


class PatchScheduleIn(AppModel):
    rule: ScheduleRule | None = None
    timezone: Annotated[str, Field(max_length=MAX_TIMEZONE_LENGTH)] | None = None
    enabled: StrictBool | None = None


class ScheduleChanged(AppModel):
    widget: WidgetRecord
    moved: bool
    enabled_changed: bool


class RefreshQueued(AppModel):
    queued: bool


class LayoutItem(AppModel):
    id: UUID
    box: WidgetBox


class SaveLayoutIn(AppModel):
    items: Annotated[list[LayoutItem], Field(max_length=MAX_LAYOUT_ITEMS)]

from datetime import datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from rca.core.app_model import AppModel
from rca.domains.agents.schemas import AgentOut

# The limits the background-task tool already cuts the model's text to
TITLE_MAX = 120
PROMPT_MAX = 20_000
DEFAULT_LIST_SIZE = 10
MAX_LIST_SIZE = 50

TaskSource = Literal["chat", "widget", "schedule"]


class TaskSummary(AppModel):
    """What the browser sees of a task. Leaves out the prompt, which it doesn't need."""

    id: UUID
    title: str
    status: Literal["queued", "running", "succeeded", "failed"]
    result: str | None
    error: str | None
    created_at: datetime


class StartTaskIn(AppModel):
    title: Annotated[str, Field(max_length=TITLE_MAX)]
    prompt: Annotated[str, Field(max_length=PROMPT_MAX)]


class TaskRef(AppModel):
    id: UUID
    agent_id: UUID
    user_id: str
    title: str
    prompt: str
    source: TaskSource
    widget_id: UUID | None
    schedule_id: UUID | None


class WidgetForRun(AppModel):
    """What an update run reads of its widget. `design` and `data` are the stored JSON as it is."""

    id: UUID
    agent_id: UUID
    title: str
    design: dict[str, Any] | None
    data: dict[str, Any]
    refresh_brief: str | None
    private_data: bool
    private_brief: bool


class ScheduleForRun(AppModel):
    """What a scheduled run reads of its schedule. `permissions` is the stored JSON as it is."""

    id: UUID
    agent_id: UUID
    title: str
    brief: str
    use_browser: bool
    timezone: str
    private_brief: bool
    permissions: dict[str, Any]
    widget_id: UUID | None


class TaskForRun(AppModel):
    """The claimed task with everything its run needs, so the run makes no further reads."""

    task: TaskRef
    agent: AgentOut
    widget: WidgetForRun | None
    schedule: ScheduleForRun | None


class ActionField(AppModel):
    label: str
    value: str


class ActionTaken(AppModel):
    """Something a scheduled run sent or changed. `ok` is null if the connection dropped."""

    app: str
    action: str
    fields: list[ActionField]
    ok: bool | None
    error: str | None


class FinishIn(AppModel):
    """How a run ended: exactly one of `result` and a non-empty `error`."""

    result: str | None = None
    error: Annotated[str | None, Field(min_length=1)] = None
    used_browser: bool
    touched_private_data: bool
    actions_taken: list[ActionTaken]

    @model_validator(mode="after")
    def _one_outcome(self) -> Self:
        if (self.result is None) == (self.error is None):
            raise ValueError("send exactly one of result and error")
        return self

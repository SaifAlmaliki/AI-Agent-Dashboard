from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Field, StrictBool, StrictInt, StringConstraints

from rca.core.app_model import AppModel
from rca.domains.messages.schemas_cards import SchedulePermissions as StoredPermissions

MAX_TIMES_PER_DAY = 4
# Every month has these days, so a monthly run never silently skips one
MAX_DAY_OF_MONTH = 28

# [0-9], not \d: the regex engine's \d also matches other scripts' digits, zod's does not
Clock = Annotated[str, StringConstraints(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
CalendarDate = Annotated[
    str, StringConstraints(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$")
]


class Once(AppModel):
    """Mirrors `scheduleRuleSchema` in lib/schedules/rule.ts, which is what's stored in `rule`."""

    kind: Literal["once"]
    date: CalendarDate
    time: Clock


class Interval(AppModel):
    kind: Literal["interval"]
    minutes: Literal[15, 30, 60, 120, 360, 720]


class Daily(AppModel):
    kind: Literal["daily"]
    times: Annotated[list[Clock], Field(min_length=1, max_length=MAX_TIMES_PER_DAY)]


class Weekly(AppModel):
    kind: Literal["weekly"]
    days: Annotated[
        list[Annotated[StrictInt, Field(ge=0, le=6)]], Field(min_length=1, max_length=7)
    ]
    time: Clock


class Monthly(AppModel):
    kind: Literal["monthly"]
    day: Annotated[StrictInt, Field(ge=1, le=MAX_DAY_OF_MONTH)]
    time: Clock


ScheduleRule = Annotated[Once | Interval | Daily | Weekly | Monthly, Field(discriminator="kind")]


# ---- what a confirmed schedule may do without asking ----

MAX_ACTIONS = 5
MAX_FIXED_ARGUMENTS = 10
MAX_TIMEZONE_LENGTH = 64


class FixedValue(AppModel):
    """An argument the model can't choose, such as the channel: every run uses this value."""

    name: Annotated[str, StringConstraints(max_length=80)]
    value: Annotated[str, StringConstraints(max_length=500)]


class PermittedAction(AppModel):
    action: Annotated[str, StringConstraints(pattern=r"^[A-Z0-9_]+$", max_length=120)]
    fixed: Annotated[list[FixedValue], Field(max_length=MAX_FIXED_ARGUMENTS)]


class RunPermissions(AppModel):
    """What the form sends of what each run may do with nobody watching, held to today's limits.
    `browser` is one sentence on what it may submit in the browser. What comes back is read as it
    was saved (`StoredPermissions`, the lenient model of the chat cards), so a row saved before a
    limit existed stays visible and deletable."""

    actions: Annotated[list[PermittedAction], Field(max_length=MAX_ACTIONS)]
    browser: Annotated[str, StringConstraints(max_length=300)] | None


NO_PERMISSIONS = RunPermissions(actions=[], browser=None)

# ---- requests ----

Title = Annotated[str, StringConstraints(min_length=1, max_length=120)]
Brief = Annotated[str, StringConstraints(min_length=1, max_length=4_000)]
Timezone = Annotated[str, StringConstraints(max_length=MAX_TIMEZONE_LENGTH)]


class ProposeScheduleIn(AppModel):
    """A schedule for the user to confirm on a chat card. Nothing runs until they do."""

    title: Title
    brief: Brief
    rule: ScheduleRule
    timezone: Timezone
    use_browser: StrictBool
    is_private: StrictBool
    permissions: RunPermissions | None = None
    widget_id: UUID | None
    replaces_schedule_id: UUID | None


class ScheduleEdits(AppModel):
    """What the schedule form sends (`scheduleEditsSchema` in lib/schedules/input.ts). The privacy
    of the brief isn't in here, because the browser doesn't get to lower it. `permissions` only
    narrows what the agent offered."""

    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    brief: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4_000)]
    rule: ScheduleRule
    timezone: Timezone
    use_browser: StrictBool
    widget_id: UUID | None
    permissions: RunPermissions


class DeclineSchedule(AppModel):
    answer: Literal["decline"]


class ConfirmSchedule(AppModel):
    answer: Literal["confirm"]
    schedule: ScheduleEdits


AnswerIn = Annotated[DeclineSchedule | ConfirmSchedule, Field(discriminator="answer")]


class PauseIn(AppModel):
    """Pauses or resumes."""

    enabled: StrictBool


# the first that fits: a body with `enabled` is a pause or resume, whatever else it carries
PatchScheduleIn = Annotated[PauseIn | ScheduleEdits, Field(union_mode="left_to_right")]

# ---- responses ----

ScheduleStatus = Literal["proposed", "active", "declined", "finished"]


class ScheduleOut(AppModel):
    """A schedule as the chat, the tools and the panel read it, in any status."""

    id: UUID
    agent_id: UUID
    status: ScheduleStatus
    enabled: bool
    title: str
    brief: str
    rule: ScheduleRule
    timezone: str
    use_browser: bool
    private_brief: bool
    permissions: StoredPermissions
    widget_id: UUID | None
    replaces_schedule_id: UUID | None
    due_since: datetime
    created_at: datetime


class ConfirmScheduleOut(AppModel):
    schedule: ScheduleOut
    next_run_at: datetime | None


class DeclineScheduleOut(AppModel):
    declined: Literal[True]


class LastRun(AppModel):
    status: str
    at: datetime


class WidgetScheduleView(AppModel):
    """When a widget updates, for the panel: `WidgetScheduleView` in lib/schedules/rule.ts."""

    id: UUID
    title: str
    rule: ScheduleRule
    timezone: str
    enabled: bool
    next_run_at: datetime | None
    last_run: LastRun | None
    running: bool


class TaskScheduleView(WidgetScheduleView):
    brief: str
    use_browser: bool
    permissions: StoredPermissions
    widget_id: UUID | None
    widget_title: str | None
    finished: bool


class ScheduleRunView(AppModel):
    """One run in the history. `actions_taken` is stored as the run wrote it."""

    id: UUID
    title: str
    kind: Literal["widget", "task"]
    status: str
    result: str | None
    error: str | None
    created_at: datetime
    duration: str | None
    used_browser: bool
    actions_taken: list[dict[str, Any]]


class SchedulingView(AppModel):
    """What the panel's Scheduling section shows: `SchedulingView` in lib/schedules/rule.ts."""

    widgets: list[WidgetScheduleView]
    tasks: list[TaskScheduleView]
    runs: list[ScheduleRunView]
    has_more_runs: bool

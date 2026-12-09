"""The cards inside a conversation. These models mirror `ChatCard` in lib/agent-runtime/protocol.ts;
the key lists (themes, icons, forms) live in the web app and are only strings here."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, field_validator

from rca.core.app_model import AppModel

Number = int | float


class Stored(AppModel):
    """A payload kept as saved. Fields this API doesn't know (`cadence`, `layouts`, `medium` on
    cards saved before they were dropped) are kept and handed back unchanged."""

    model_config = ConfigDict(extra="allow")


class LabelValue(Stored):
    label: str
    value: str


class LoginRequest(Stored):
    url: str
    reason: str


class AppApproval(Stored):
    """`token` is sealed in the web app and goes only to the browser; `expiresAt` (ISO) says when
    an unanswered card stops being usable."""

    id: str
    app: str
    action: str
    slug: str
    reason: str
    fields: list[LabelValue]
    token: str
    expires_at: str

    @field_validator("expires_at")
    @classmethod
    def _is_a_moment(cls, value: str) -> str:
        if datetime.fromisoformat(value).tzinfo is None:
            raise ValueError("expiresAt needs a time zone")
        return value


class ApprovedOutcome(Stored):
    status: Literal["approved"]
    ok: bool | None
    message: str | None


class DeclinedOutcome(Stored):
    status: Literal["declined"]


class ExpiredOutcome(Stored):
    status: Literal["expired"]


ApprovalOutcome = Annotated[
    ApprovedOutcome | DeclinedOutcome | ExpiredOutcome, Field(discriminator="status")
]


class ListItem(Stored):
    title: str
    subtitle: str | None
    meta: str | None
    url: str | None
    ref: str | None


class ListBlock(Stored):
    kind: Literal["list"]
    items: list[ListItem]


class FieldsBlock(Stored):
    kind: Literal["fields"]
    fields: list[LabelValue]


class TableBlock(Stored):
    kind: Literal["table"]
    columns: list[str]
    rows: list[list[str]]


class TextBlock(Stored):
    kind: Literal["text"]
    text: str


ResultBlock = Annotated[
    ListBlock | FieldsBlock | TableBlock | TextBlock, Field(discriminator="kind")
]


class ResultCard(Stored):
    title: str
    summary: str | None
    app: str | None
    blocks: list[ResultBlock]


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


class OnceRule(Stored):
    kind: Literal["once"]
    date: str
    time: str


class IntervalRule(Stored):
    kind: Literal["interval"]
    minutes: int


class DailyRule(Stored):
    kind: Literal["daily"]
    times: list[str]


class WeeklyRule(Stored):
    kind: Literal["weekly"]
    days: list[int]
    time: str


class MonthlyRule(Stored):
    kind: Literal["monthly"]
    day: int
    time: str


ScheduleRule = Annotated[
    OnceRule | IntervalRule | DailyRule | WeeklyRule | MonthlyRule, Field(discriminator="kind")
]


class WidgetEdit(Stored):
    widget_id: str
    changes: list[str]


class WidgetProposal(Stored):
    """`cadence` is only on cards saved before schedules were rules."""

    id: str
    title: str
    subtitle: str | None
    data: WidgetData
    designs: list[WidgetDesign]
    schedule: ScheduleRule | None
    cadence: str | None = None
    edit: WidgetEdit | None = None


class FixedArgument(Stored):
    name: str
    value: str


class ScheduleAction(Stored):
    action: str
    fixed: list[FixedArgument]


class SchedulePermissions(Stored):
    actions: list[ScheduleAction]
    browser: str | None


class ScheduleProposal(Stored):
    """`permissions` is missing on cards saved before schedules could hold them."""

    id: str
    target: Literal["task", "widget"]
    title: str
    brief: str | None
    rule: ScheduleRule
    timezone: str
    use_browser: bool
    widget_id: str | None
    permissions: SchedulePermissions | None = None
    replaces: bool


class WidgetAdded(Stored):
    status: Literal["added"]
    chosen: int


class WidgetGone(Stored):
    status: Literal["gone"]


WidgetProposalOutcome = Annotated[WidgetAdded | WidgetGone, Field(discriminator="status")]


class ScheduleConfirmed(Stored):
    status: Literal["confirmed"]


class ScheduleDeclined(Stored):
    status: Literal["declined"]


class ScheduleGone(Stored):
    status: Literal["gone"]


ScheduleProposalOutcome = Annotated[
    ScheduleConfirmed | ScheduleDeclined | ScheduleGone, Field(discriminator="status")
]


class ConnectCard(Stored):
    kind: Literal["connect"]
    app: str
    reason: str
    reconnect: bool


class ApprovalCard(Stored):
    kind: Literal["approval"]
    approval: AppApproval
    outcome: ApprovalOutcome | None = None


class ResultChatCard(Stored):
    kind: Literal["result"]
    card: ResultCard


class WidgetOfferCard(Stored):
    kind: Literal["widget_offer"]
    title: str
    reason: str


class WidgetDesignsCard(Stored):
    kind: Literal["widget_designs"]
    proposal: WidgetProposal
    outcome: WidgetProposalOutcome | None = None


class ScheduleCard(Stored):
    kind: Literal["schedule"]
    proposal: ScheduleProposal
    outcome: ScheduleProposalOutcome | None = None


ChatCard = Annotated[
    ConnectCard
    | ApprovalCard
    | ResultChatCard
    | WidgetOfferCard
    | WidgetDesignsCard
    | ScheduleCard,
    Field(discriminator="kind"),
]

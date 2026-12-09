"""The cards inside a conversation. These models mirror `ChatCard` in lib/agent-runtime/protocol.ts;
the key lists (themes, icons, forms) live in the web app and are only strings here."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, field_validator

from rca.core.app_model import Stored
from rca.domains.widgets.schemas_data import WidgetData, WidgetDesign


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
    """Read as saved, with no limits, so an old card or schedule stays readable. It is also what
    `schedules.schemas.ScheduleOut` returns; the form's input is held to today's limits by
    `schedules.schemas.RunPermissions`."""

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

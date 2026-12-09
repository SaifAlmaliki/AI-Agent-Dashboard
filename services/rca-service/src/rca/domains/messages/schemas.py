"""A conversation with an agent: the page the chat draws, what the model is given, and the bodies
that save messages and answer approval cards. The cards themselves are in `schemas_cards`."""

from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Field

from rca.core.app_model import AppModel
from rca.domains.messages.schemas_cards import ChatCard, LoginRequest

PAGE_SIZE = 10
MAX_PAGE_SIZE = 50
# A reply is capped by the model's own output limit; this only refuses a runaway body
CONTENT_HARD_MAX = 1_000_000
DISPLAY_MAX = 1_000

Role = Literal["user", "agent"]


class MessageIn(AppModel):
    """One message to save. The work log stays on the server: it is never returned in a page."""

    role: Role
    content: str = Field(max_length=CONTENT_HARD_MAX)
    display: str | None = Field(None, max_length=DISPLAY_MAX)
    attachments: list[str] = []
    steps: list[str] = []
    logins: list[LoginRequest] = []
    cards: list[ChatCard] = []
    work_log: str | None = None
    failed: bool = False
    touched_private_data: bool = False


class SaveMessagesIn(AppModel):
    items: list[MessageIn] = Field(min_length=1, max_length=2)


# A card that no longer fits `ChatCard` is handed on as it was stored, so the chat draws what it can
PageCard = Annotated[ChatCard | dict[str, Any], Field(union_mode="left_to_right")]


class MessageView(AppModel):
    id: UUID
    role: Role
    content: str
    display: str | None = None
    attachments: list[str]
    steps: list[str]
    logins: list[LoginRequest]
    cards: list[PageCard]
    failed: bool


class MessagePage(AppModel):
    """Oldest first. `nextCursor` fetches the messages before these; null at the start."""

    messages: list[MessageView]
    next_cursor: int | None


class ModelRow(AppModel):
    """`logins` and `cards` say whether the reply stopped to wait for the user, which decides
    whether its work log is passed on."""

    role: Role
    content: str
    attachments: list[str]
    logins: list[LoginRequest]
    cards: list[ChatCard]
    work_log: str | None
    failed: bool


class ModelContext(AppModel):
    """The latest non-failed messages, newest first, and whether a reply still in the model's
    view read private data."""

    messages: list[ModelRow]
    prior_private_data: bool


class ClaimIn(AppModel):
    decision: Literal["approved", "declined"]


class ApprovalResultIn(AppModel):
    ok: bool
    message: str


class MessagesDeleted(AppModel):
    deleted: int

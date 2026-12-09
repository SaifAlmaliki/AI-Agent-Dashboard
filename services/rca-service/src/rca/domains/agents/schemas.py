from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field

from rca.core.app_model import AppModel
from rca.domains.dashboards.schemas import Key

# What the agent form allows; lib/agent-options.ts keeps the same numbers only for the inputs'
# maxLength (pinned against openapi.json by lib/api/limits.test.ts)
AGENT_NAME_MAX = 40
AGENT_INSTRUCTIONS_MAX = 4000
# The limits are checked on the trimmed text by the service (with today's messages); the schema
# only bounds the raw text so a huge body is refused before any work, and publishes the form's
# limit as `maxLength`
NAME_HARD_MAX = 1000
INSTRUCTIONS_HARD_MAX = 100_000
Name = Annotated[
    str, Field(max_length=NAME_HARD_MAX, json_schema_extra={"maxLength": AGENT_NAME_MAX})
]
Instructions = Annotated[
    str,
    Field(
        max_length=INSTRUCTIONS_HARD_MAX, json_schema_extra={"maxLength": AGENT_INSTRUCTIONS_MAX}
    ),
]


class AgentOut(AppModel):
    id: UUID
    user_id: str
    name: str
    avatar: str
    color: str
    instructions: str | None
    created_at: datetime
    updated_at: datetime


class CreateAgentIn(AppModel):
    name: Name
    avatar: Key
    color: Key
    instructions: Instructions | None = None


class UpdateAgentIn(AppModel):
    """Only what is sent changes; `instructions: ""` clears them."""

    name: Name | None = None
    avatar: Key | None = None
    instructions: Instructions | None = None


class AgentBrowser(AppModel):
    context_id: str
    session_id: str | None


class AgentDeleted(AppModel):
    """What Node must clean up at the browser provider; the row and what hangs on it are gone."""

    browser: AgentBrowser | None

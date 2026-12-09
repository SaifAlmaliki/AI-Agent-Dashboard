"""What a run records, and the report the Usage page draws."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from rca.core.app_model import AppModel
from rca.db.app_tables import USAGE_KINDS, USAGE_SOURCES

USAGE_RANGES = (7, 30, 90)
DEFAULT_RANGE = 30
# The columns are 32-bit integers; a bigger count is refused instead of failing inside the insert
COUNT_MAX = 2**31 - 1
ENTRIES_MAX = 50
MODEL_MAX = 200

UsageKind = Literal[*USAGE_KINDS]
UsageSource = Literal[*USAGE_SOURCES]
UsageRange = Literal[*USAGE_RANGES]
Count = Annotated[int, Field(ge=0, le=COUNT_MAX)]


class UsageEntryIn(AppModel):
    """What one kind of model call used in a run, summed per model."""

    kind: UsageKind
    model: str = Field(min_length=1, max_length=MODEL_MAX)
    requests: Count
    input_tokens: Count
    output_tokens: Count
    cached_tokens: Count
    reasoning_tokens: Count


class UsageIn(AppModel):
    run_id: UUID
    agent_id: UUID
    source: UsageSource
    entries: list[UsageEntryIn] = Field(max_length=ENTRIES_MAX)


class UsageTotals(AppModel):
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cached_tokens: int
    reasoning_tokens: int
    requests: int
    runs: int


class DailyUsage(AppModel):
    date: str
    tokens: int


class AgentUsage(AppModel):
    agent_id: UUID | None
    name: str
    total_tokens: int
    runs: int


class ModelUsage(AppModel):
    model: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    requests: int


class SourceUsage(AppModel):
    source: str
    total_tokens: int
    runs: int


class KindUsage(AppModel):
    kind: str
    total_tokens: int
    requests: int


class UsageActivity(AppModel):
    messages_sent: int
    background_runs: int
    failed_runs: int
    agents: int
    active_widgets: int
    active_schedules: int


class UsageReport(AppModel):
    days: UsageRange
    from_: str = Field(alias="from", description="First day in the range, YYYY-MM-DD in UTC")
    totals: UsageTotals
    daily: list[DailyUsage] = Field(description="One entry per UTC day, oldest first, no gaps")
    by_agent: list[AgentUsage]
    by_model: list[ModelUsage]
    by_source: list[SourceUsage]
    by_kind: list[KindUsage]
    activity: UsageActivity

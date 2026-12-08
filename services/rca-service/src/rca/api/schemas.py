from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict

from rca.core.models import StackerState
from rca.ingest.store import TagInfo


class _Out(BaseModel):
    model_config = ConfigDict(frozen=True)


class Ready(_Out):
    db: bool
    bus: bool


class Meta(_Out):
    source_mode: Literal["live", "replay"]
    overview_stackers: list[int]
    rca_stackers: list[int]
    freshness_s: int
    version: str
    now: AwareDatetime
    detect_last_seen: AwareDatetime | None  # wall clock; null until rca-detect has been heard


class StackerSummary(_Out):
    number: int
    path: str
    in_rca_scope: bool
    state: StackerState


class AssetOverview(_Out):
    area_code: str
    area_name: str
    stackers: list[StackerSummary]


class StationSummary(_Out):
    code: str
    name: str
    path: str
    tags: list[TagInfo]


class StackerDetail(_Out):
    number: int
    path: str
    state: StackerState
    stations: list[StationSummary]


class StackerAlarmCount(_Out):
    stacker: int
    count: int

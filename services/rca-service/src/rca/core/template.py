import re
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from rca.core.clock import LATE_ALARM_WINDOW

DEFAULT_STATION = "M"


def _check_regex(value: str, flags: int = 0) -> str:
    try:
        re.compile(value, flags)
    except re.error as exc:
        raise ValueError(f"invalid regex {value!r}: {exc}") from exc
    return value


class StationRule(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    name: str
    tag_pattern: str
    alarm_pattern: str

    @field_validator("tag_pattern", "alarm_pattern")
    @classmethod
    def _valid_regex(cls, value: str) -> str:
        return _check_regex(value)


class PackmlMap(BaseModel):
    model_config = ConfigDict(frozen=True)

    state_tag: str = "machine_packml_state"
    mode_tag: str = "machine_packml_mode"
    running: list[int]
    stopped: list[int]
    suspended: list[int]
    suspended_modes: list[int]

    def status(
        self, state: int, mode: int | None
    ) -> Literal["running", "stopped", "suspended", "unconfirmed"]:
        """Option A: a stopped state is `stopped` and a suspended state is `suspended` in any mode;
        Execute is `suspended` only while the mode is in `suspended_modes`; an unknown state is
        `unconfirmed`. The one place this rule lives (state tracker, incident timeline)."""
        if state in self.suspended:
            return "suspended"
        if state in self.running:
            return "suspended" if mode in self.suspended_modes else "running"
        return "stopped" if state in self.stopped else "unconfirmed"


_IGNORE_FLAGS = re.IGNORECASE | re.DOTALL


def _ignore_pattern_matches(pattern: str, text: str) -> bool:
    """Case-insensitive search on the text without trailing CR/LF. Python `$` matches before a
    final newline and Postgres `$` does not; the Timescale store trims the same characters
    (`rtrim(text, E'\\r\\n')`), so both engines agree. `.` matches a newline inside the text, as
    it does in Postgres."""
    return re.search(pattern, text.rstrip("\r\n"), _IGNORE_FLAGS) is not None


class AlarmIgnoreRule(BaseModel):
    """Alarms that are known noise. Exactly one of `pattern` / `alert_number` matches.

    Patterns are matched case-insensitively and may not use inline groups or flags, so Python
    `re` and Postgres `~*` agree on them.
    """

    model_config = ConfigDict(frozen=True)

    pattern: str | None = None
    alert_number: int | None = None
    reason: str

    @field_validator("pattern")
    @classmethod
    def _portable_regex(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if "(?" in value:
            raise ValueError(f"inline groups and flags are not allowed in {value!r}")
        return _check_regex(value, _IGNORE_FLAGS)

    @model_validator(mode="after")
    def _one_matcher(self) -> Self:
        if (self.pattern is None) == (self.alert_number is None):
            raise ValueError("set exactly one of pattern and alert_number")
        return self

    def matches(self, alert_number: int, text: str) -> bool:
        if self.pattern is not None:
            return _ignore_pattern_matches(self.pattern, text)
        return self.alert_number == alert_number


class IgnoreSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    patterns: tuple[str, ...] = ()
    numbers: tuple[int, ...] = ()

    def matches(self, alert_number: int, text: str) -> bool:
        return alert_number in self.numbers or any(
            _ignore_pattern_matches(p, text) for p in self.patterns
        )


class ZScoreParams(BaseModel):
    model_config = ConfigDict(frozen=True)

    window_s: int = 1800
    min_samples: int = 60
    z: float = 4.0
    consecutive: int = 3
    min_std: float = 0.01


class EwmaParams(BaseModel):
    model_config = ConfigDict(frozen=True)

    alpha: float = 0.05
    sigma: float = 4.0
    consecutive: int = 3
    min_samples: int = 60
    min_std: float = 0.01
    # The baseline is frozen while samples are flagged; after this many seconds of data time
    # continuously flagged, the detector re-seeds from the current value and warms up again.
    rebaseline_s: float = Field(default=1800, gt=0)


class ThresholdParams(BaseModel):
    model_config = ConfigDict(frozen=True)

    min: float | None = None
    max: float | None = None


class AnomalyRule(BaseModel):
    model_config = ConfigDict(frozen=True)

    tag_pattern: str
    zscore: ZScoreParams | None = ZScoreParams()
    ewma: EwmaParams | None = EwmaParams()
    threshold: ThresholdParams | None = None

    @field_validator("tag_pattern")
    @classmethod
    def _valid_regex(cls, value: str) -> str:
        return _check_regex(value)


class AnomalyConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    exclude_patterns: list[str]
    rules: list[AnomalyRule]

    @field_validator("exclude_patterns")
    @classmethod
    def _valid_regexes(cls, values: list[str]) -> list[str]:
        return [_check_regex(value) for value in values]


DEFAULT_ANOMALY_EXCLUDES = ["_production_rate$", "_count$", r"_remain(ing)?(_|$)|_quantity$"]


def _default_anomaly() -> AnomalyConfig:
    return AnomalyConfig(
        exclude_patterns=list(DEFAULT_ANOMALY_EXCLUDES),
        rules=[AnomalyRule(tag_pattern=".*")],
    )


class StackerTemplate(BaseModel):
    model_config = ConfigDict(frozen=True)

    area_code: str = "OP100"
    area_name: str = "Stacking area"
    site: str = "de.sz"
    stacker_count: int = 32
    aliases: dict[str, str] = Field(default_factory=dict)
    alias_prefixes: list[str] = Field(default_factory=lambda: ["deprecated_"])
    stations: list[StationRule] = Field(default_factory=list)
    packml: PackmlMap
    counter_tags: list[str] = Field(
        default_factory=lambda: ["anode_cut_count", "cathode_cut_count"]
    )
    counter_stall_s: int = 60
    units: dict[str, str] = Field(default_factory=dict)
    stop_min_s: int = 30
    incident_merge_s: int = 120
    alarm_ignore: list[AlarmIgnoreRule] = Field(default_factory=list)
    anomaly: AnomalyConfig = Field(default_factory=_default_anomaly)

    @field_validator("incident_merge_s")
    @classmethod
    def _merge_ends_before_the_late_alarm_window(cls, value: int) -> int:
        """An incident is forgotten when the stop detector has released all of its stops, at the
        end of the late alarm window; a merge window that long would let a stop join a group that
        is already gone."""
        if value >= LATE_ALARM_WINDOW.total_seconds():
            raise ValueError(
                f"incident_merge_s must be below the late alarm window "
                f"({LATE_ALARM_WINDOW.total_seconds():.0f} s)"
            )
        return value

    def stacker_path(self, number: int) -> str:
        return f"{self.site}/cp/stacking/{number}"

    def ignore_reason(self, alert_number: int, text: str) -> str | None:
        for rule in self.alarm_ignore:
            if rule.matches(alert_number, text):
                return rule.reason
        return None

    @property
    def ignore_spec(self) -> IgnoreSpec:
        return IgnoreSpec(
            patterns=tuple(r.pattern for r in self.alarm_ignore if r.pattern is not None),
            numbers=tuple(r.alert_number for r in self.alarm_ignore if r.alert_number is not None),
        )

    def is_process_tag(self, tag: str) -> bool:
        if tag in (self.packml.state_tag, self.packml.mode_tag, *self.counter_tags):
            return False
        return not any(re.search(p, tag) for p in self.anomaly.exclude_patterns)

    def anomaly_rule(self, tag: str) -> AnomalyRule | None:
        for rule in self.anomaly.rules:
            if re.search(rule.tag_pattern, tag):
                return rule
        return None

    def canonical_tag(self, raw_key: str) -> str:
        key = raw_key
        for prefix in self.alias_prefixes:
            if key.startswith(prefix):
                key = key[len(prefix) :]
                break
        return self.aliases.get(key, key)

    def station_for_tag(self, tag: str) -> str:
        for rule in self.stations:
            if re.search(rule.tag_pattern, tag):
                return rule.code
        return DEFAULT_STATION

    def station_for_alarm(self, text: str) -> str:
        for rule in self.stations:
            if re.search(rule.alarm_pattern, text):
                return rule.code
        return DEFAULT_STATION


def load_template(path: Path) -> StackerTemplate:
    with Path(path).open(encoding="utf-8") as fh:
        return StackerTemplate.model_validate(yaml.safe_load(fh))


class Scope:
    """A set of stackers, written `stacking:*`, `stacking:7` or `stacking:1,13`."""

    def __init__(self, stackers: frozenset[int] | None) -> None:
        self._stackers = stackers

    @classmethod
    def parse(cls, spec: str) -> Self:
        kind, sep, rest = spec.strip().partition(":")
        rest = rest.strip()
        if kind != "stacking" or not sep or not rest:
            raise ValueError(f"invalid scope {spec!r}; expected 'stacking:*' or 'stacking:1,13'")
        if rest == "*":
            return cls(None)
        numbers: set[int] = set()
        for part in rest.split(","):
            part = part.strip()
            if not part.isdecimal() or int(part) < 1:
                raise ValueError(f"invalid stacker number {part!r} in scope {spec!r}")
            numbers.add(int(part))
        return cls(frozenset(numbers))

    def matches(self, stacker: int) -> bool:
        return self._stackers is None or stacker in self._stackers

    def __repr__(self) -> str:
        if self._stackers is None:
            return "Scope(stacking:*)"
        return f"Scope(stacking:{','.join(map(str, sorted(self._stackers)))})"

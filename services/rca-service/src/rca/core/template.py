import re
from pathlib import Path
from typing import Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

DEFAULT_STATION = "M"


def _check_regex(value: str) -> str:
    try:
        re.compile(value)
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

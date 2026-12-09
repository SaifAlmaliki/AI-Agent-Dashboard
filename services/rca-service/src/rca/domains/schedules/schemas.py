from typing import Annotated, Literal

from pydantic import Field, StrictInt, StringConstraints

from rca.core.app_model import AppModel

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

"""When a schedule comes due. The one implementation that decides what runs and when.

A literal port of lib/schedules/rule.ts, pinned to it by tests/fixtures/schedule_vectors.json: same
two-pass wall-clock conversion, same cron scan, so daylight-saving days give the same moments as the
TS display code. Don't "improve" it with zoneinfo's fold rules; the vectors would stop matching.
"""

from datetime import UTC, date, datetime, timedelta
from functools import cache
from zoneinfo import ZoneInfo, available_timezones

from rca.domains.schedules.schemas import Daily, Interval, Once, ScheduleRule, Weekly

MAX_DAYS_AHEAD = 365
TOO_FAR_MESSAGE = "Pick a date within the next year."
_HASH_MODULUS = 3600


def normalize_rule(rule: ScheduleRule) -> ScheduleRule:
    """Puts a rule's lists in order and removes repeats, so equal rules compare equal."""
    if isinstance(rule, Daily):
        return rule.model_copy(update={"times": sorted(set(rule.times))})
    if isinstance(rule, Weekly):
        return rule.model_copy(update={"days": sorted(set(rule.days))})
    return rule


def _char_code(char: str) -> int:
    code = ord(char)
    # the TS walks code points and reads charCodeAt(0): an astral character gives its high surrogate
    return code if code < 0x10000 else 0xD800 + ((code - 0x10000) >> 10)


def spread(seed: str, range_: int) -> int:
    """A number from an id, so runs spread out instead of all starting on the same minute."""
    hash_ = 0
    for char in seed:
        hash_ = (hash_ * 31 + _char_code(char)) % _HASH_MODULUS
    return hash_ % range_


def default_widget_rule(seed: str) -> ScheduleRule:
    """Twice a day, around 8 AM and 6 PM, with a per-widget minute so widgets don't collide."""
    minute = f"{spread(seed, 15):02d}"
    return Daily(kind="daily", times=[f"08:{minute}", f"18:{minute}"])


def _split_clock(value: str) -> tuple[int, int]:
    hour, minute = value.split(":")
    return int(hour), int(minute)


def crons_for(rule: ScheduleRule, seed: str) -> list[str]:
    """The rule as cron lines; times that share a minute share a line."""
    if isinstance(rule, Once):
        _, month, day = (int(part) for part in rule.date.split("-"))
        hour, minute = _split_clock(rule.time)
        return [f"{minute} {hour} {day} {month} *"]
    if isinstance(rule, Interval):
        if rule.minutes < 60:
            offset = spread(seed, rule.minutes)
            minutes = [offset + index * rule.minutes for index in range(60 // rule.minutes)]
            return [f"{','.join(str(minute) for minute in minutes)} * * * *"]
        minute = spread(seed, 60)
        return [
            f"{minute} * * * *" if rule.minutes == 60 else f"{minute} */{rule.minutes // 60} * * *"
        ]
    if isinstance(rule, Daily):
        hours_by_minute: dict[int, list[int]] = {}
        for time in rule.times:
            hour, minute = _split_clock(time)
            hours_by_minute.setdefault(minute, []).append(hour)
        return [
            f"{minute} {','.join(str(hour) for hour in sorted(hours))} * * *"
            for minute, hours in hours_by_minute.items()
        ]
    if isinstance(rule, Weekly):
        hour, minute = _split_clock(rule.time)
        return [f"{minute} {hour} * * {','.join(str(day) for day in rule.days)}"]
    hour, minute = _split_clock(rule.time)
    return [f"{minute} {hour} {rule.day} * *"]


@cache
def _zone_names() -> dict[str, str]:
    """Known zone names by lower-case spelling: like Intl, `europe/berlin` is accepted. UTC offsets
    ("+02:00") are not zones here, and `Factory` is tzdata's placeholder that Intl refuses."""
    return {name.lower(): name for name in available_timezones() if name != "Factory"}


def is_valid_timezone(timezone: str) -> bool:
    return timezone.lower() in _zone_names()


def _zone(timezone: str) -> ZoneInfo:
    name = _zone_names().get(timezone.lower())
    if name is None:
        raise ValueError(f"Unknown timezone: {timezone!r}")
    return ZoneInfo(name)


def _wall_clock(moment: datetime, zone: ZoneInfo) -> datetime:
    """What a wall clock in this zone shows at this moment (naive, to the second)."""
    return moment.astimezone(zone).replace(tzinfo=None, microsecond=0)


def _utc_fields(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    """`Date.UTC(year, month - 1, day, hour, minute)` as a naive datetime: a day past the month's
    end rolls into the next month, and years 0-99 mean 1900-1999."""
    if 0 <= year <= 99:
        year += 1900
    return datetime(year, month, 1) + timedelta(days=day - 1, hours=hour, minutes=minute)


def _from_wall_clock(
    year: int, month: int, day: int, hour: int, minute: int, zone: ZoneInfo
) -> datetime:
    """The moment a wall clock in this zone shows this time. Two passes, because the first guess can
    land across a daylight saving change."""
    target = _utc_fields(year, month, day, hour, minute)
    guess = target.replace(tzinfo=UTC)
    for _ in range(2):
        guess += target - _wall_clock(guess, zone)
    return guess


def _expand(field: str, max_: int) -> list[int] | None:
    if field == "*":
        return None
    if field.startswith("*/"):
        step = int(field[2:])
        return [index * step for index in range(-(-max_ // step))]
    return [int(part) for part in field.split(",")]


def _next_for_cron(cron: str, zone: ZoneInfo, after: datetime) -> datetime | None:
    """The first time a cron line comes due after `after`; reads only what `crons_for` writes."""
    minute_field, hour_field, day_field, month_field, weekday_field = cron.split(" ")
    minutes = _expand(minute_field, 60) or []
    hours = _expand(hour_field, 24)
    hours = list(range(24)) if hours is None else hours
    days = _expand(day_field, 32)
    months = _expand(month_field, 13)
    weekdays = _expand(weekday_field, 7)
    try:
        start = _wall_clock(after, zone)
        for offset in range(367):
            day = date(start.year, start.month, start.day) + timedelta(days=offset)
            if days is not None and day.day not in days:
                continue
            if months is not None and day.month not in months:
                continue
            if weekdays is not None and day.isoweekday() % 7 not in weekdays:
                continue
            for hour in hours:
                for minute in minutes:
                    moment = _from_wall_clock(day.year, day.month, day.day, hour, minute, zone)
                    if moment > after:
                        return moment
    except OverflowError:
        # the scan ran past the last date Python can hold; nothing comes due before that
        return None
    return None


def _once_moment(rule: Once, zone: ZoneInfo) -> datetime | None:
    """When a one-time rule is due, or None if that is past the last date Python can hold."""
    year, month, day = (int(part) for part in rule.date.split("-"))
    hour, minute = _split_clock(rule.time)
    try:
        return _from_wall_clock(year, month, day, hour, minute, zone)
    except OverflowError:
        return None


def once_moment(rule: Once, timezone: str) -> datetime | None:
    """The moment a one-time rule is due (UTC), whatever has happened since: unlike
    `next_run_after` it doesn't depend on where counting started. None if that is past the last
    date Python can hold. Raises ValueError for an unknown `timezone`."""
    return _once_moment(rule, _zone(timezone))


def _require_aware(moment: datetime) -> None:
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("A moment needs a timezone; pass an aware datetime")


def next_run_after(
    rule: ScheduleRule, timezone: str, seed: str, after: datetime
) -> datetime | None:
    """When this rule next comes due after `after` (UTC), or None if it never will again.

    Raises ValueError, and only ValueError, for a naive `after` or an unknown `timezone`. A caller
    that sweeps many rows (the schedule worker) catches it per row and treats that row as a
    schedule problem, so one bad row doesn't stop the sweep."""
    _require_aware(after)
    zone = _zone(timezone)
    if isinstance(rule, Once):
        moment = _once_moment(rule, zone)
        return moment if moment is not None and moment > after else None
    upcoming = [
        moment
        for cron in crons_for(rule, seed)
        if (moment := _next_for_cron(cron, zone, after)) is not None
    ]
    return min(upcoming) if upcoming else None


def rule_problem(rule: ScheduleRule, timezone: str, seed: str, now: datetime) -> str | None:
    """What's wrong with a rule, in words for the user. A valid rule can still be in the past.

    Raises ValueError, and only ValueError, for a naive `now`; an unknown timezone is reported in
    words, not raised. A date beyond what Python's datetime can hold is "too far ahead" like any
    other far date. A caller sweeping many rows catches ValueError per row."""
    _require_aware(now)
    if not is_valid_timezone(timezone):
        return "That timezone isn't recognized."
    if not isinstance(rule, Once):
        return None
    year, month, day = (int(part) for part in rule.date.split("-"))
    if _utc_fields(year, month, day).month != month:
        return "That date doesn't exist."
    next_ = next_run_after(rule, timezone, seed, now)
    if next_ is None:
        if _once_moment(rule, _zone(timezone)) is None:
            return TOO_FAR_MESSAGE
        return "That time has already passed. Pick a time in the future."
    if next_ - now > timedelta(days=MAX_DAYS_AHEAD):
        return TOO_FAR_MESSAGE
    return None

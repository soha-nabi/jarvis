"""Resolve human date and time phrasing into a real timestamp.

"remind me tomorrow I have submission", "reminder at 2:00 i have a meeting
today", "tonight", "next monday at 10am" all carry a real deadline. Without this
the planner stored nothing, so nothing could ever remind anyone.

The parser is deliberately deterministic and timezone-aware: it resolves against
the user's local clock (Asia/Kolkata by default) and returns a tz-aware datetime.
It never guesses a date that is not in the text.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}

MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

DEFAULT_HOUR = 9  # a bare "tomorrow" means tomorrow morning, not midnight

_TIME_PATTERNS = (
    re.compile(r"\b(?:at|by|around|before)?\s*(\d{1,2})[:.](\d{2})\s*(am|pm)?\b", re.I),
    re.compile(r"\b(?:at|by|around|before)\s+(\d{1,2})\s*(am|pm)\b", re.I),
    re.compile(r"\b(\d{1,2})\s*(am|pm)\b", re.I),
    re.compile(r"\b(?:at|by|around|before)\s+(\d{1,2})\b", re.I),
)


def _apply_meridiem(hour: int, meridiem: str | None, *, has_minutes: bool) -> int:
    if meridiem:
        meridiem = meridiem.lower()
        if meridiem == "pm" and hour < 12:
            return hour + 12
        if meridiem == "am" and hour == 12:
            return 0
        return hour
    # No meridiem: "at 2" in a message about a meeting means 14:00, "at 9" means 09:00.
    if 1 <= hour <= 7:
        return hour + 12
    if has_minutes and hour == 12:
        return 12
    return hour


def _extract_time(text: str) -> tuple[int, int] | None:
    for pattern in _TIME_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        groups = match.groups()
        if len(groups) == 3 and groups[2] is not None:
            hour = int(groups[0])
            minute = int(groups[1])
            meridiem = groups[2]
        elif len(groups) == 2 and groups[1] in ("am", "pm", "AM", "PM"):
            hour = int(groups[0])
            minute = 0
            meridiem = groups[1]
        elif len(groups) == 2 and groups[1].isdigit():
            hour = int(groups[0])
            minute = int(groups[1])
            meridiem = None
        else:
            hour = int(groups[0])
            minute = 0
            meridiem = None
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            hour = _apply_meridiem(hour, meridiem, has_minutes=minute > 0)
            if 0 <= hour <= 23:
                return hour, minute
    return None


def _extract_date(text: str, now_local: datetime) -> tuple[int, int, int] | None:
    """Return (year, month, day) named in the text, or None."""
    lower = text.lower()
    today = now_local.date()

    if "day after tomorrow" in lower:
        d = today + timedelta(days=2)
        return d.year, d.month, d.day
    if "tomorrow" in lower:
        d = today + timedelta(days=1)
        return d.year, d.month, d.day
    if "today" in lower or "tonight" in lower or "this evening" in lower:
        return today.year, today.month, today.day

    explicit = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", lower)
    if explicit:
        return int(explicit.group(1)), int(explicit.group(2)), int(explicit.group(3))

    # "on 21 dec", "dec 21", "21 december 2026"
    named = re.search(
        r"\b(?:on\s+)?(\d{1,2})\s*(?:st|nd|rd|th)?\s+([a-z]{3,9})\b", lower
    )
    if named and named.group(2)[:3] in MONTHS:
        month = MONTHS[named.group(2)[:3]]
        day = int(named.group(1))
        year = today.year if (month, day) >= (today.month, today.day) else today.year + 1
        return year, month, day
    named_reverse = re.search(r"\b([a-z]{3,9})\s+(\d{1,2})(?:st|nd|rd|th)?\b", lower)
    if named_reverse and named_reverse.group(1)[:3] in MONTHS:
        month = MONTHS[named_reverse.group(1)[:3]]
        day = int(named_reverse.group(2))
        year = today.year if (month, day) >= (today.month, today.day) else today.year + 1
        return year, month, day

    # "on 21/12" or "21-12"
    numeric = re.search(r"\b(\d{1,2})[/-](\d{1,2})\b", lower)
    if numeric:
        day, month = int(numeric.group(1)), int(numeric.group(2))
        if 1 <= month <= 12 and 1 <= day <= 31:
            year = today.year if (month, day) >= (today.month, today.day) else today.year + 1
            return year, month, day

    for name, index in WEEKDAYS.items():
        if re.search(rf"\b(?:next\s+|this\s+|on\s+)?{name}\b", lower):
            delta = (index - today.weekday()) % 7
            if delta == 0 or "next" in lower:
                delta = delta or 7
            d = today + timedelta(days=delta)
            return d.year, d.month, d.day

    return None


def parse_due_at(
    text: str,
    timezone: str = "Asia/Kolkata",
    *,
    now: datetime | None = None,
) -> datetime | None:
    """Resolve a deadline from free text, or None when the text names no date."""
    if not text or not text.strip():
        return None
    try:
        tz = ZoneInfo(timezone)
    except Exception:  # noqa: BLE001 - unknown timezone falls back to IST
        tz = ZoneInfo("Asia/Kolkata")

    now_local = (now or datetime.now(UTC)).astimezone(tz)
    lower = text.lower()

    relative = re.search(r"\bin\s+(\d{1,3})\s*(minute|min|hour|hr|day|week)s?\b", lower)
    if relative:
        amount = int(relative.group(1))
        unit = relative.group(2)
        if unit.startswith("min"):
            return now_local + timedelta(minutes=amount)
        if unit.startswith("hour") or unit == "hr":
            return now_local + timedelta(hours=amount)
        if unit == "day":
            return now_local + timedelta(days=amount)
        return now_local + timedelta(weeks=amount)

    date_part = _extract_date(text, now_local)
    time_part = _extract_time(lower)

    if date_part is None and time_part is None:
        return None

    if date_part is None:
        # A bare time means today, or tomorrow if that time already passed.
        hour, minute = time_part or (DEFAULT_HOUR, 0)
        candidate = now_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate < now_local:
            candidate += timedelta(days=1)
        return candidate

    year, month, day = date_part
    if time_part is not None:
        hour, minute = time_part
    elif "tonight" in lower:
        hour, minute = 21, 0
    elif "this evening" in lower:
        hour, minute = 19, 0
    elif "afternoon" in lower:
        hour, minute = 15, 0
    elif "morning" in lower:
        hour, minute = 9, 0
    else:
        hour, minute = DEFAULT_HOUR, 0

    try:
        return datetime(year, month, day, hour, minute, tzinfo=tz)
    except ValueError:
        return None


def reminder_time(due_at: datetime | str, *, now: datetime | None = None) -> datetime:
    """When to remind: 30 minutes before the deadline, but never in the past."""
    if isinstance(due_at, str):
        due_at = datetime.fromisoformat(due_at.replace("Z", "+00:00"))
    if due_at.tzinfo is None:
        due_at = due_at.replace(tzinfo=ZoneInfo("Asia/Kolkata"))
    tz = due_at.tzinfo
    current = (now or datetime.now(UTC)).astimezone(tz)
    candidate = due_at - timedelta(minutes=30)
    if candidate <= current:
        candidate = current + timedelta(minutes=1)
    return candidate

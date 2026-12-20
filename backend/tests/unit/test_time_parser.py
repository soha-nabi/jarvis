from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.agents.time_parser import parse_due_at, reminder_time

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 20, 14, 30, tzinfo=IST)  # Sunday 20 December 2026, 2:30pm IST


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("remind me tomorrow I have submission", "2026-12-21T09:00:00+05:30"),
        ("reminder at 2:00 i have a meeting today", "2026-12-20T14:00:00+05:30"),
        ("tonight submit the demo", "2026-12-20T21:00:00+05:30"),
        ("submit by 9pm", "2026-12-20T21:00:00+05:30"),
        ("on 21 dec send invoice", "2026-12-21T09:00:00+05:30"),
        ("meeting friday", "2026-12-25T09:00:00+05:30"),
        ("in 2 hours call back", "2026-12-20T16:30:00+05:30"),
        ("at 11:30 am standup", "2026-12-21T11:30:00+05:30"),
    ],
)
def test_relative_phrases_resolve_in_local_time(text: str, expected: str) -> None:
    resolved = parse_due_at(text, "Asia/Kolkata", now=NOW)
    assert resolved is not None
    assert resolved.isoformat() == expected


def test_no_date_returns_none() -> None:
    assert parse_due_at("remember that I like filter coffee", "Asia/Kolkata", now=NOW) is None


def test_reminder_is_thirty_minutes_before_but_never_past() -> None:
    due = datetime(2026, 12, 21, 9, 0, tzinfo=IST)
    assert reminder_time(due, now=NOW).isoformat() == "2026-12-21T08:30:00+05:30"

    overdue = datetime(2026, 12, 20, 14, 0, tzinfo=IST)
    assert reminder_time(overdue, now=NOW) > NOW


def test_reminder_accepts_iso_strings_from_the_database() -> None:
    assert reminder_time("2026-12-21T09:00:00+05:30", now=NOW).isoformat() == (
        "2026-12-21T08:30:00+05:30"
    )

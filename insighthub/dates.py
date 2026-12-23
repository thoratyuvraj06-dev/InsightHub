"""Dates: reading them from feeds, and checking an event date against its source."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

from dateutil import parser as dateutil_parser

_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def read_timestamp(raw: str | None, default_tz: ZoneInfo | timezone = UTC) -> datetime | None:
    """Read a feed date as UTC. `default_tz` is used when the feed leaves the zone out."""
    if not raw or not raw.strip():
        return None
    raw = raw.strip()
    moment: datetime | None = None
    for reader in (parsedate_to_datetime, datetime.fromisoformat, dateutil_parser.parse):
        try:
            moment = reader(raw)
            break
        except (ValueError, TypeError, IndexError, OverflowError):
            continue
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=default_tz)
    return moment.astimezone(UTC)


def read_day(raw: str | None) -> date | None:
    try:
        return date.fromisoformat(raw.strip()) if raw else None
    except ValueError:
        return None


def event_date_matches(day: date, words: str, published: date | None) -> bool:
    """Does the wording a source uses really point at this day?

    `words` is the phrase copied from the source, for example "on Sunday" or
    "19 December". `published` is the day the article came out.
    """
    lowered = words.lower()

    month_named = [i + 1 for i, m in enumerate(_MONTHS) if re.search(rf"\b{m}[a-z]*\b", lowered)]
    day_numbers = [int(n) for n in re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)?\b", lowered)]
    if month_named and day_numbers:
        return day.month in month_named and day.day in day_numbers
    if re.search(r"\b\d{4}-\d{2}-\d{2}\b", lowered):
        return day.isoformat() in lowered

    if published is None:
        return False
    # One day of slack covers a story from a different time zone.
    gap = (published - day).days
    weekdays = [i for i, name in enumerate(_DAYS) if re.search(rf"\b{name}\b|\b{name[:3]}\b", lowered)]
    if weekdays:
        return day.weekday() in weekdays and -1 <= gap <= 7
    if "yesterday" in lowered or "last night" in lowered:
        return gap in (1, 2)
    if any(word in lowered for word in ("today", "tonight", "this morning", "this afternoon", "this evening", "earlier")):
        return gap in (-1, 0, 1)
    return False


def in_zone(moment: datetime | None, tz: ZoneInfo) -> datetime | None:
    return moment.astimezone(tz) if moment else None


def day_label(day: date | None) -> str:
    return f"{day.day} {day:%b %Y}" if day else ""


def time_label(moment: datetime | None, tz: ZoneInfo) -> str:
    if moment is None:
        return ""
    local = moment.astimezone(tz)
    return f"{local.day} {local:%b %Y, %H:%M %Z}"


def days_ago(now: datetime, days: int) -> datetime:
    return now - timedelta(days=days)

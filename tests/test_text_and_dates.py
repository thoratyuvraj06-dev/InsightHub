from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from insighthub import text
from insighthub.dates import event_date_matches, read_timestamp
from insighthub.schemas import Window

NY = ZoneInfo("America/New_York")
IST = ZoneInfo("Asia/Kolkata")


@pytest.mark.parametrize(
    ("claim", "source", "missing"),
    [
        ("Growth was 7.2%.", "growth of 7.2 per cent", []),
        ("It raised 500,000 rupees.", "It raised Rs 5,00,000", []),  # Indian and Western grouping
        ("They won 2-1.", "a 2–1 victory", []),
        ("The 3rd test", "the third test", []),
        ("It cost 900 million.", "It cost a lot.", ["900"]),
        ("Prices rose 5% and 6%.", "Prices rose 5%.", ["6"]),
    ],
)
def test_numbers_must_come_from_the_source(claim, source, missing):
    assert text.missing_numbers(claim, source) == missing


def test_quotes_ignore_punctuation_but_not_wording():
    source = "The minister said: “We’ll not go back”, and left."
    assert text.says(source, "we'll not go back")
    assert text.says(source, "The minister said ... and left")
    assert not text.says(source, "we will never go back to that")


def test_tracking_codes_do_not_create_a_second_source():
    plain = "https://www.bbc.co.uk/news/articles/abc"
    assert text.canonical_url(plain + "?at_medium=RSS&at_campaign=rss#top") == plain
    assert text.source_id_for(plain + "?utm_source=x") == text.source_id_for(plain)
    assert "prid=64226" in text.canonical_url("https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=64226")


def test_look_alike_domains_are_not_trusted(registry):
    assert registry.publisher_of("https://www.uscis.gov/newsroom").type == "official"
    assert registry.publisher_of("https://uscis.gov.example.com/newsroom") is None
    assert registry.publisher_of("https://fake-uscis.gov/newsroom") is None


def test_feed_without_a_time_zone_uses_the_publishers_own():
    assert read_timestamp("Mon, 21 Dec 2026 09:00:00", IST) == datetime(2026, 12, 21, 3, 30, tzinfo=UTC)
    assert read_timestamp("Mon, 21 Dec 2026 09:00:00 GMT", IST).hour == 9
    assert read_timestamp("not a date") is None


@pytest.mark.parametrize(
    ("day", "words", "published", "expected"),
    [
        (date(2026, 12, 20), "on Sunday", date(2026, 12, 21), True),
        (date(2026, 12, 19), "on Sunday", date(2026, 12, 21), False),
        (date(2026, 12, 13), "on Sunday", date(2026, 12, 21), False),  # an older Sunday
        (date(2026, 12, 14), "14 December", None, True),
        (date(2026, 12, 15), "December 14", None, False),
        (date(2026, 12, 20), "yesterday", date(2026, 12, 21), True),
        (date(2026, 12, 20), "in the spring", date(2026, 12, 21), False),
    ],
)
def test_event_date_is_checked_against_the_words(day, words, published, expected):
    assert event_date_matches(day, words, published) is expected


def test_a_day_follows_new_york_time_even_when_the_clocks_change():
    autumn = Window.for_day(date(2026, 11, 1), NY)
    assert (autumn.end.astimezone(UTC) - autumn.start.astimezone(UTC)) == timedelta(hours=25)
    day = Window.for_day(date(2026, 12, 20), NY)
    assert day.start <= datetime(2026, 12, 21, 4, 59, tzinfo=UTC) < day.end  # still Sunday in New York
    assert not day.start <= datetime(2026, 12, 21, 5, 0, tzinfo=UTC) < day.end
    assert day.holds(date(2026, 12, 20)) and not day.holds(date(2026, 12, 21))

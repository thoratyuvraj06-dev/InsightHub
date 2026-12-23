"""RSS and Atom feeds."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

import feedparser

from ..dates import read_timestamp
from ..registry import Feed, Registry
from ..schemas import Evidence, SourceRecord, utc_now
from ..text import canonical_url, clean, in_latin_letters, source_id_for, tidy_summary
from .http import FetchError, Http

SUMMARY_LIMIT = 1500
_LABEL = re.compile(r"^(?:WATCH|VIDEO|LISTEN|PHOTOS|LIVE)\s*:\s*")  # "WATCH: Rocket lands safely"
# A country's top stories include news from abroad. The address shows which part of the site a story is in.
_ABROAD = re.compile(r"/(?:world|world-news|international)/")
_WIDER = {
    "Indian politics": "Global politics",
    "National: India": "International",
    "National: United States": "International",
}


@dataclass
class FeedItem:
    title: str
    link: str
    summary: str
    published_at: datetime | None


def read_feed(feed: Feed, http: Http) -> list[FeedItem]:
    """Download and parse one feed. Raises FetchError if it is not a working feed."""
    parsed = feedparser.parse(http.get(feed.url).content)
    if not parsed.entries and (parsed.bozo or not parsed.version):
        raise FetchError("the address answered, but not with a news feed")
    items = []
    for entry in parsed.entries:
        title, link = _LABEL.sub("", clean(entry.get("title"))), entry.get("link", "")
        if not title or not link.startswith(("http://", "https://")) or not in_latin_letters(title):
            continue
        if feed.skip and re.search(feed.skip, title):
            continue
        body = entry.get("summary") or next((c.get("value") for c in entry.get("content", [])), "")
        published = entry.get("published") or entry.get("updated") or entry.get("created")
        items.append(
            FeedItem(
                title=title,
                link=canonical_url(link),
                summary=tidy_summary(title, clean(body, SUMMARY_LIMIT)),
                published_at=read_timestamp(published, feed.zone),
            )
        )
    return items


def to_sources(feed: Feed, topic: str, items: list[FeedItem], registry: Registry) -> list[SourceRecord]:
    """Turn feed items into source records. Links that leave the trusted list are dropped."""
    records, now = [], utc_now()
    for item in items:
        publisher = registry.publisher_of(item.link)
        if publisher is None:
            continue
        summary = "" if item.summary.lower() == item.title.lower() else item.summary
        records.append(
            SourceRecord(
                source_id=source_id_for(item.link),
                url=item.link,
                title=item.title,
                publisher=publisher.name,
                owner=publisher.group,
                source_type=publisher.source_type,
                evidence=Evidence.SUMMARY if len(summary) >= 40 else Evidence.HEADLINE,
                published_at=item.published_at,
                retrieved_at=now,
                summary=summary,
                topics=[_WIDER.get(topic, topic) if _ABROAD.search(item.link) else topic],
                collected_by=feed.id,
            )
        )
    return records

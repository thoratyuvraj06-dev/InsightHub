"""Watches official pages that have no feed and reports only newly added text."""

from __future__ import annotations

import trafilatura

from ..registry import Registry, WatchedPage
from ..schemas import Evidence, SourceRecord, utc_now
from ..text import canonical_url, clean, source_id_for
from .http import FetchError, Http


def page_lines(html: str) -> list[str]:
    text = trafilatura.extract(html, include_comments=False, include_tables=True) or ""
    lines = [clean(line) for line in text.splitlines()]
    return [line for line in lines if len(line) >= 30]


def check_page(
    page: WatchedPage, topic: str, previous: str | None, registry: Registry, http: Http
) -> tuple[str, SourceRecord | None]:
    """Return the page's current text, and a source record if passages were added.

    The first visit only stores a baseline: with nothing to compare against, old
    text on the page must not be passed off as news.
    """
    if not http.may_read(page.url):
        raise FetchError("the site could not be reached, or its robots.txt does not allow reading this page")
    lines = page_lines(http.get(page.url).text)
    if not lines:
        raise FetchError("no readable text was found on the page")
    current = "\n".join(lines)
    if previous is None:
        return current, None
    known = set(previous.splitlines())
    added = [line for line in lines if line not in known]
    if not added:
        return current, None

    now = utc_now()
    publisher = registry.publishers[page.publisher]
    text = clean(" ".join(added), 4000)
    return current, SourceRecord(
        source_id=source_id_for(page.url),
        url=canonical_url(page.url),
        title=f"{page.title} (new text on the page)",
        publisher=publisher.name,
        owner=publisher.group,
        source_type=publisher.source_type,
        evidence=Evidence.FULL_TEXT,
        first_seen_at=now,
        retrieved_at=now,
        summary=text,
        text=text,
        topics=[topic],
        collected_by=page.id,
        details={"page_change": True},
    )

"""Reads the full article behind a link, when the site allows it."""

from __future__ import annotations

import re
import threading

import trafilatura

from ..dates import read_timestamp
from ..registry import Registry
from ..schemas import Evidence, SourceRecord, SourceType
from ..text import clean
from . import register
from .http import FetchError, Http

TEXT_LIMIT = 6000  # characters kept per article for the AI model
_PARSING = threading.Semaphore(2)  # a parsed page takes many times its own size in memory, so only two at once
_PUBLISHED = (
    re.compile(r'"datePublished"\s*:\s*"([^"]+)"'),
    re.compile(r'<meta[^>]+(?:property|name)="article:published_time"[^>]+content="([^"]+)"'),
    re.compile(r'<meta[^>]+content="([^"]+)"[^>]+(?:property|name)="article:published_time"'),
)


def read_article(source: SourceRecord, registry: Registry, http: Http, mode: str) -> SourceRecord:
    """Return the record with its text filled in, or unchanged if the page can't be read."""
    if mode == "off" or (mode == "official" and source.source_type is not SourceType.OFFICIAL):
        return source
    if source.evidence in (Evidence.DATA, Evidence.FULL_TEXT) or registry.publisher_of(source.url) is None:
        return source
    if source.collected_by == "federal_register":
        return register.read_document(source, http)
    try:
        if not http.may_read(source.url):
            return source
        response = http.get(source.url, retries=0)
    except FetchError:
        return source
    # A redirect must not lead away from the trusted publishers.
    if registry.publisher_of(str(response.request.url)) is None or "html" not in response.headers.get("content-type", ""):
        return source

    page = response.text
    with _PARSING:
        text = clean(trafilatura.extract(page, include_comments=False, include_tables=True) or "")
    changes: dict = {}
    # Shorter text is usually a cookie notice or a paywall message, not the article.
    if len(text) >= 250 and len(text) > len(source.summary):
        changes = {"text": text[:TEXT_LIMIT], "evidence": Evidence.FULL_TEXT}
        if not source.summary:
            changes["summary"] = clean(text, 300)
    if source.published_at is None:
        found = next((m.group(1) for pattern in _PUBLISHED if (m := pattern.search(page))), None)
        changes["published_at"] = read_timestamp(found)
    return source.model_copy(update=changes)

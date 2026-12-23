"""News searches through the GDELT DOC API.

GDELT returns headlines and links, not article text. `seendate` is when GDELT
found the page, which is not the publication date, so it is kept separately.
"""

from __future__ import annotations

from datetime import UTC, datetime

from ..registry import Registry
from ..schemas import Evidence, SourceRecord, utc_now
from ..text import canonical_url, clean, source_id_for
from .http import FetchError, Http

URL = "https://api.gdeltproject.org/api/v2/doc/doc"


def search(
    query: str, start: datetime, end: datetime, topic: str, search_id: str, registry: Registry, http: Http, limit: int = 100
) -> list[SourceRecord]:
    response = http.get(
        URL,
        params={
            "query": query,
            "mode": "artlist",
            "format": "json",
            "sort": "datedesc",
            "maxrecords": str(limit),
            "startdatetime": f"{start.astimezone(UTC):%Y%m%d%H%M%S}",
            "enddatetime": f"{end.astimezone(UTC):%Y%m%d%H%M%S}",
        },
    )
    try:
        articles = response.json().get("articles", [])
    except ValueError as error:  # GDELT reports problems as plain text
        raise FetchError(f"GDELT said: {clean(response.text, 160) or 'nothing'}") from error

    records, now = [], utc_now()
    for article in articles:
        link, title = article.get("url", ""), clean(article.get("title"))
        publisher = registry.publisher_of(link)
        if not title or publisher is None or not link.startswith(("http://", "https://")):
            continue
        records.append(
            SourceRecord(
                source_id=source_id_for(link),
                url=canonical_url(link),
                title=title,
                publisher=publisher.name,
                owner=publisher.group,
                source_type=publisher.source_type,
                evidence=Evidence.HEADLINE,
                first_seen_at=_seen(article.get("seendate")),
                retrieved_at=now,
                topics=[topic],
                collected_by=f"gdelt:{search_id}",
            )
        )
    return records


def _seen(raw: str | None) -> datetime | None:
    try:
        return datetime.strptime(raw or "", "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    except ValueError:
        return None

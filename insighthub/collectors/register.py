"""Federal Register documents, and the legal status their own fields show."""

from __future__ import annotations

import re
from datetime import date
from zoneinfo import ZoneInfo

from ..dates import read_day, read_timestamp
from ..registry import Registry
from ..schemas import Evidence, LegalStatus, SourceRecord, SourceType, utc_now
from ..text import canonical_url, clean, sentences, source_id_for
from .http import FetchError, Http

URL = "https://www.federalregister.gov/api/v1/documents.json"
PRESIDENTIAL = "Presidential Document"
TEXT_LIMIT = 6000  # characters kept per document for the AI model
EASTERN = ZoneInfo("America/New_York")
FIELDS = (
    "title", "type", "abstract", "document_number", "html_url", "publication_date",
    "effective_on", "action", "dates", "comments_close_on", "agencies",
)  # fmt: skip


def search(term: str, topic: str, since: date, registry: Registry, http: Http) -> list[SourceRecord]:
    params = [
        ("per_page", "40"),
        ("order", "newest"),
        ("conditions[term]", term),
        ("conditions[publication_date][gte]", since.isoformat()),
        *(("fields[]", field) for field in FIELDS),
    ]
    try:
        documents = http.get(URL, params=params).json().get("results", [])
    except ValueError as error:
        raise FetchError("the Federal Register answered with something other than data") from error

    phrase = term.split('"')[1].lower() if '"' in term else term.lower()
    records, now = [], utc_now()
    publisher = registry.publishers["fed_register"]
    numbers = {document.get("document_number") or "" for document in documents}
    for document in documents:
        # "C1-2026-17324" corrects 2026-17324. When both are here, the original tells the story.
        correction = re.match(r"C\d+-(.+)", document.get("document_number") or "")
        if correction and correction.group(1) in numbers:
            continue
        title, abstract = clean(document.get("title")), clean(document.get("abstract"), 2500)
        # The search covers the full text. Skip papers that only mention the phrase in passing.
        # Presidential documents have no abstract to look in: is_about() reads their text later.
        if phrase not in f"{title} {abstract}".lower() and document.get("type") != PRESIDENTIAL:
            continue
        agencies = [a.get("name") or a.get("raw_name", "") for a in document.get("agencies") or []]
        dates = clean(document.get("dates"), 400)
        action = clean(document.get("action"), 200)
        url = canonical_url(document["html_url"])
        records.append(
            SourceRecord(
                source_id=source_id_for(url),
                url=url,
                title=f"Correction: {title}" if correction else title,
                publisher=publisher.name,
                owner=publisher.group,
                source_type=SourceType.OFFICIAL,
                evidence=Evidence.SUMMARY if abstract else Evidence.HEADLINE,
                published_at=read_timestamp(document.get("publication_date"), EASTERN),
                retrieved_at=now,
                summary=" ".join(part for part in (abstract, action, dates) if part),
                topics=[topic],
                collected_by="federal_register",
                details={
                    "document_type": document.get("type") or "",
                    "document_number": document.get("document_number") or "",
                    "action": action,
                    "effective_on": document.get("effective_on"),
                    "comments_close_on": document.get("comments_close_on"),
                    "agencies": [a for a in agencies if a],
                    "phrase": phrase,
                },
            )
        )
    return records


_PAGE = re.compile(r"/documents/(\d{4}/\d{2}/\d{2})/([^/]+)")
_PARAGRAPH = re.compile(r"<(FP|P)\b[^>]*>(.*?)</\1>", re.S)
_ORDER = re.compile(
    r"\b(?:hereby|shall|(?:is|are) (?:therefore )?(?:restricted|suspended|extended|limited|revoked|amended|terminated|established))\b"
)
_SET_PHRASES = re.compile(  # in every proclamation and order
    r"now, therefore|authority vested|applicable law|be construed|right or benefit|costs for publication|witness whereof", re.I
)


def read_document(source: SourceRecord, http: Http) -> SourceRecord:
    """Fill in the document's own words, or return the record unchanged if they can't be read.

    The web page starts with a long notice about the website itself. The XML holds only the document.
    """
    found = _PAGE.search(source.url)
    if source.evidence is Evidence.FULL_TEXT or not found:
        return source
    address = f"https://www.federalregister.gov/documents/full_text/xml/{found.group(1)}/{found.group(2)}.xml"
    try:
        if not http.may_read(address):
            return source
        page = http.get(address, retries=1).text
    except FetchError:
        return source
    presidential = source.details.get("document_type") == PRESIDENTIAL
    paragraphs, length = [], 0
    for match in _PARAGRAPH.finditer(page):
        paragraphs.append(clean(match.group(2)))
        length += len(paragraphs[-1])
        if length > TEXT_LIMIT and not presidential:  # rules can run to hundreds of pages
            break
    text = " ".join(filter(None, paragraphs))
    if len(text) < 200:
        return source
    changes: dict = {"evidence": Evidence.FULL_TEXT}
    if presidential:  # short enough to read whole, which is_about() needs
        changes["details"] = {**source.details, "mentions": _plain_dashes(text).count(source.details.get("phrase", ""))}
    if not source.summary:  # what a presidential document orders says more than its opening words
        orders = [s for s in sentences(text) if len(s) >= 60 and _ORDER.search(s) and not _SET_PHRASES.search(s)]
        changes["summary"] = clean(" ".join(orders[:3]) or text, 1500)
    changes["text"] = f"{source.summary} {text}".strip()[:TEXT_LIMIT]
    return source.model_copy(update=changes)


def _plain_dashes(value: str) -> str:
    return re.sub("[\u2010-\u2014]", "-", value.lower())  # "H\u20131B" is the same visa as "H-1B"


def is_about(source: SourceRecord) -> bool:
    """Is this presidential document about the topic, or does it only mention it once?

    A Labor Day proclamation can name a visa in passing.
    """
    phrase = source.details.get("phrase", "")
    if phrase in _plain_dashes(source.title):
        return True
    if "mentions" in source.details:
        return source.details["mentions"] >= 3
    return bool(re.search(r"visa|immigra|alien|entry|foreign (?:national|student|worker)", source.title, re.I))  # its text could not be read


def legal_status(details: dict, today: date) -> tuple[LegalStatus, str]:
    """Status from the document's own type and dates. No AI is involved here."""
    kind, action = details.get("document_type", ""), details.get("action", "").lower()
    effective = read_day(details.get("effective_on"))
    if "withdraw" in action:
        return LegalStatus.WITHDRAWN, "The document's action line says it is a withdrawal."
    if kind == "Proposed Rule":
        return LegalStatus.PROPOSED, "Published in the Federal Register as a proposed rule. It is not law."
    if kind == "Rule":
        if "delay" in action or "postpone" in action:
            return LegalStatus.DELAYED, "The document delays an effective date."
        if effective is None:
            return LegalStatus.FINALIZED, "Published as a final rule. The record gives no effective date, so read the document."
        if effective > today:
            return LegalStatus.FINALIZED, f"Final rule. It takes effect on {effective.day} {effective:%B %Y}."
        return LegalStatus.EFFECTIVE, f"Final rule, in effect since {effective.day} {effective:%B %Y}."
    if kind == "Presidential Document":
        return LegalStatus.NOTICE, "Presidential document. Its own text says when and how it applies."
    return LegalStatus.NOTICE, "Published as a notice, which informs or asks for comment."

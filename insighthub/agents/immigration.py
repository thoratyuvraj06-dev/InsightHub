"""Agent 4: US immigration, with a focus on F-1 and H-1B.

Whether a rule is proposed, final or in effect is read from the Federal Register's
own fields. The AI model can explain a rule but cannot change its status.
"""

from __future__ import annotations

import re
from datetime import timedelta

from ..collectors import articles, register
from ..collectors.http import FetchError
from ..dates import read_day
from ..grouping import StoryGroup
from ..schemas import (
    AgentName,
    Finding,
    ImmigrationDetails,
    ImmigrationStoryDraft,
    LegalStatus,
    Level,
    SourceRecord,
    SourceType,
)
from ..services import Services
from .base import AgentTask, Collected, SpecialistAgent

TOPIC_WORDS = (
    ("F-1 and OPT", re.compile(r"\bF-1\b|\bF1 (?:visa|student|status)|\bOPT\b|\bCPT\b|\bSEVIS\b|\bSEVP\b|practical training|international student|student visa|Exchange Visitor", re.I)),
    ("H-1B", re.compile(r"\bH-?1B1?\b|specialty occupation|prevailing wage|labor condition application|cap registration", re.I)),
    ("Visas and consulates", re.compile(r"visa (?:interview|appointment|fee|bond|application|processing|bulletin|issuance)|consula|embass|nonimmigrant visa", re.I)),
)  # fmt: skip
_IN_THE_US = re.compile(
    r"\b(?:US|USA|America|American|USCIS|SEVIS|SEVP|DHS|ICE|OPT|CPT|F-1|H-?1B|Trump|Congress|State Department)\b|\bU\.S\.|United States"
)
_COURT = re.compile(r"\b(court|judge|lawsuit|injunction|litigation|sued|suit|plaintiffs?)\b", re.I)
_BLOCKED = re.compile(
    r"\b(block(?:ed|s|ing)?|injunction|stay(?:ed)?|halt(?:ed|s)?|vacat(?:ed|es)|struck down|set aside|paused?)\b", re.I
)

NOTICE = (
    "General information, not legal advice. How a rule applies depends on your own case: "
    "ask your school's international office (DSO) or an immigration attorney before acting."
)


class ImmigrationAgent(SpecialistAgent):
    name = AgentName.IMMIGRATION
    draft_model = ImmigrationStoryDraft
    look_back_days = 14
    brief = """\
You cover US immigration for students and workers: F-1 status, CPT, OPT, STEM OPT and SEVIS; H-1B registration, lottery,
wages, filing and employer duties; visa interviews and consular processing.
Say exactly what changed. Never describe a proposed rule as if it were law. Give dates only as the sources state them.
Say who it applies to and what it means in practice. Set case_by_case to true if the effect depends on a person's own
situation. Set court_action only if a source reports a lawsuit or a court order, and cite that source."""

    def collect(self, task: AgentTask, services: Services) -> Collected:
        collected = super().collect(task, services)
        collected.sources = [s for s in collected.sources if _is_relevant(s)]
        for source in collected.sources:
            source.topics = [topic_of(source)]
        self.add_pages(collected, task, services)

        since = services.today() - timedelta(days=services.registry.federal_register.days_back)
        documents: dict[str, SourceRecord] = {}
        for search in services.registry.federal_register.searches:
            try:
                for record in register.search(search.term, search.topic, since, services.registry, services.http):
                    documents.setdefault(record.source_id, record)
            except FetchError as error:
                collected.gaps.append(f"Federal Register search for {search.term}: {error}")
        for record in list(documents.values()):
            if record.details["document_type"] != register.PRESIDENTIAL:
                continue
            read = services.cache.get(
                f"article:{record.source_id}",
                lambda r=record: articles.read_article(r, services.registry, services.http, services.settings.read_articles),
            )
            if register.is_about(read):
                documents[record.source_id] = read
            else:
                del documents[record.source_id]
        collected.sources += list(documents.values())
        return collected

    def must_keep(self, group: StoryGroup) -> bool:
        """Every rule and proposed rule goes in the tracker, even in a busy week."""
        return any(s.details.get("document_type") in ("Rule", "Proposed Rule", "Presidential Document") for s in group.sources)

    def add_details(
        self,
        finding: Finding,
        draft: ImmigrationStoryDraft | None,
        sources: list[SourceRecord],
        task: AgentTask,
        services: Services,
    ) -> Finding:
        document = next((s for s in sources if s.collected_by == "federal_register"), None)
        official = document or next((s for s in sources if s.source_type is SourceType.OFFICIAL), None)
        if document:
            status, reason = register.legal_status(document.details, services.today())
            finding.event_date = document.published_at.astimezone(services.settings.timezone).date()
            if draft is None:  # without AI, the kind of document decides how important it is
                ranks = {"Rule": Level.HIGH, "Proposed Rule": Level.MEDIUM, "Presidential Document": Level.HIGH}
                finding.importance = ranks.get(document.details.get("document_type"), Level.LOW)
        elif official:
            status, reason = LegalStatus.NOTICE, f"Announced by {official.publisher}. No rule text was found for it."
        else:
            status, reason = LegalStatus.UNCLEAR, "No official source was found. Treat it as unconfirmed."

        fields = document.details if document else {}
        details = ImmigrationDetails(
            status=status,
            status_reason=reason,
            effective_date=read_day(fields.get("effective_on")),
            comment_deadline=read_day(fields.get("comments_close_on")),
            official_source_id=official.source_id if official else None,
            document_number=fields.get("document_number") or None,
        )
        if draft:
            details.who_is_affected = draft.who_is_affected.strip()
            details.case_by_case = draft.case_by_case
            _add_court_action(details, draft, sources)
        finding.immigration = details
        return finding


def topic_of(source: SourceRecord) -> str:
    text = f"{source.title} {source.summary}"
    return next((topic for topic, pattern in TOPIC_WORDS if pattern.search(text)), "Other immigration")


def _is_relevant(source: SourceRecord) -> bool:
    """USCIS news is all kept. Broader feeds only count when they mention these topics, and the United States."""
    if source.collected_by == "uscis_all":
        return True
    abroad = source.source_type is SourceType.NEWS and not _IN_THE_US.search(f"{source.title} {source.summary}")
    return topic_of(source) != "Other immigration" and not abroad


def _add_court_action(details: ImmigrationDetails, draft: ImmigrationStoryDraft, sources: list[SourceRecord]) -> None:
    """Accept a court status only if a cited source really talks about a court."""
    if draft.court_action == "none_mentioned":
        return
    cited = [sources[int(label[1:]) - 1] for label in draft.court_action_source_ids if _is_label(label, len(sources))]
    for source in cited:
        if not _COURT.search(source.body):
            continue
        if draft.court_action == "blocked" and _BLOCKED.search(source.body):
            details.status = LegalStatus.BLOCKED
            details.status_reason = f"{source.publisher} reports a court order against it. {details.status_reason}"
        else:
            details.status = LegalStatus.LITIGATION
            details.status_reason = f"{source.publisher} reports a legal challenge. {details.status_reason}"
        return


def _is_label(label: str, count: int) -> bool:
    return label[:1] == "S" and label[1:].isdigit() and 1 <= int(label[1:]) <= count

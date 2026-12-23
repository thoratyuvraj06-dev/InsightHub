"""The common report format that every agent uses.

Two families of models live here:

* The report format (SourceRecord, Claim, Finding, AgentReport, IntelligenceReport).
  These are what gets stored, checked and shown.
* The "Draft" models at the bottom. These are the only shapes the AI model may
  return. A draft never contains a URL, a publisher or a publication date: the
  model can only point at a source ID, and the code fills in the rest from the
  source that was really collected.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# ---------------------------------------------------------------- vocabulary


class AgentName(StrEnum):
    SPORTS = "sports"
    POLITICAL = "political"
    FINANCIAL = "financial"
    IMMIGRATION = "immigration"
    DAILY_NEWS = "daily_news"
    ADDITIONAL = "additional"

    @property
    def label(self) -> str:
        return AGENT_TITLES[self]


AGENT_TITLES = {
    "sports": "Sports Intelligence Agent",
    "political": "Political Intelligence Agent",
    "financial": "Financial Intelligence Agent",
    "immigration": "Immigration Intelligence Agent",
    "daily_news": "Daily News Intelligence Agent",
    "additional": "Additional Intelligence Agent",
}


# The topics each agent files its findings under.
TOPICS: dict[AgentName, tuple[str, ...]] = {
    AgentName.SPORTS: ("Cricket", "Football"),
    AgentName.POLITICAL: ("Indian politics", "Indian state politics", "Global politics"),
    AgentName.FINANCIAL: (
        "Stock markets",
        "Central banks and interest rates",
        "Inflation and jobs",
        "Oil, gold and currencies",
        "Trade and tariffs",
        "Cross-market impact",
    ),
    AgentName.IMMIGRATION: ("F-1 and OPT", "H-1B", "Visas and consulates", "Other immigration"),
    AgentName.DAILY_NEWS: (
        "National: India",
        "National: United States",
        "International",
        "Politics",
        "Economy",
        "Technology",
        "Business",
        "Environment and science",
        "Public policy",
        "Emergencies and disasters",
    ),
    AgentName.ADDITIONAL: (
        "Technology and AI",
        "Business",
        "Science and research",
        "Health",
        "Environment",
        "Education",
        "Cybersecurity",
    ),
}


class Kind(StrEnum):
    FACT = "FACT"  # a verified factual statement
    ANALYSIS = "ANALYSIS"  # an evidence-based interpretation
    FORECAST = "FORECAST"  # a possible future scenario, not a confirmed fact


class Level(StrEnum):
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class SourceType(StrEnum):
    OFFICIAL = "Official source"
    DATA = "Data provider"
    RESEARCH = "Research institution"
    NEWS = "News organization"


class Evidence(StrEnum):
    """How much of the source was actually read."""

    FULL_TEXT = "Article text"
    SUMMARY = "Publisher's summary"
    DATA = "Data record"
    HEADLINE = "Headline only"


class Basis(StrEnum):
    """Who stands behind a factual claim. Keeps statements, reports and allegations apart."""

    OFFICIAL_STATEMENT = "official_statement"
    NEWS_REPORT = "news_report"
    ALLEGATION = "allegation"
    DATA = "data"


class Verdict(StrEnum):
    SUPPORTED = "supported"
    REWORDED = "reworded"  # kept, but cut back to what the source says
    RULES_ONLY = "rules_only"  # passed the rule checks, no AI check was run
    REMOVED = "removed"


class LegalStatus(StrEnum):
    PROPOSED = "Proposed"
    FINALIZED = "Finalized, not yet in effect"
    EFFECTIVE = "In effect"
    BLOCKED = "Blocked by a court"
    LITIGATION = "Under litigation"
    WITHDRAWN = "Withdrawn"
    DELAYED = "Effective date delayed"
    NOTICE = "Notice or guidance"
    UNCLEAR = "Status not confirmed"


# ---------------------------------------------------------------- time window


class Window(BaseModel):
    """The period a report covers, in the reporting timezone."""

    model_config = ConfigDict(frozen=True)

    start: datetime
    end: datetime
    label: str

    @classmethod
    def for_day(cls, day: date, tz: ZoneInfo, label: str | None = None) -> Window:
        start = datetime(day.year, day.month, day.day, tzinfo=tz)
        following = day + timedelta(days=1)
        end = datetime(following.year, following.month, following.day, tzinfo=tz)
        return cls(start=start, end=end, label=label or f"{day:%d %B %Y}")

    @classmethod
    def last_days(cls, days: int, now: datetime, tz: ZoneInfo) -> Window:
        local = now.astimezone(tz)
        first = local.date() - timedelta(days=days - 1)
        start = datetime(first.year, first.month, first.day, tzinfo=tz)
        return cls(start=start, end=local, label=f"{first:%d %b} to {local:%d %b %Y}")

    @property
    def first_day(self) -> date:
        return self.start.date()

    @property
    def last_day(self) -> date:
        return (self.end - timedelta(microseconds=1)).date()

    def holds(self, day: date) -> bool:
        return self.first_day <= day <= self.last_day


# ---------------------------------------------------------------- sources


class SourceRecord(BaseModel):
    """One thing that was really fetched. Source IDs are derived from the URL."""

    source_id: str
    url: str
    title: str
    publisher: str
    owner: str  # outlets with the same owner do not count as independent
    source_type: SourceType
    evidence: Evidence
    published_at: datetime | None = None
    first_seen_at: datetime | None = None  # when an index or page check first saw it
    retrieved_at: datetime
    summary: str = ""
    text: str = Field(default="", exclude=True)  # used during the run, never stored
    topics: list[str] = Field(default_factory=list)
    collected_by: str = ""
    details: dict = Field(default_factory=dict)  # e.g. Federal Register fields

    @field_validator("url")
    @classmethod
    def _web_address_only(cls, value: str) -> str:
        if not value.startswith(("https://", "http://")):
            raise ValueError("a source needs a web address")
        return value

    @property
    def body(self) -> str:
        """Everything this source can be used as evidence for."""
        summary = "" if self.summary.rstrip("…") in self.text else self.summary
        return "\n".join(part for part in (self.title, self.text, summary) if part)

    @property
    def has_more_than_headline(self) -> bool:
        return self.evidence is not Evidence.HEADLINE


# ---------------------------------------------------------------- findings


class Support(BaseModel):
    source_id: str
    quote: str = ""  # the words in the source that back the claim


class Claim(BaseModel):
    """One sentence, labeled and tied to its sources."""

    text: str
    part: Literal["what", "why", "impact", "outlook"]
    kind: Kind
    basis: Basis | None = None
    source_ids: list[str] = Field(min_length=1)
    verdict: Verdict = Verdict.RULES_ONLY
    support: list[Support] = Field(default_factory=list)
    independent_outlets: int = 1

    @model_validator(mode="after")
    def _label_matches_part(self) -> Claim:
        expected = {"what": Kind.FACT, "why": Kind.FACT, "impact": Kind.ANALYSIS, "outlook": Kind.FORECAST}
        if self.kind is not expected[self.part]:
            raise ValueError(f"a claim in '{self.part}' must be labeled {expected[self.part]}")
        return self

    @property
    def label(self) -> str:
        """The word shown next to the sentence. An accusation is never shown as a fact."""
        return "Allegation" if self.basis is Basis.ALLEGATION else self.kind.value.title()

    @property
    def standing(self) -> str:
        """Who stands behind this sentence. Empty for analysis and forecasts.

        An official statement stays an official statement however many papers
        repeat it: that shows it was said, not that it is true.
        """
        if self.kind is not Kind.FACT:
            return ""
        if self.basis is Basis.ALLEGATION:
            return "Not confirmed"
        if self.basis is Basis.OFFICIAL_STATEMENT:
            return "Official statement"
        if self.basis is Basis.DATA:
            return "Data"
        if self.independent_outlets >= 2:
            return f"Independently verified by {self.independent_outlets} outlets"
        return "Reported by one outlet"


class ConflictVersion(BaseModel):
    text: str
    source_ids: list[str] = Field(min_length=1)


class Conflict(BaseModel):
    point: str
    versions: list[ConflictVersion] = Field(min_length=2)


class ImmigrationDetails(BaseModel):
    status: LegalStatus
    status_reason: str
    effective_date: date | None = None
    comment_deadline: date | None = None
    who_is_affected: str = ""
    official_source_id: str | None = None
    document_number: str | None = None
    case_by_case: bool = True


class Finding(BaseModel):
    """One story in the standard reporting format."""

    finding_id: str
    agent_name: AgentName
    topic_category: str
    classification: Kind
    headline: str
    description: str
    event_date: date | None = None
    event_date_note: str = ""
    publication_date: datetime | None = None
    publisher: str
    original_url: str
    source_type: SourceType
    confidence: Level
    confidence_reason: str = ""
    immediate_impact: str = ""
    future_implications: str = ""
    affected: list[str] = Field(default_factory=list)
    importance: Level
    source_ids: list[str] = Field(min_length=1)
    last_retrieved_at: datetime

    claims: list[Claim] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    places: list[str] = Field(default_factory=list)  # Indian states and union territories
    immigration: ImmigrationDetails | None = None
    also_found_by: list[AgentName] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    # "data": sentences built by code from a data provider's numbers.
    # "publisher": the publisher's own summary, unchanged. "ai": written by the AI model.
    written_by: Literal["ai", "data", "publisher"] = "ai"

    @model_validator(mode="after")
    def _claims_use_listed_sources(self) -> Finding:
        listed = set(self.source_ids)
        for claim in self.claims:
            if not set(claim.source_ids) <= listed:
                raise ValueError("a claim cites a source that the finding does not list")
        return self

    def part(self, name: str) -> list[Claim]:
        return [claim for claim in self.claims if claim.part == name]

    def refresh_text(self) -> None:
        """Rebuild the text fields from the claims that are still standing."""
        self.description = " ".join(c.text for c in self.claims if c.part in ("what", "why"))
        self.immediate_impact = " ".join(c.text for c in self.part("impact"))
        self.future_implications = " ".join(c.text for c in self.part("outlook"))


# ---------------------------------------------------------------- structured data


class MarketSnapshot(BaseModel):
    symbol: str
    name: str
    group: str  # "Index", "Commodity", "Currency" or "Economy"
    region: str
    value: float
    previous_close: float | None
    change_pct: float | None
    unit: str = ""
    trading_date: date
    as_of: datetime | None = None
    session: str = ""  # "Closed" or "Market open"
    source_id: str


class MarketLink(BaseModel):
    """How two markets have moved together. A measurement, not a cause."""

    first: str
    second: str
    lag_days: int  # 0 = same day, 1 = second market one trading day later
    correlation: float
    observations: int
    start: date
    end: date
    source_ids: list[str] = Field(min_length=1)


class Match(BaseModel):
    sport: Literal["Cricket", "Football"]
    competition: str
    home: str
    away: str
    starts_at: datetime | None
    status: str
    score: str = ""
    finished: bool = False
    source_id: str


class TableRow(BaseModel):
    competition: str
    position: int
    team: str
    played: int
    won: int
    drawn: int
    lost: int
    goal_difference: int
    points: int
    source_id: str


# ---------------------------------------------------------------- reports


class CheckRecord(BaseModel):
    """One line in the verification log."""

    finding_id: str
    headline: str
    claim: str
    action: Literal["kept", "reworded", "removed", "note"]
    reason: str
    source_ids: list[str] = Field(default_factory=list)


class AgentReport(BaseModel):
    """What a specialist hands to the Main Agent."""

    agent: AgentName
    ok: bool = True
    sources: list[SourceRecord] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    markets: list[MarketSnapshot] = Field(default_factory=list)
    market_links: list[MarketLink] = Field(default_factory=list)
    matches: list[Match] = Field(default_factory=list)
    tables: list[TableRow] = Field(default_factory=list)
    checks: list[CheckRecord] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)  # evidence that could not be collected
    items_collected: int = 0
    places_seen: dict[str, int] = Field(default_factory=dict)  # collected items per Indian state

    @model_validator(mode="after")
    def _every_source_id_resolves(self) -> AgentReport:
        known = {source.source_id for source in self.sources}
        used: set[str] = set()
        for finding in self.findings:
            used.update(finding.source_ids)
        for group in (self.markets, self.matches, self.tables):
            used.update(row.source_id for row in group)
        for link in self.market_links:
            used.update(link.source_ids)
        missing = used - known
        if missing:
            raise ValueError(f"source IDs without a source record: {sorted(missing)}")
        return self


class SummaryPoint(BaseModel):
    text: str
    kind: Kind
    finding_ids: list[str] = Field(min_length=1)


class IntelligenceReport(BaseModel):
    """The Main Agent's consolidated report."""

    run_id: str
    title: str
    question: str | None = None
    window: Window
    timezone: str
    generated_at: datetime
    ai_used: bool
    agents: list[AgentName]
    summary: list[SummaryPoint] = Field(default_factory=list)
    connections: list[SummaryPoint] = Field(default_factory=list)
    watch_next: list[SummaryPoint] = Field(default_factory=list)
    not_answered: list[str] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    undated: list[str] = Field(default_factory=list)  # finding IDs with no event date
    sources: list[SourceRecord] = Field(default_factory=list)
    markets: list[MarketSnapshot] = Field(default_factory=list)
    market_links: list[MarketLink] = Field(default_factory=list)
    matches: list[Match] = Field(default_factory=list)
    tables: list[TableRow] = Field(default_factory=list)
    checks: list[CheckRecord] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    items_collected: dict[AgentName, int] = Field(default_factory=dict)
    places_seen: dict[str, int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _everything_resolves(self) -> IntelligenceReport:
        source_ids = {source.source_id for source in self.sources}
        finding_ids = {finding.finding_id for finding in self.findings}
        for finding in self.findings:
            if not set(finding.source_ids) <= source_ids:
                raise ValueError(f"finding {finding.finding_id} cites a source that is not in the report")
        for point in (*self.summary, *self.connections, *self.watch_next):
            if not set(point.finding_ids) <= finding_ids:
                raise ValueError("a summary line cites a finding that is not in the report")
        return self

    def source(self, source_id: str) -> SourceRecord:
        return next(s for s in self.sources if s.source_id == source_id)

    def finding(self, finding_id: str) -> Finding:
        return next(f for f in self.findings if f.finding_id == finding_id)


def utc_now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------- drafts from the AI model
# Strict structured outputs need every field present, so there are no defaults
# here. Optional values are written as "X | None".


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlanDraft(Draft):
    agents: list[AgentName] = Field(description="Specialists needed to answer the question. Only the relevant ones.")
    period: Literal["yesterday", "today", "this_week", "latest"] = Field(
        description="The time the question is about. Use 'latest' when no time is given."
    )
    topics: list[str] = Field(description="Topics from the list that the question is about. Empty if it is broad.")
    states: list[str] = Field(description="Indian states or union territories the question names. Usually empty.")
    search_terms: list[str] = Field(
        description="Up to 3 short phrases to search news coverage for, taken from the question. Empty if it is broad."
    )
    whole_briefing: bool = Field(description="True only if the person wants a complete briefing on everything.")


class TriagePick(Draft):
    item: str = Field(description="The item ID, for example I7.")
    topic: str = Field(description="One topic from the list.")
    importance: Level
    same_event_as: list[str] = Field(description="Other item IDs that report the very same event.")


class TriageDraft(Draft):
    picks: list[TriagePick]


class ClaimDraft(Draft):
    text: str = Field(description="One short sentence.")
    source_ids: list[str] = Field(description="IDs of the sources whose text supports this sentence.")


class FactDraft(ClaimDraft):
    basis: Literal["official_statement", "news_report", "allegation"] = Field(
        description=(
            "official_statement: something a government, court, regulator, company or body said or published. "
            "news_report: something a news organization reports as having happened. "
            "allegation: an accusation or disputed claim that is not confirmed."
        )
    )


class ConflictVersionDraft(Draft):
    text: str
    source_ids: list[str]


class ConflictDraft(Draft):
    point: str = Field(description="What the sources disagree about.")
    versions: list[ConflictVersionDraft]


class StoryDraft(Draft):
    headline: str = Field(description="A plain, neutral headline. No more than the sources support.")
    topic: str = Field(description="One topic from the list.")
    event_date: str | None = Field(description="YYYY-MM-DD, the day the event happened. Null if the sources do not say.")
    event_date_words: str | None = Field(description="The exact words in a source that show the event date.")
    facts: list[FactDraft] = Field(description="What happened. Two or three short sentences.")
    why: list[FactDraft] = Field(description="Why it happened, only if a source says why. Otherwise empty.")
    impact: list[ClaimDraft] = Field(description="What it means now, reasoned from the facts. One or two sentences.")
    outlook: list[ClaimDraft] = Field(description="What could happen next, worded as a possibility. May be empty.")
    affected: list[str] = Field(description="People, industries, countries or regions affected.")
    importance: Level
    conflicts: list[ConflictDraft] = Field(description="Points where the sources disagree. Usually empty.")


class ImmigrationStoryDraft(StoryDraft):
    who_is_affected: str = Field(description="Who this applies to, in one sentence, from the sources.")
    court_action: Literal["none_mentioned", "under_litigation", "blocked"] = Field(
        description="Only if a source says a lawsuit is pending or a court has blocked it."
    )
    court_action_source_ids: list[str]
    case_by_case: bool = Field(description="True if the effect depends on a person's own situation.")


class CrossMarketSection(Draft):
    facts: list[ClaimDraft] = Field(description="What the sources show. One or two short sentences.")
    analysis: list[ClaimDraft] = Field(
        description="How one could affect the other, through which channel. Worded as could, may or tends to."
    )
    outlook: list[ClaimDraft] = Field(description="What to watch, worded as a possibility. May be empty.")


class CrossMarketDraft(Draft):
    us_markets_and_india: CrossMarketSection = Field(description="How US market moves could affect Indian markets.")
    oil_and_india: CrossMarketSection = Field(description="How crude oil price changes could affect India.")
    rates_and_world_markets: CrossMarketSection = Field(
        description="How interest rate decisions could influence international markets."
    )
    geopolitics_and_trade: CrossMarketSection = Field(
        description="How geopolitical developments could affect global investment and trade."
    )


class ClaimCheck(Draft):
    claim: str = Field(description="The claim ID, for example C3.")
    verdict: Literal["supported", "partly", "not_supported", "contradicted"]
    supporting_sources: list[str] = Field(description="IDs of every source given whose text supports the claim.")
    quotes: list[str] = Field(description="For each supporting source, the exact words that show it. Under 25 words each.")
    problem: str = Field(description="If not fully supported, what is missing or wrong, in a few plain words. Else empty.")
    rewrite: str | None = Field(description="If partly supported, the claim cut back to only what the sources say.")


class CheckDraft(Draft):
    checks: list[ClaimCheck]


class PointDraft(Draft):
    text: str
    finding_ids: list[str]


class ReportDraft(Draft):
    summary: list[PointDraft] = Field(description="The answer, or the main developments. Most important first.")
    connections: list[PointDraft] = Field(description="Evidence-based links between findings from different topics.")
    watch_next: list[PointDraft] = Field(description="What could happen next, worded as a possibility.")
    not_answered: list[str] = Field(description="Parts of the question the findings do not answer. Usually empty.")

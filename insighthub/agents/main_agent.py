"""The Main Agent: understands the question, assigns specialists, and writes the final report."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from pydantic import BaseModel

from ..grouping import MAX_DAYS_APART
from ..india import match_region, regions_in
from ..llm import LLMError
from ..schemas import (
    TOPICS,
    AgentName,
    AgentReport,
    CheckRecord,
    Evidence,
    Finding,
    IntelligenceReport,
    Kind,
    Level,
    PlanDraft,
    PointDraft,
    ReportDraft,
    SourceRecord,
    SummaryPoint,
    Window,
)
from ..services import Services
from ..text import similarity_matrix
from .base import AgentTask
from .verification import check_points

SAME_STORY = 0.3  # a little stricter than grouping.SAME_EVENT, because whole findings are merged
_RANK = {Level.HIGH: 0, Level.MEDIUM: 1, Level.LOW: 2}


class Request(BaseModel):
    question: str | None = None  # None = the daily briefing
    day: date | None = None  # a specific day instead of yesterday
    agents: list[AgentName] = []  # only these specialists make the briefing. Empty = all of them.


class Plan(BaseModel):
    agents: list[AgentName]
    window: Window
    published_until: datetime
    topics: list[str] = []
    states: list[str] = []
    search_terms: list[str] = []


PLANNING_RULES = """\
You are the Main Agent of an intelligence platform. Read the question and decide which specialists should answer it.

Specialists and their topics
{specialists}

- Choose every specialist the question needs, and no others. Questions that link two areas need both.
- "How does X affect markets or trade" needs the financial specialist. "What happened yesterday" needs daily_news, plus
  political if it asks about a country.
- topics: only topics from the lists above, and only if the question is limited to them.
- search_terms: names or phrases from the question that are worth searching for. Never invent any."""

REPORT_RULES = """\
You are the Main Agent of an intelligence platform. You write the final report from findings that have been verified.

Rules
1. Use only the findings given. Cite the finding ID for every line.
2. summary: {task} Four to eight lines, one or two sentences each, most important first. Say plainly what happened.
3. connections: links between findings from different topics. Say "could", "may" or "is linked in the reporting to".
   State a cause as fact only if a finding says so. Cite both findings. Leave it empty if there is no real link.
4. watch_next: what could happen next, as a possibility, based on the findings.
5. not_answered: any part of the question the findings do not cover.
6. Copy numbers, names and dates exactly. Keep "said" and "alleged": do not turn a statement or an accusation into a fact.
7. Neutral, plain English. No advice to buy or sell, and no legal advice."""


class MainAgent:
    # ------------------------------------------------------------ 1. plan

    def plan(self, request: Request, services: Services) -> Plan:
        now, zone = services.now(), services.settings.timezone
        today = now.astimezone(zone).date()
        if request.question is None:
            day = request.day or today - timedelta(days=1)
            window = Window.for_day(day, zone)
            until = now if day >= today - timedelta(days=1) else window.end + timedelta(days=1)
            chosen = [agent for agent in AgentName if agent in request.agents] or list(AgentName)
            return Plan(agents=chosen, window=window, published_until=until)

        draft = None
        if services.ai:
            try:
                draft = self._plan_with_ai(request.question, services)
            except LLMError as error:
                services.tell(f"Main Agent: planning by keywords instead. {error}")
        if draft is None or not draft.agents:
            draft = plan_by_keywords(request.question)
        agents = list(AgentName) if draft.whole_briefing else list(dict.fromkeys(draft.agents))

        if request.day:
            window = Window.for_day(request.day, zone)
        elif draft.period == "yesterday" or draft.whole_briefing:
            window = Window.for_day(today - timedelta(days=1), zone)
        else:
            days = {"today": 1, "this_week": 7, "latest": 3}[draft.period]
            window = Window.last_days(days, now, zone)
        allowed = {topic for agent in agents for topic in TOPICS[agent]}
        return Plan(
            agents=agents,
            window=window,
            published_until=min(now, window.end + timedelta(days=1)),
            topics=[t for t in draft.topics if t in allowed],
            states=list(dict.fromkeys(filter(None, (match_region(s) for s in draft.states)))),
            search_terms=[t.strip()[:60].replace('"', "") for t in draft.search_terms if t.strip()][:3],
        )

    def _plan_with_ai(self, question: str, services: Services) -> PlanDraft:
        listing = "\n".join(f"- {agent.value}: {' | '.join(TOPICS[agent])}" for agent in AgentName)
        today = services.now().astimezone(services.settings.timezone)
        return services.ai.ask(
            PlanDraft, PLANNING_RULES.format(specialists=listing), f"TODAY: {today:%A %d %B %Y}\nQUESTION: {question}"
        )

    def task_for(self, agent: AgentName, plan: Plan, question: str | None) -> AgentTask:
        return AgentTask(
            window=plan.window,
            published_until=plan.published_until,
            question=question,
            topics=[t for t in plan.topics if t in TOPICS[agent]],
            states=plan.states if agent is AgentName.POLITICAL else [],
            search_terms=plan.search_terms,
        )

    # ------------------------------------------------------------ 2. merge

    def merge(
        self, reports: list[AgentReport], services: Services
    ) -> tuple[list[Finding], dict[str, SourceRecord], list[CheckRecord]]:
        """Join the same story found by several agents. The specialist's version is kept."""
        sources: dict[str, SourceRecord] = {}
        for report in reports:
            for source in report.sources:
                held = sources.get(source.source_id)
                if held is None or (source.evidence is Evidence.FULL_TEXT and held.evidence is not Evidence.FULL_TEXT):
                    sources[source.source_id] = source

        order = [
            AgentName.IMMIGRATION, AgentName.FINANCIAL, AgentName.POLITICAL, AgentName.SPORTS,
            AgentName.ADDITIONAL, AgentName.DAILY_NEWS,
        ]  # fmt: skip
        findings = sorted((f for r in reports for f in r.findings), key=lambda f: order.index(f.agent_name))
        stories = [f for f in findings if f.written_by != "data" and f.classification is Kind.FACT]
        kept: list[Finding] = [f for f in findings if f not in stories]
        checks = [check for report in reports for check in report.checks]

        similar = similarity_matrix([f.headline for f in stories], [f.description for f in stories]) if stories else None
        absorbed: set[int] = set()
        for i, story in enumerate(stories):
            if i in absorbed:
                continue
            for j in range(i + 1, len(stories)):
                other = stories[j]
                if j in absorbed or not _same_story(story, other, float(similar[i, j])):
                    continue
                absorbed.add(j)
                story.source_ids += [s for s in other.source_ids if s not in story.source_ids]
                if other.agent_name is not story.agent_name and other.agent_name not in story.also_found_by:
                    story.also_found_by.append(other.agent_name)
                if _RANK[other.importance] < _RANK[story.importance]:
                    story.importance = other.importance
                if story.event_date is None and other.event_date:
                    story.event_date, story.event_date_note = other.event_date, other.event_date_note
                story.conflicts += other.conflicts
                checks.append(
                    CheckRecord(
                        finding_id=story.finding_id,
                        headline=story.headline,
                        claim=other.headline,
                        action="note",
                        reason=f"The same story from the {other.agent_name.label} was merged into this one.",
                    )
                )
            kept.append(story)
        if absorbed:
            services.tell(f"Main Agent: merged {len(absorbed)} duplicate stories")
        return kept, sources, checks

    # ------------------------------------------------------------ 3. report

    def write_report(
        self,
        run_id: str,
        request: Request,
        plan: Plan,
        reports: list[AgentReport],
        findings: list[Finding],
        sources: dict[str, SourceRecord],
        checks: list[CheckRecord],
        services: Services,
    ) -> IntelligenceReport:
        findings, late = _keep_to_the_day(findings, plan.window) if request.question is None else (findings, [])
        checks = checks + late
        findings.sort(key=_display_order)
        renamed = {finding.finding_id: f"F{number}" for number, finding in enumerate(findings, start=1)}
        for finding in findings:
            finding.finding_id = renamed[finding.finding_id]
        for check in checks:
            check.finding_id = renamed.get(check.finding_id, "")

        gaps = [f"{report.agent.label}: {gap}" for report in reports for gap in report.gaps]
        summary, connections, watch, not_answered, ai_used = [], [], [], [], False
        if services.ai and findings:
            try:
                summary, connections, watch, not_answered = self._summarize(request, plan, findings, checks, services)
                ai_used = True
            except LLMError as error:
                gaps.insert(0, f"Main Agent: the summary lists headlines only. {error}")
        if not summary:
            summary = [
                SummaryPoint(text=f.headline.rstrip(".") + ".", kind=f.classification, finding_ids=[f.finding_id])
                for f in findings
                if f.written_by != "data"
            ][:8]
        if services.llm is None:
            gaps.insert(0, "AI is off, because there is no OpenAI key. Stories are shown in the publishers' own words.")
        elif not services.llm.usable:
            gaps.insert(0, f"AI stopped during this run: {services.llm.stopped_because}")
        if request.question and not any(f.written_by != "data" for f in findings):
            not_answered.append("No story in the sources checked answers this question. It could not be verified.")

        used = {source_id for finding in findings for source_id in finding.source_ids}
        for report in reports:
            used |= {row.source_id for group in (report.markets, report.matches, report.tables) for row in group}
            used |= {source_id for link in report.market_links for source_id in link.source_ids}
        places: dict[str, int] = {}
        for report in reports:
            for place, count in report.places_seen.items():
                places[place] = places.get(place, 0) + count

        return IntelligenceReport(
            run_id=run_id,
            title=request.question or f"Daily intelligence briefing, {plan.window.label}",
            question=request.question,
            window=plan.window,
            timezone=services.settings.timezone.key,
            generated_at=services.now(),
            ai_used=ai_used or any(f.written_by == "ai" for f in findings),
            agents=plan.agents,
            summary=summary,
            connections=connections,
            watch_next=watch,
            not_answered=not_answered,
            findings=findings,
            undated=[f.finding_id for f in findings if f.agent_name is AgentName.DAILY_NEWS and f.event_date is None],
            sources=[source for source_id, source in sources.items() if source_id in used],
            markets=[row for report in reports for row in report.markets],
            market_links=[row for report in reports for row in report.market_links],
            matches=[row for report in reports for row in report.matches],
            tables=[row for report in reports for row in report.tables],
            checks=checks,
            gaps=gaps,
            items_collected={report.agent: report.items_collected for report in reports},
            places_seen=places,
        )

    def _summarize(self, request: Request, plan: Plan, findings: list[Finding], checks: list[CheckRecord], services: Services):
        services.tell("Main Agent: writing the report", agent="main", doing="writing", total=len(findings))
        task = (
            f"Answer this question directly: {request.question}"
            if request.question
            else "Give the most important developments of the day across all topics."
        )
        blocks = "\n\n".join(finding_block(f) for f in findings)
        draft = services.ai.ask(
            ReportDraft, REPORT_RULES.format(task=task), f"PERIOD: {plan.window.label}\n\nFINDINGS\n{blocks}", lead=True
        )
        by_id = {f.finding_id: f for f in findings}
        points: list[SummaryPoint] = []
        parts: list[str] = []

        def add(items: list[PointDraft], part: str, kind: Kind) -> None:
            for item in items:
                known = [i for i in dict.fromkeys(item.finding_ids) if i in by_id]
                text = item.text.strip()
                reason = None
                if not known:
                    reason = "It cites no finding in this report."
                elif part == "connections" and len({by_id[i].topic_category for i in known}) < 2:
                    reason = "A connection needs findings from two different topics."
                if reason:
                    checks.append(
                        CheckRecord(finding_id="", headline="Report summary", claim=text, action="removed", reason=reason)
                    )
                    continue
                if part == "summary" and any(by_id[i].classification is not Kind.FACT for i in known):
                    kind_here = Kind.ANALYSIS
                else:
                    kind_here = kind
                points.append(SummaryPoint(text=text, kind=kind_here, finding_ids=known))
                parts.append(part)

        add(draft.summary, "summary", Kind.FACT)
        add(draft.connections, "connections", Kind.ANALYSIS)
        add(draft.watch_next, "watch", Kind.FORECAST)

        passed, records = check_points(points, by_id, {i: finding_block(f) for i, f in by_id.items()}, services)
        checks += records
        sorted_points: dict[str, list[SummaryPoint]] = {"summary": [], "connections": [], "watch": []}
        for point, part, ok in zip(points, parts, passed, strict=True):
            if ok:
                sorted_points[part].append(point)
        not_answered = [t.strip() for t in draft.not_answered if t.strip()] if request.question else []
        return sorted_points["summary"], sorted_points["connections"], sorted_points["watch"], not_answered


# ---------------------------------------------------------------- helpers


def finding_block(finding: Finding) -> str:
    """A finding as text, for the AI model and for checking what it writes."""
    dated = f"event {finding.event_date.isoformat()}" if finding.event_date else "event date not stated"
    lines = [f"[{finding.finding_id}] {finding.topic_category} | {finding.importance.value} importance | {dated}"]
    lines.append(f"Headline: {finding.headline}")
    for claim in finding.claims:
        standing = f" ({claim.standing})" if claim.standing else ""
        lines.append(f"{claim.label.upper()}{standing}: {claim.text}")
    if finding.immigration:
        lines.append(f"Legal status: {finding.immigration.status.value}. {finding.immigration.status_reason}")
    for conflict in finding.conflicts:
        versions = " / ".join(v.text for v in conflict.versions)
        lines.append(f"Sources disagree on {conflict.point}: {versions}")
    return "\n".join(lines)


def _same_story(first: Finding, second: Finding, similarity: float) -> bool:
    if first.source_ids[0] in second.source_ids or second.source_ids[0] in first.source_ids:
        return True
    a, b = first.publication_date, second.publication_date
    if a and b and abs((a - b).total_seconds()) > MAX_DAYS_APART * 86400:
        return False
    if first.agent_name is second.agent_name:
        return False  # one agent already grouped its own stories
    return similarity >= SAME_STORY


def _keep_to_the_day(findings: list[Finding], window: Window) -> tuple[list[Finding], list[CheckRecord]]:
    """The daily news section covers events of that day. Articles about older events are left out."""
    kept, notes = [], []
    for finding in findings:
        if finding.agent_name is AgentName.DAILY_NEWS and finding.event_date and not window.holds(finding.event_date):
            notes.append(
                CheckRecord(
                    finding_id=finding.finding_id,
                    headline=finding.headline,
                    claim=finding.headline,
                    action="removed",
                    reason=f"The event happened on {finding.event_date.day} {finding.event_date:%B %Y}, not on the report day.",
                    source_ids=finding.source_ids,
                )
            )
        else:
            kept.append(finding)
    return kept, notes


def _display_order(finding: Finding) -> tuple:
    published = finding.publication_date.timestamp() if finding.publication_date else 0
    return (_RANK[finding.importance], finding.written_by == "data", -len(finding.source_ids), -published)


# ---------------------------------------------------------------- planning without AI

_KEYWORDS: list[tuple[AgentName, str | None, str]] = [
    (AgentName.SPORTS, "Cricket", r"cricket|\bipl\b|\bodi\b|\bt20\b|test match"),
    (AgentName.SPORTS, "Football", r"football|soccer|premier league|champions league|la liga|\bfifa\b|\buefa\b"),
    (AgentName.SPORTS, None, r"\bsports?\b"),
    (AgentName.IMMIGRATION, "F-1 and OPT", r"\bf-?1\b|\bopt\b|\bcpt\b|\bsevis\b|student visa"),
    (AgentName.IMMIGRATION, "H-1B", r"\bh-?1b\b"),
    (AgentName.IMMIGRATION, None, r"immigration|\bvisas?\b|\buscis\b"),
    (AgentName.FINANCIAL, None, r"stock|market|nifty|sensex|nasdaq|s&p|dow jones|inflation|interest rate|\bfed\b|\brbi\b|"
                                r"\boil\b|crude|\bgold\b|rupee|currency|tariff|financ|econom"),
    (AgentName.POLITICAL, "Indian state politics", r"state government|state election|chief minister|\bstates\b"),
    (AgentName.POLITICAL, None, r"politic|election|parliament|minister|government|lok sabha|congress|\bbjp\b|\bpolicy\b|policies"),
    (AgentName.ADDITIONAL, "Technology and AI", r"\bai\b|artificial intelligence|technolog|software"),
    (AgentName.ADDITIONAL, "Cybersecurity", r"cyber|hack|breach|vulnerabilit"),
    (AgentName.ADDITIONAL, "Science and research", r"scien|space|research"),
    (AgentName.ADDITIONAL, "Health", r"health|disease|vaccine|medical"),
    (AgentName.ADDITIONAL, "Environment", r"climate|environment|sustainab"),
    (AgentName.ADDITIONAL, "Education", r"universit|education"),
    (AgentName.ADDITIONAL, "Business", r"merger|acquisition|compan(?:y|ies)|business"),
    (AgentName.DAILY_NEWS, None, r"yesterday|what happened|\bnews\b|headlines"),
]  # fmt: skip


def plan_by_keywords(question: str) -> PlanDraft:
    text = question.lower()
    whole = bool(re.search(r"(complete|full|entire|daily).*(briefing|report)|everything", text))
    agents: list[AgentName] = []
    topics: list[str] = []
    broad: set[AgentName] = set()
    for agent, topic, pattern in _KEYWORDS:
        if re.search(pattern, text):
            agents.append(agent)
            if topic:
                topics.append(topic)
            else:
                broad.add(agent)
    states = regions_in(question)
    if states and AgentName.SPORTS not in agents:
        agents.append(AgentName.POLITICAL)
        topics.append("Indian state politics")
    if AgentName.POLITICAL in agents and "Indian state politics" not in topics and "india" in text:
        topics += ["Indian politics", "Indian state politics"]
    if AgentName.DAILY_NEWS in agents and re.search(r"\bindia|global|world|international", text):
        agents.append(AgentName.POLITICAL)
        broad.add(AgentName.POLITICAL)
    # A broad word for an agent ("sport", "politics") lifts the limit, unless a topic was named too.
    named = {agent for agent in agents if any(t in TOPICS[agent] for t in topics)}
    agents = [a for a in dict.fromkeys(agents) if a in broad or a in named] or [AgentName.DAILY_NEWS]
    if "yesterday" in text:
        period = "yesterday"
    elif re.search(r"\btoday\b|today's|tonight", text):
        period = "today"
    elif re.search(r"this week|past week|last week|weekly", text):
        period = "this_week"
    else:
        period = "latest"
    return PlanDraft(
        agents=agents, period=period, topics=list(dict.fromkeys(topics)), states=states, search_terms=[], whole_briefing=whole
    )

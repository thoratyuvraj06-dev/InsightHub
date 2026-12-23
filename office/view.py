"""Turns a report into what the page shows: plain text, links, and the order things appear in."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from zoneinfo import ZoneInfo

from insighthub.agents.financial import decimals, link_sentence
from insighthub.agents.immigration import NOTICE
from insighthub.dates import day_label, in_zone, time_label
from insighthub.render import SECTION_ORDER
from insighthub.schemas import AgentName, Finding, IntelligenceReport, MarketSnapshot, SummaryPoint, TableRow

TABLE_ROWS = 6  # places shown of each league table


def report_view(report: IntelligenceReport, cost: float | None = None) -> dict:
    zone = ZoneInfo(report.timezone)
    sources = {source.source_id: source for source in report.sources}

    def links(source_ids: Iterable[str]) -> list[dict]:
        found = [sources[i] for i in source_ids if i in sources]
        return [{"name": s.publisher, "title": s.title, "url": s.url} for s in found]

    # The table of prices already says what the findings made from prices say.
    stories = [f for f in report.findings if not (f.agent_name is AgentName.FINANCIAL and f.written_by == "data")]
    shown = {f.finding_id for f in stories}

    def points(items: list[SummaryPoint]) -> list[dict]:
        return [{"text": p.text, "stories": [i for i in p.finding_ids if i in shown]} for p in items]

    return {
        "id": report.run_id,
        "question": report.question,
        "title": report.question or weekday_label(report.window.first_day),
        "period": report.window.label,
        "made": time_label(report.generated_at, zone),
        "ai": report.ai_used,
        "cost": cost,
        "collected": sum(report.items_collected.values()),
        "agents": [agent.value for agent in SECTION_ORDER if agent in report.agents],
        "summary": points(report.summary),
        "not_answered": report.not_answered,
        "connections": points(report.connections),
        "watch": points(report.watch_next),
        "stories": [_story(finding, zone, links) for finding in stories],
        "prices": [_price(row, links) for row in report.markets],
        "moves": [{"text": link_sentence(link), "links": links(link.source_ids)} for link in report.market_links],
        "tables": _tables(report.tables, links),
        "removed": [{"text": c.claim or c.headline, "why": c.reason} for c in report.checks if c.action == "removed"],
        "gaps": report.gaps,
        "immigration_note": NOTICE,
    }


def weekday_label(day: date) -> str:
    return f"{day:%A}, {day.day} {day:%B}"


def _story(finding: Finding, zone: ZoneInfo, links) -> dict:
    legal = finding.immigration
    happened = day_label(finding.event_date) or finding.event_date_note
    published = day_label(in_zone(finding.publication_date, zone).date()) if finding.publication_date else ""
    return {
        "id": finding.finding_id,
        "agent": finding.agent_name.value,
        "also": [agent.value for agent in finding.also_found_by],
        "topic": finding.topic_category,
        "headline": finding.headline,
        "major": finding.importance.value == "High",
        "confidence": finding.confidence.value,
        "why": finding.confidence_reason,
        "date": happened or (f"Published {published}" if published else ""),
        "claims": [
            {
                "label": claim.label,
                "standing": claim.standing,
                "text": claim.text,
                "links": links(claim.source_ids),
                "quotes": [
                    {"text": s.quote, **links([s.source_id])[0]} for s in claim.support if s.quote and links([s.source_id])
                ],
            }
            for claim in finding.claims
        ],
        "conflicts": [
            {"point": c.point, "versions": [{"text": v.text, "links": links(v.source_ids)} for v in c.versions]}
            for c in finding.conflicts
        ],
        "legal": legal
        and {
            "status": legal.status.value,
            "reason": legal.status_reason,
            "links": links([legal.official_source_id] if legal.official_source_id else []),
            "facts": [
                [name, value]
                for name, value in (
                    ("In effect from", day_label(legal.effective_date)),
                    ("Comments close", day_label(legal.comment_deadline)),
                    ("Who it affects", legal.who_is_affected),
                )
                if value
            ],
        },
        "affected": ", ".join(finding.affected),
        "notes": finding.flags,
    }


def _price(row: MarketSnapshot, links) -> dict:
    if row.group == "Economy":
        value, change = f"{row.value:,.2f}{row.unit}", None
        note = "" if row.previous_close is None else f"was {row.previous_close:,.2f}{row.unit}"
    else:
        value, change, note = f"{row.value:,.{decimals(row)}f}", row.change_pct, ""
    return {
        "name": row.name,
        "group": row.group,
        "value": value,
        "change": None if change is None else round(change, 2),
        "note": note,
        "date": f"{row.trading_date.day} {row.trading_date:%b}",
        "link": links([row.source_id])[0],
    }


def _tables(rows: list[TableRow], links) -> list[dict]:
    leagues: dict[str, list[TableRow]] = {}
    for row in sorted(rows, key=lambda r: r.position):
        leagues.setdefault(row.competition, []).append(row)
    return [
        {
            "name": name,
            "rows": [[r.position, r.team, r.played, r.goal_difference, r.points] for r in places[:TABLE_ROWS]],
            "link": links([places[0].source_id])[0],
        }
        for name, places in leagues.items()
    ]

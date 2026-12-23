"""Turns a report into Markdown and HTML, with a numbered link for every source."""

from __future__ import annotations

import html
import re
from zoneinfo import ZoneInfo

from . import __author__
from .agents.financial import link_sentence
from .agents.immigration import NOTICE
from .dates import day_label, in_zone, time_label
from .schemas import AgentName, Evidence, Finding, IntelligenceReport, SourceRecord, SummaryPoint

SECTION_ORDER = [
    AgentName.DAILY_NEWS,
    AgentName.POLITICAL,
    AgentName.FINANCIAL,
    AgentName.IMMIGRATION,
    AgentName.SPORTS,
    AgentName.ADDITIONAL,
]
SECTION_TITLES = {
    AgentName.DAILY_NEWS: "News of the day",
    AgentName.POLITICAL: "Politics",
    AgentName.FINANCIAL: "Markets and economy",
    AgentName.IMMIGRATION: "US immigration",
    AgentName.SPORTS: "Sports",
    AgentName.ADDITIONAL: "Technology, science and more",
}


class References:
    """Numbers sources in the order they are first cited."""

    def __init__(self, report: IntelligenceReport):
        self.report = report
        self.sources = {source.source_id: source for source in report.sources}
        self.numbers: dict[str, int] = {}

    def number(self, source_id: str) -> int:
        return self.numbers.setdefault(source_id, len(self.numbers) + 1)

    def for_point(self, point: SummaryPoint) -> list[str]:
        """The sources behind the facts of every finding a summary line cites."""
        found: dict[str, None] = {}
        for finding_id in point.finding_ids:
            finding = self.report.finding(finding_id)
            facts = finding.part("what")
            wanted = facts if finding.written_by != "data" else facts[:1]
            for claim in wanted:
                found.update(dict.fromkeys(claim.source_ids[:3]))
        return list(found)[:6]


def _escape_md(value: str) -> str:
    return re.sub(r"([\\`*_\[\]<>|])", r"\\\1", value)


def to_markdown(report: IntelligenceReport) -> str:
    zone, refs, out = ZoneInfo(report.timezone), References(report), []

    def cite(source_ids: list[str]) -> str:
        return "".join(f" [[{refs.number(i)}]]({refs.sources[i].url})" for i in source_ids if i in refs.sources)

    def points(title: str, items: list[SummaryPoint], label: str = "") -> None:
        if items:
            out.append(f"\n## {title}\n")
            out.extend(f"- {label}{_escape_md(p.text)}{cite(refs.for_point(p))}" for p in items)

    out.append(f"# {_escape_md(report.title)}\n")
    out.append(
        f"Period: {report.window.label} ({report.timezone}). "
        f"Written {time_label(report.generated_at, zone)} from {sum(report.items_collected.values())} collected items."
    )
    points(summary_title(report), report.summary)
    if report.not_answered:
        out.append("\n**Not answered:** " + " ".join(_escape_md(t) for t in report.not_answered))
    points("Connections", report.connections, "ANALYSIS: ")
    points("What to watch", report.watch_next, "FORECAST: ")

    for agent in SECTION_ORDER:
        findings = [f for f in report.findings if f.agent_name is agent]
        if not findings:
            continue
        out.append(f"\n## {SECTION_TITLES[agent]}")
        if agent is AgentName.IMMIGRATION:
            out.append(f"\n*{NOTICE}*")
        for finding in findings:
            out.append(_finding_md(finding, zone, cite))
        if agent is AgentName.FINANCIAL and report.market_links:
            out.append("\n### How markets have moved together\n")
            out.append("Measured from daily closes. This shows how prices moved, not why.\n")
            out.extend(f"- {link_sentence(link)}{cite(link.source_ids)}" for link in report.market_links)

    left_out = [c for c in report.checks if c.action == "removed"]
    if left_out:
        out.append("\n## Left out after checking\n")
        out.extend(f"- {_escape_md(c.claim)} *Reason: {_escape_md(c.reason)}*" for c in left_out)
    if report.gaps:
        out.append("\n## Not covered\n")
        out.extend(f"- {_escape_md(gap)}" for gap in report.gaps)

    out.append("\n## Sources\n")
    for source_id, number in refs.numbers.items():
        source = refs.sources[source_id]
        out.append(
            f"{number}. {_escape_md(source.publisher)}: [{_escape_md(source.title)}]({source.url}). {source_line(source, zone)}"
        )
    out.append(f"\n{made_by(report)}")
    return "\n".join(out) + "\n"


def made_by(report: IntelligenceReport) -> str:
    written = " Written by AI from the sources listed here." if report.ai_used else ""
    return f"InsightHub AI by {__author__}.{written}"


def summary_title(report: IntelligenceReport) -> str:
    if not report.question:
        return "Main developments"
    return "Answer" if report.ai_used else "Related stories (AI is off, so this is not an answer)"


def ratings_line(finding: Finding) -> str:
    return f"{finding.topic_category}. {finding.importance.value} importance, {finding.confidence.value.lower()} confidence."


def dates_line(finding: Finding, zone: ZoneInfo) -> str:
    """The event date and the publication date, always kept apart."""
    parts = [f"Event: {day_label(finding.event_date)}." if finding.event_date else finding.event_date_note]
    if finding.publication_date and finding.written_by != "data":
        parts.append(f"Published: {day_label(in_zone(finding.publication_date, zone).date())}.")
    return " ".join(part for part in parts if part)


def source_line(source: SourceRecord, zone: ZoneInfo) -> str:
    """When a source was published and read, and how much of it was read."""
    parts = []
    if source.published_at:
        parts.append(f"Published {day_label(in_zone(source.published_at, zone).date())}.")
    elif source.evidence is not Evidence.DATA:
        parts.append("Publication date not given.")
    parts.append(f"{source.source_type.value}, {source.evidence.value.lower()}.")
    parts.append(f"Retrieved {time_label(source.retrieved_at, zone)}.")
    return " ".join(parts)


def _finding_md(finding: Finding, zone: ZoneInfo, cite) -> str:
    lines = [f"\n### {_escape_md(finding.headline)}\n"]
    lines.append(f"{ratings_line(finding)}\n")
    if finding.immigration:
        details = finding.immigration
        lines.append(f"- **Status: {details.status.value}.** {_escape_md(details.status_reason)}")
        if details.effective_date:
            lines.append(f"- **Effective date:** {day_label(details.effective_date)}")
        if details.comment_deadline:
            lines.append(f"- **Comments close:** {day_label(details.comment_deadline)}")
        if details.who_is_affected:
            lines.append(f"- **Who is affected:** {_escape_md(details.who_is_affected)}")
    for claim in finding.claims:
        standing = f" ({claim.standing.lower()})" if claim.standing else ""
        lines.append(f"- {claim.label.upper()}{standing}: {_escape_md(claim.text)}{cite(claim.source_ids)}")
    for conflict in finding.conflicts:
        versions = "; ".join(f"{_escape_md(v.text)}{cite(v.source_ids)}" for v in conflict.versions)
        lines.append(f"- SOURCES DISAGREE on {_escape_md(conflict.point)}: {versions}")
    affected = f" Affected: {_escape_md(', '.join(finding.affected))}." if finding.affected else ""
    lines.append(f"\n{dates_line(finding, zone)} {_escape_md(finding.confidence_reason)}{affected}\n")
    lines.append(f"Original source: [{_escape_md(finding.publisher)}]({finding.original_url})")
    return "\n".join(lines)


# ---------------------------------------------------------------- HTML

_STYLE = """
:root{--ink:#1b2430;--soft:#5a6675;--line:#dfe4ea;--paper:#fff;--fact:#1f6f5c;--analysis:#8a5a00;--forecast:#6a3fa6;--cut:#b3312a;--link:#1d5fbf}
@media (prefers-color-scheme:dark){:root{--ink:#e8ecf1;--soft:#a3afbd;--line:#333d49;--paper:#12171d;--fact:#6fc7b0;--analysis:#e3b25c;--forecast:#bfa2ee;--cut:#f08d85;--link:#8bbaf5}}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:46rem;margin:0 auto;padding:2.5rem 1.25rem 5rem}
h1{font-size:1.9rem;line-height:1.2;margin:0 0 .5rem}h2{font-size:1.3rem;margin:2.75rem 0 .75rem;padding-top:1rem;border-top:1px solid var(--line)}
h3{font-size:1.05rem;margin:1.75rem 0 .25rem}p,ul,ol{margin:.4rem 0}ul,ol{padding-left:1.2rem}li{margin:.35rem 0}
a{color:var(--link)}.soft{color:var(--soft);font-size:.9rem}.tag{font-size:.75rem;font-weight:600;letter-spacing:.02em}
.FACT{color:var(--fact)}.ALLEGATION{color:var(--cut)}.ANALYSIS{color:var(--analysis)}.FORECAST{color:var(--forecast)}
.cite{font-size:.8rem;white-space:nowrap;text-decoration:none}article{break-inside:avoid}
"""


def to_html(report: IntelligenceReport) -> str:
    zone, refs, out = ZoneInfo(report.timezone), References(report), []
    e = html.escape

    def cite(source_ids: list[str]) -> str:
        links = [
            f'<a class="cite" href="{e(refs.sources[i].url)}" title="{e(refs.sources[i].publisher)}">[{refs.number(i)}]</a>'
            for i in source_ids
            if i in refs.sources
        ]
        return " " + " ".join(links) if links else ""

    def points(title: str, items: list[SummaryPoint], label: str = "") -> None:
        if items:
            tag = f'<span class="tag {label}">{label}</span> ' if label else ""
            rows = "".join(f"<li>{tag}{e(p.text)}{cite(refs.for_point(p))}</li>" for p in items)
            out.append(f"<h2>{title}</h2><ul>{rows}</ul>")

    out.append(f"<h1>{e(report.title)}</h1>")
    out.append(
        f'<p class="soft">Period: {e(report.window.label)} ({e(report.timezone)}). '
        f"Written {time_label(report.generated_at, zone)} from {sum(report.items_collected.values())} collected items.</p>"
    )
    points(summary_title(report), report.summary)
    if report.not_answered:
        out.append(f"<p><strong>Not answered:</strong> {e(' '.join(report.not_answered))}</p>")
    points("Connections", report.connections, "ANALYSIS")
    points("What to watch", report.watch_next, "FORECAST")

    for agent in SECTION_ORDER:
        findings = [f for f in report.findings if f.agent_name is agent]
        if not findings:
            continue
        out.append(f"<h2>{e(SECTION_TITLES[agent])}</h2>")
        if agent is AgentName.IMMIGRATION:
            out.append(f'<p class="soft">{e(NOTICE)}</p>')
        out += [_finding_html(f, zone, cite) for f in findings]
        if agent is AgentName.FINANCIAL and report.market_links:
            rows = "".join(f"<li>{e(link_sentence(link))}{cite(link.source_ids)}</li>" for link in report.market_links)
            out.append(
                "<h3>How markets have moved together</h3>"
                f'<p class="soft">Measured from daily closes. This shows how prices moved, not why.</p><ul>{rows}</ul>'
            )

    left_out = [c for c in report.checks if c.action == "removed"]
    if left_out:
        rows = "".join(f'<li>{e(c.claim)} <span class="soft">Reason: {e(c.reason)}</span></li>' for c in left_out)
        out.append(f"<h2>Left out after checking</h2><ul>{rows}</ul>")
    if report.gaps:
        out.append("<h2>Not covered</h2><ul>" + "".join(f"<li>{e(gap)}</li>" for gap in report.gaps) + "</ul>")

    rows = []
    for source_id in refs.numbers:
        source = refs.sources[source_id]
        rows.append(
            f'<li>{e(source.publisher)}: <a href="{e(source.url)}">{e(source.title)}</a> '
            f'<span class="soft">{e(source_line(source, zone))}</span></li>'
        )
    out.append(f'<h2>Sources</h2><ol>{"".join(rows)}</ol><p class="soft">{e(made_by(report))}</p>')
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{e(report.title)}</title><style>{_STYLE}</style></head><body><main>{''.join(out)}</main></body></html>"
    )


def _finding_html(finding: Finding, zone: ZoneInfo, cite) -> str:
    e = html.escape
    out = [f"<article><h3>{e(finding.headline)}</h3>"]
    out.append(f'<p class="soft">{e(ratings_line(finding))}</p>')
    if finding.immigration:
        details = finding.immigration
        parts = [f"<strong>Status: {details.status.value}.</strong> {e(details.status_reason)}"]
        if details.effective_date:
            parts.append(f"<strong>Effective date:</strong> {day_label(details.effective_date)}")
        if details.comment_deadline:
            parts.append(f"<strong>Comments close:</strong> {day_label(details.comment_deadline)}")
        if details.who_is_affected:
            parts.append(f"<strong>Who is affected:</strong> {e(details.who_is_affected)}")
        out.append("<p>" + "<br>".join(parts) + "</p>")
    rows = []
    for claim in finding.claims:
        note = f' <span class="soft">({e(claim.standing.lower())})</span>' if claim.standing else ""
        label = claim.label.upper()
        rows.append(f'<li><span class="tag {label}">{label}</span>{note} {e(claim.text)}{cite(claim.source_ids)}</li>')
    for conflict in finding.conflicts:
        versions = "; ".join(f"{e(v.text)}{cite(v.source_ids)}" for v in conflict.versions)
        rows.append(f"<li><strong>Sources disagree on {e(conflict.point)}:</strong> {versions}</li>")
    out.append(f"<ul>{''.join(rows)}</ul>")
    affected = f" Affected: {e(', '.join(finding.affected))}." if finding.affected else ""
    out.append(
        f'<p class="soft">{e(dates_line(finding, zone))} {e(finding.confidence_reason)}{affected} '
        f'Original source: <a href="{e(finding.original_url)}">{e(finding.publisher)}</a></p></article>'
    )
    return "".join(out)

"""Building blocks shared by the dashboard pages.

A story is laid out like marked-up copy: the margin says what kind of statement
each sentence is and who stands behind it, and every sentence ends in its sources.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from html import escape
from zoneinfo import ZoneInfo

import streamlit as st

from insighthub.config import Settings, load_settings
from insighthub.dates import day_label, time_label
from insighthub.render import dates_line
from insighthub.schemas import Finding, IntelligenceReport, Level, MarketSnapshot, SummaryPoint
from insighthub.storage import SourceRow, Storage

DEMO = os.getenv("INSIGHTHUB_DEMO") == "1"

TOKENS = {
    "light": {
        "ink": "#16202b", "soft": "#566373", "rule": "#d5dce4", "wash": "#eff3f7", "link": "#1d5fbf",
        "fact": "#0f6b58", "analysis": "#8a5a00", "forecast": "#6a3fa6", "cut": "#b3312a",
    },
    "dark": {
        "ink": "#e7ecf1", "soft": "#a5b1be", "rule": "#33404d", "wash": "#1e2731", "link": "#8bbaf5",
        "fact": "#69c9b0", "analysis": "#e3b25c", "forecast": "#bfa2ee", "cut": "#f08d85",
    },
}  # fmt: skip

STYLE = """
[data-testid="stMainBlockContainer"]{padding:2.75rem 3.5rem 5rem;max-width:82rem}
[data-testid="stSidebarHeader"]{height:auto;padding-top:1.1rem;padding-bottom:.4rem}
[data-testid="stSidebarHeader"]::before{content:"InsightHub AI";font-weight:800;font-size:1.2rem;letter-spacing:-.015em}
.stHtml ul.lede{list-style:none;margin:0 0 .5rem;padding:0;max-width:46rem}
.stHtml ul.lede li{margin:0;padding:.6rem 0;border-top:1px solid var(--rule);font-size:1.06rem;line-height:1.5}
.stHtml ul.lede li:first-child{border-top:0;padding-top:.1rem}
.stHtml ul.lede.small li{font-size:1rem}
.prices{border-collapse:collapse;width:100%;font-size:.95rem;font-variant-numeric:tabular-nums}
.stHtml .prices td{border:0;border-top:1px solid var(--rule);padding:.45rem 0;color:var(--ink)}
.stHtml .prices tr:first-child td{border-top:0}
.prices td+td{text-align:right;padding-left:.75rem;white-space:nowrap}
.story{border-top:1px solid var(--rule);padding:1.35rem 0 1.5rem;max-width:58rem;color:var(--ink)}
.story h3{margin:0;font-weight:700;letter-spacing:-.01em;line-height:1.25;font-size:1.15rem;max-width:44rem;padding:0}
.story.High h3{font-size:1.5rem;font-weight:800;letter-spacing:-.018em}
.story.Low h3{font-size:1rem;font-weight:650}
.meta{color:var(--soft);font-size:.875rem;line-height:1.5;margin:.3rem 0 0}
.stHtml dl.copy{margin:.9rem 0 0;padding:0;display:grid;grid-template-columns:10.5rem minmax(0,1fr);column-gap:1.4rem;row-gap:.7rem}
.stHtml .copy dt{font-size:.84rem;font-weight:400;line-height:1.35;margin:0;border-left:3px solid var(--tone);padding:.1rem 0 .1rem .65rem;color:var(--soft)}
.copy dt b{display:block;color:var(--tone);font-weight:700}
.stHtml .copy dd{margin:0;line-height:1.55;max-width:42rem}
.cites{white-space:nowrap}
.cite{font-size:.8em;font-weight:600;color:var(--link);text-decoration:none;padding:0 .1em}
.cite:hover,.cite:focus-visible{text-decoration:underline}
.origin a{color:var(--link)}
.story details{margin:.9rem 0 0;font-size:.9rem}
.story summary{cursor:pointer;color:var(--link);font-weight:600;width:fit-content}
.story details p{margin:.55rem 0 0;max-width:46rem;color:var(--ink)}
.story details q{quotes:"“" "”"}
.soft{color:var(--soft)}
@media (max-width:640px){
[data-testid="stMainBlockContainer"]{padding:3rem 1.1rem 4rem}
.stHtml dl.copy{grid-template-columns:1fr;row-gap:.3rem}.stHtml .copy dd{margin-bottom:.8rem}
.story.High h3{font-size:1.3rem}
}
"""


# ---------------------------------------------------------------- set-up


@st.cache_resource
def get_settings() -> Settings:
    return load_settings()


@st.cache_resource
def get_storage() -> Storage:
    return Storage(get_settings().database_url)


@st.cache_data(show_spinner=False)
def _load_report(run_id: str) -> dict | None:
    report = get_storage().report(run_id)
    return report.model_dump() if report else None


def load_report(run_id: str) -> IntelligenceReport | None:
    """A finished report never changes, so it is read from the database once."""
    data = _load_report(run_id)
    return IntelligenceReport.model_validate(data) if data else None


def zone() -> ZoneInfo:
    return get_settings().timezone


def mode() -> str:
    return "dark" if st.context.theme.type == "dark" else "light"


def add_style() -> None:
    variables = "".join(f"--{name}:{value};" for name, value in TOKENS[mode()].items())
    st.html(f"<style>:root{{{variables}}}{STYLE}</style>")


# ---------------------------------------------------------------- citations


class Citations:
    """Numbers the sources on one page in the order they are first cited."""

    def __init__(self, findings: Iterable[Finding], report: IntelligenceReport | None = None):
        findings = list(findings)
        self.findings = {f.finding_id: f for f in findings}
        self.numbers: dict[str, int] = {}
        if report:
            self.sources = {s.source_id: s for s in report.sources}
        else:
            self.sources = get_storage().sources_by_id({i for f in findings for i in f.source_ids})

    def links(self, source_ids: Iterable[str]) -> str:
        out = []
        for source_id in source_ids:
            source = self.sources.get(source_id)
            if source is None or not source.url.startswith(("https://", "http://")):
                continue
            number = self.numbers.setdefault(source_id, len(self.numbers) + 1)
            label = escape(f"{source.publisher}: {source.title}", quote=True)
            out.append(
                f'<a class="cite" href="{escape(source.url, quote=True)}" target="_blank" rel="noopener" '
                f'title="{label}" aria-label="Source {number}, {label}">[{number}]</a>'
            )
        return f' <span class="cites">{"".join(out)}</span>' if out else ""

    def for_point(self, point: SummaryPoint) -> str:
        found: dict[str, None] = {}
        for finding_id in point.finding_ids:
            finding = self.findings.get(finding_id)
            if finding:
                facts = finding.part("what")
                for claim in facts if finding.written_by != "data" else facts[:1]:
                    found.update(dict.fromkeys(claim.source_ids[:3]))
        return self.links(list(found)[:6])


# ---------------------------------------------------------------- stories


def show_points(points: list[SummaryPoint], cites: Citations, small: bool = False) -> None:
    rows = "".join(f"<li>{escape(p.text)}{cites.for_point(p)}</li>" for p in points)
    st.html(f'<ul class="lede{" small" if small else ""}">{rows}</ul>')


def _row(tone: str, label: str, note: str, text: str) -> str:
    note = f"{escape(note)}" if note else ""
    return f'<dt style="--tone:var(--{tone})"><b>{escape(label)}</b>{note}</dt><dd>{text}</dd>'


def story_html(finding: Finding, cites: Citations) -> str:
    rows = []
    for claim in finding.claims:
        tone = "cut" if claim.label == "Allegation" else claim.kind.value.lower()
        rows.append(_row(tone, claim.label, claim.standing, escape(claim.text) + cites.links(claim.source_ids)))
    for conflict in finding.conflicts:
        versions = "; ".join(escape(v.text) + cites.links(v.source_ids) for v in conflict.versions)
        rows.append(_row("cut", "Sources disagree", conflict.point, versions))

    top = [f"{finding.topic_category}, {finding.importance.value.lower()} importance.", dates_line(finding, zone())]
    out = [f'<article class="story {finding.importance.value}"><h3>{escape(finding.headline)}</h3>']
    out.append(f'<p class="meta">{escape(" ".join(top))}</p>')
    if finding.immigration:
        out.append(_legal_html(finding, cites))
    out.append(f'<dl class="copy">{"".join(rows)}</dl>')

    quotes = [(claim, support) for claim in finding.claims for support in claim.support if support.quote]
    if quotes:
        lines = "".join(
            f'<p><q>{escape(support.quote)}</q> <span class="soft">{escape(_publisher(cites, support.source_id))}'
            f"{cites.links([support.source_id])}</span></p>"
            for _, support in quotes
        )
        out.append(f"<details><summary>Show the words that back this up</summary>{lines}</details>")

    foot = [f"{finding.confidence.value} confidence. {finding.confidence_reason}"]
    if finding.affected:
        foot.append(f"Affected: {', '.join(finding.affected)}.")
    foot += finding.flags
    origin = (
        f'Original source: <a href="{escape(finding.original_url, quote=True)}" target="_blank" rel="noopener">'
        f"{escape(finding.publisher)}</a> ({finding.source_type.value.lower()})."
    )
    out.append(f'<p class="meta origin" style="margin-top:.9rem">{escape(" ".join(foot))} {origin}</p></article>')
    return "".join(out)


def _legal_html(finding: Finding, cites: Citations) -> str:
    details = finding.immigration
    official = cites.links([details.official_source_id]) if details.official_source_id else ""
    rows = [_row("ink", "Status", "", f"<b>{escape(details.status.value)}.</b> {escape(details.status_reason)}{official}")]
    if details.effective_date:
        rows.append(_row("ink", "Effective date", "", day_label(details.effective_date)))
    if details.comment_deadline:
        rows.append(_row("ink", "Comments close", "", day_label(details.comment_deadline)))
    if details.who_is_affected:
        rows.append(_row("ink", "Who is affected", "", escape(details.who_is_affected)))
    return f'<dl class="copy">{"".join(rows)}</dl>'


def _publisher(cites: Citations, source_id: str) -> str:
    source = cites.sources.get(source_id)
    return source.publisher if source else ""


def show_stories(findings: list[Finding], cites: Citations, empty: str) -> None:
    if not findings:
        st.info(empty)
        return
    st.html("".join(story_html(finding, cites) for finding in findings))


ORDER = {Level.HIGH: 0, Level.MEDIUM: 1, Level.LOW: 2}


def by_importance(findings: Iterable[Finding]) -> list[Finding]:
    return sorted(findings, key=lambda f: (ORDER[f.importance], f.written_by == "data"))


# ---------------------------------------------------------------- small pieces


def show_prices(rows: list[MarketSnapshot]) -> None:
    lines = "".join(
        f"<tr><td>{escape(row.name)}</td><td><b>{row.value:,.2f}</b></td>"
        f"<td>{f'{row.change_pct:+.2f}%' if row.change_pct is not None else ''}</td></tr>"
        for row in rows
    )
    st.html(f'<table class="prices">{lines}</table>')


def when(moment) -> str:
    return time_label(moment, zone())


def source_rows(rows: list[SourceRow]) -> list[dict]:
    return [
        {
            "Title": row.title,
            "Publisher": row.publisher,
            "Type": row.source_type,
            "What was read": row.evidence,
            "Published": row.published_at.astimezone(zone()) if row.published_at else None,
            "Last retrieved": row.last_retrieved_at.astimezone(zone()),
            "Link": row.url,
        }
        for row in rows
    ]


def no_briefing_yet() -> None:
    st.info("There is no briefing yet. Open **Briefing** and press **Make the briefing** to create the first one.")

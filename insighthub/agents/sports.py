"""Agent 1: cricket and football."""

from __future__ import annotations

from datetime import timedelta

from ..collectors import scores
from ..dates import day_label, time_label
from ..schemas import AgentName, Basis, Claim, Finding, Kind, Level, Match
from ..services import Services
from .base import AgentTask, Collected, SpecialistAgent, make_finding

FIXTURE_DAYS = 3


class SportsAgent(SpecialistAgent):
    name = AgentName.SPORTS
    feeds_match_topics = True
    brief = """\
You cover two sports only.
Cricket: international, Test, ODI and T20 matches, the IPL and domestic cricket, tournaments, rankings, player form.
Football (soccer): internationals, FIFA tournaments, the Premier League, Champions League, La Liga and other major
leagues, transfers and injuries.
Report results and statistics exactly as given. A player's form or a team's chances are analysis, not fact.
Transfer rumours are allegations until a club confirms them."""

    def collect(self, task: AgentTask, services: Services) -> Collected:
        collected = super().collect(task, services)
        wanted = task.topics or ["Cricket", "Football"]
        settings = services.settings
        if "Football" in wanted:
            if settings.football_data_token:
                end = task.published_until.astimezone(settings.timezone).date() + timedelta(days=FIXTURE_DAYS)
                matches, tables, sources, gaps = scores.load_football(
                    max(task.window.first_day, end - timedelta(days=10)),  # the provider allows ten days at a time
                    end,
                    settings.football_data_token,
                    services.registry,
                    services.http,
                )
                collected.matches += matches
                collected.tables += tables
                collected.data_sources += sources
                collected.gaps += gaps
            else:
                collected.gaps.append("Football scores and tables are off, because there is no football-data.org key")
        if "Cricket" in wanted:
            if settings.cricket_api_key:
                matches, sources, gaps = scores.load_cricket(settings.cricket_api_key, services.registry, services.http)
                collected.matches += matches
                collected.data_sources += sources
                collected.gaps += gaps
            else:
                collected.gaps.append("Cricket scores are off, because there is no CricketData key")
        return collected

    def data_findings(self, collected: Collected, task: AgentTask, services: Services) -> list[Finding]:
        zone, now = services.settings.timezone, services.now()
        sources = {s.source_id: s for s in collected.data_sources}
        results: dict[tuple[str, str], list[Match]] = {}
        fixtures: dict[str, list[Match]] = {}
        for match in collected.matches:
            if match.starts_at is None:
                continue
            day = match.starts_at.astimezone(zone).date()
            if match.finished and match.score and task.window.holds(day):
                results.setdefault((match.sport, match.competition), []).append(match)
            elif match.starts_at > now:
                fixtures.setdefault(match.sport, []).append(match)

        findings = []
        for (sport, competition), matches in results.items():
            days = {m.starts_at.astimezone(zone).date() for m in matches}
            finding = self._from_matches(
                f"{competition}: results",
                sport,
                [_result(m) for m in matches[:12]],
                matches[0].source_id,
                sources,
                Level.MEDIUM,
                key=f"results-{competition}",
            )
            finding.event_date = days.pop() if len(days) == 1 else None
            finding.event_date_note = "From the data provider." if finding.event_date else "Several match days."
            findings.append(finding)
        for sport, matches in fixtures.items():
            matches.sort(key=lambda m: m.starts_at)
            lines = [f"{m.home} v {m.away}, {m.competition}, {time_label(m.starts_at, zone)}." for m in matches[:10]]
            finding = self._from_matches(
                f"{sport}: coming up", sport, lines, matches[0].source_id, sources, Level.LOW, key=f"fixtures-{sport}"
            )
            finding.event_date_note = f"From {day_label(matches[0].starts_at.astimezone(zone).date())}."
            findings.append(finding)
        return findings

    def _from_matches(self, headline, topic, lines, source_id, sources, importance, key) -> Finding:
        claims = [Claim(text=t, part="what", kind=Kind.FACT, basis=Basis.DATA, source_ids=[source_id]) for t in lines]
        lead = sources[source_id]
        finding = make_finding(self.name, topic, headline, claims, [lead], lead, importance, key=key)
        finding.written_by = "data"
        return finding


def _result(match: Match) -> str:
    if match.sport == "Football":
        return f"{match.home} {match.score} {match.away}."
    return f"{match.home} v {match.away}: {match.score}. {match.status}".rstrip(".") + "."

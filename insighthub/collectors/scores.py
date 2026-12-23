"""Match results, fixtures and league tables: football-data.org and CricketData.org."""

from __future__ import annotations

from datetime import date

from ..dates import read_timestamp
from ..registry import Registry
from ..schemas import Evidence, Match, SourceRecord, SourceType, TableRow, utc_now
from ..text import source_id_for
from .http import FetchError, Http

FOOTBALL_URL = "https://api.football-data.org/v4"
CRICKET_URL = "https://api.cricapi.com/v1/currentMatches"

_FOOTBALL_STATUS = {
    "SCHEDULED": "Scheduled",
    "TIMED": "Scheduled",
    "IN_PLAY": "Live",
    "PAUSED": "Half-time",
    "FINISHED": "Finished",
    "AWARDED": "Finished (awarded)",
    "POSTPONED": "Postponed",
    "SUSPENDED": "Suspended",
    "CANCELLED": "Cancelled",
}


def _provider_record(key: str, title: str, lines: list[str], registry: Registry) -> SourceRecord:
    publisher = registry.publishers[key]
    page = publisher.page_for()
    return SourceRecord(
        source_id=source_id_for(page),
        url=page,
        title=title,
        publisher=publisher.name,
        owner=publisher.group,
        source_type=SourceType.DATA,
        evidence=Evidence.DATA,
        retrieved_at=utc_now(),
        summary="\n".join(lines),
        topics=["Football" if key == "football_data" else "Cricket"],
        collected_by=key,
    )


def load_football(
    start: date, end: date, token: str, registry: Registry, http: Http
) -> tuple[list[Match], list[TableRow], list[SourceRecord], list[str]]:
    headers, gaps = {"X-Auth-Token": token}, []
    source_id = source_id_for(registry.publishers["football_data"].page_for())
    matches: list[Match] = []
    try:
        data = http.get(
            f"{FOOTBALL_URL}/matches",
            params={
                "competitions": ",".join(registry.football_competitions),
                "dateFrom": start.isoformat(),
                "dateTo": end.isoformat(),
            },
            headers=headers,
        ).json()
        matches = [_football_match(m, source_id) for m in data.get("matches", [])]
    except (FetchError, ValueError, KeyError) as error:
        gaps.append(f"Football results: {error}")

    rows: list[TableRow] = []
    for code in registry.football_tables:
        name = registry.football_competitions.get(code, code)
        try:
            data = http.get(f"{FOOTBALL_URL}/competitions/{code}/standings", headers=headers).json()
        except (FetchError, ValueError) as error:
            gaps.append(f"{name} table: {error}")
            continue
        overall = next((t for t in data.get("standings", []) if t.get("type") == "TOTAL"), None)
        for row in (overall or {}).get("table", []):
            rows.append(
                TableRow(
                    competition=name,
                    position=row["position"],
                    team=row["team"].get("shortName") or row["team"]["name"],
                    played=row["playedGames"],
                    won=row["won"],
                    drawn=row["draw"],
                    lost=row["lost"],
                    goal_difference=row["goalDifference"],
                    points=row["points"],
                    source_id=source_id,
                )
            )
    if not matches and not rows:
        return [], [], [], gaps
    lines = [match_line(m) for m in matches]
    lines += [f"{r.competition} table: {r.position}. {r.team}, {r.points} points from {r.played} games." for r in rows]
    return matches, rows, [_provider_record("football_data", "Match results and tables", lines, registry)], gaps


def _football_match(raw: dict, source_id: str) -> Match:
    full_time = (raw.get("score") or {}).get("fullTime") or {}
    home, away = full_time.get("home"), full_time.get("away")
    status = raw.get("status", "")
    return Match(
        sport="Football",
        competition=(raw.get("competition") or {}).get("name", ""),
        home=_team(raw.get("homeTeam")),
        away=_team(raw.get("awayTeam")),
        starts_at=read_timestamp(raw.get("utcDate")),
        status=_FOOTBALL_STATUS.get(status, status.replace("_", " ").capitalize()),
        score=f"{home}–{away}" if home is not None and away is not None else "",
        finished=status in {"FINISHED", "AWARDED"},
        source_id=source_id,
    )


def _team(raw: dict | None) -> str:
    raw = raw or {}
    return raw.get("shortName") or raw.get("name") or "To be decided"


def load_cricket(api_key: str, registry: Registry, http: Http) -> tuple[list[Match], list[SourceRecord], list[str]]:
    try:
        data = http.get(CRICKET_URL, params={"apikey": api_key, "offset": "0"}).json()
    except (FetchError, ValueError) as error:
        return [], [], [f"Cricket results: {error}"]
    if data.get("status") != "success":
        return [], [], [f"Cricket results: {data.get('reason') or 'the provider refused the request'}"]

    source_id, matches = source_id_for(registry.publishers["cricket_data"].page_for()), []
    for raw in data.get("data") or []:
        teams = raw.get("teams") or []
        if len(teams) != 2:
            continue
        innings = [
            f"{s.get('inning', '').removesuffix(' Inning 1').removesuffix(' Inning 2')} {s.get('r')}/{s.get('w')} ({s.get('o')} ov)"
            for s in raw.get("score") or []
        ]
        kind = (raw.get("matchType") or "").upper()
        matches.append(
            Match(
                sport="Cricket",
                competition=_series(raw.get("name", "")) or kind,
                home=teams[0],
                away=teams[1],
                starts_at=read_timestamp(raw.get("dateTimeGMT")),
                status=raw.get("status") or "",
                score="; ".join(innings),
                finished=bool(raw.get("matchEnded")),
                source_id=source_id,
            )
        )
    if not matches:
        return [], [], []
    lines = [match_line(m) for m in matches]
    return matches, [_provider_record("cricket_data", "Current cricket matches", lines, registry)], []


def _series(name: str) -> str:
    """'India vs Australia, 3rd ODI, Australia tour of India' -> '3rd ODI, Australia tour of India'."""
    return name.split(", ", 1)[1] if ", " in name else ""


def match_line(match: Match) -> str:
    when = f" on {match.starts_at:%Y-%m-%d}" if match.starts_at else ""
    score = f" {match.score}." if match.score else ""
    return f"{match.competition}: {match.home} v {match.away}{when}.{score} {match.status}".strip().rstrip(".") + "."

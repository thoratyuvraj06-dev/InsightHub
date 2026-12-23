"""An invented world for trying the app without keys or internet.

Nothing here is real: the outlets use .example addresses, which can never belong
to anyone, and every story is made up. The real agents, graph, verification and
database run on it. The stand-in for the AI model follows a script that contains
deliberate mistakes, so you can see what the Source Verification Agent catches.
"""

from __future__ import annotations

import html
import json
import re
from datetime import UTC, date, datetime, timedelta
from urllib.parse import parse_qs

import httpx
import numpy as np
import pandas as pd

from .collectors.http import Http, Pacer
from .config import ROOT, load_settings
from .registry import Registry
from .schemas import (
    CheckDraft,
    CrossMarketDraft,
    ImmigrationStoryDraft,
    PlanDraft,
    ReportDraft,
    StoryDraft,
    TriageDraft,
    utc_now,
)
from .services import Services
from .storage import Storage

FEEDS = "https://feeds.example"


# ---------------------------------------------------------------- the invented stories


def _stories(day: date) -> list[dict]:
    """`day` is the report day. Each story lists its text and what the scripted model writes about it."""
    weekday = f"{day:%A}"
    last_week = day - timedelta(days=6)
    return [
        {
            "feeds": {"gazette": "world", "times": "world"},
            "title": {
                "gazette": "Sample City opens its first metro line",
                "times": "First metro line opens in Sample City",
            },
            "text": {
                "gazette": f"Sample City opened its first metro line on {weekday}. The line is 42 kilometers long and has 12 "
                "stations. Mayor Ana Example said the line would carry 90,000 passengers a day. About 3,000 people came to "
                "the opening. Construction took six years and was delayed twice by flooding. The city plans a second line "
                "but has not yet found the money for it. Bus routes in the north of the city will change next month so that "
                "they meet the trains.",
                "times": f"The first metro line in Sample City opened on {weekday}, with 12 stations over 42 kilometers. Around "
                "5,000 people attended the ceremony, organizers said. Tickets cost the same as a bus ride for the first three "
                "months. The transport workers' union said it had not agreed staffing levels for night trains. A second line "
                "is planned, but the council has not approved a budget.",
            },
            "topic": "International",
            "importance": "High",
            "event_date": (day.isoformat(), f"on {weekday}"),
            "facts": [
                (
                    "Sample City opened its first metro line, 42 kilometers long with 12 stations.",
                    ["gazette", "times"],
                    "news_report",
                ),
                ("The mayor said it would carry 90,000 passengers a day.", ["gazette"], "official_statement"),
                ("The project cost 900 million.", ["gazette"], "news_report"),  # deliberate mistake: not in any source
            ],
            "impact": [("Bus passengers in the north of the city may need to change how they travel.", ["gazette"])],
            "outlook": [
                ("A second line could follow if the council approves a budget.", ["times"]),
                ("The second line will open within two years.", ["times"]),  # deliberate mistake: stated as certain
            ],
            "affected": ["Residents of Sample City", "Transport workers"],
            "conflict": ("how many people came", [("About 3,000 people", "gazette"), ("Around 5,000 people", "times")]),
        },
        {
            "feeds": {"times": "world"},
            "title": {"times": "How Sample Valley is recovering from the storm"},
            "text": {
                "times": f"The storm that hit Sample Valley on {last_week.day} {last_week:%B} damaged 200 homes. Volunteers have "
                "repaired half of them so far, the valley council said. Schools reopened this week. Farmers say the harvest will "
                "be late, and some have asked for loans to replace lost equipment. Engineers are still checking two bridges."
            },
            "topic": "Emergencies and disasters",
            "importance": "Medium",
            "event_date": (last_week.isoformat(), f"on {last_week.day} {last_week:%B}"),
            "facts": [("A storm in Sample Valley damaged 200 homes, and half have been repaired.", ["times"], "news_report")],
            "impact": [("Farmers could face a late harvest.", ["times"])],
            "outlook": [],
            "affected": ["Farmers in Sample Valley"],
        },
        {
            "feeds": {"gazette": "politics", "herald": "politics"},
            "title": {
                "gazette": "Sample assembly passes housing bill",
                "herald": "Housing bill clears Sample assembly after long debate",
            },
            "text": {
                "gazette": f"The Sample assembly passed the housing bill on {weekday} by 61 votes to 48. It lets towns build on "
                "unused public land. The housing minister said the first site is next to the new metro line in Sample City. "
                "Opposition leader Sam Placeholder alleged that the sites were chosen to favor donors. The minister rejected "
                "that. Towns must publish their plans before building starts, and residents get 60 days to comment.",
                "herald": f"Lawmakers in the Sample assembly approved the housing bill, 61 to 48, on {weekday}. The bill opens unused "
                "public land to building. Tenant groups welcomed it but asked for rent limits. The governor has two weeks to "
                "sign it. A budget office report said the effect on rents is unclear.",
            },
            "topic": "Global politics",
            "importance": "High",
            "event_date": (day.isoformat(), f"on {weekday}"),
            "facts": [
                ("The Sample assembly passed the housing bill by 61 votes to 48.", ["gazette", "herald"], "news_report"),
                (
                    "The opposition leader alleged that sites were chosen to favor donors. The minister rejected that.",
                    ["gazette"],
                    "allegation",
                ),
            ],
            "impact": [("Towns could now use public land for housing, after a comment period.", ["gazette"])],
            "outlook": [("The bill may become law within two weeks if the governor signs it.", ["herald"])],
            "affected": ["Tenants", "Town councils"],
        },
        {
            "feeds": {"ministry": "bank"},
            "title": {"ministry": "Sample Central Bank keeps its rate at 5.25 percent"},
            "text": {
                "ministry": f"The Sample Central Bank kept its main interest rate at 5.25 percent on {weekday}. The committee voted 6 "
                "to 3. It said inflation had fallen to 3.1 percent and that it would need more evidence before a cut. The next "
                "meeting is in February. The bank also published new forecasts for growth and prices, and said that energy costs "
                "remain the main risk to its outlook."
            },
            "topic": "Central banks and interest rates",
            "importance": "High",
            "event_date": (day.isoformat(), f"on {weekday}"),
            "facts": [
                ("The Sample Central Bank kept its main interest rate at 5.25 percent.", ["ministry"], "official_statement"),
                ("It said inflation had fallen to 3.1 percent.", ["ministry"], "official_statement"),
            ],
            "impact": [("Borrowing costs may stay where they are until the next meeting.", ["ministry"])],
            "outlook": [("A cut could come later if inflation keeps falling.", ["ministry"])],
            "affected": ["Borrowers", "Savers"],
        },
        {
            "feeds": {"times": "sport"},
            "title": {"times": "Example Rovers go top with a late winner"},
            "text": {
                "times": f"Example Rovers beat Sample United 2-1 on {weekday} to go top of the Sample League. Lee Fiction scored in the "
                "88th minute, his ninth goal of the season. United had led at half-time. Rovers captain Jo Madeup left the field "
                "with a knee injury and will have a scan. Rovers play Placeholder Town next."
            },
            "topic": "Football",
            "importance": "Medium",
            "event_date": (day.isoformat(), f"on {weekday}"),
            "facts": [
                ("Example Rovers beat Sample United 2-1 to go top of the Sample League.", ["times"], "news_report"),
                ("Captain Jo Madeup left the field with a knee injury.", ["times"], "news_report"),
            ],
            "impact": [("Rovers may have to play without their captain.", ["times"])],
            "outlook": [("The scan could show whether he is out for longer.", ["times"])],
            "affected": ["Example Rovers"],
        },
        {
            "feeds": {"herald": "tech", "gazette": "tech"},
            "title": {
                "herald": "Sample Labs releases a small AI model that runs on a phone",
                "gazette": "Sample Labs shows AI model small enough for phones",
            },
            "text": {
                "herald": f"Sample Labs released a small language model on {weekday} that runs on a phone without a connection. The "
                "company said it matches larger models on short summaries. Outside researchers have not tested that yet. The model "
                "is free for schools. It needs 4 gigabytes of memory, and the company plans versions in more languages.",
                "gazette": f"A language model from Sample Labs, released on {weekday}, is small enough to run on a phone. The company says "
                "nothing leaves the device. Teachers in three towns will try it next term. Privacy groups asked for an independent "
                "review before it is used with children.",
            },
            "topic": "Technology and AI",
            "importance": "Medium",
            "event_date": (day.isoformat(), f"on {weekday}"),
            "facts": [
                ("Sample Labs released a small language model that runs on a phone.", ["herald", "gazette"], "news_report"),
                (
                    "The company said it matches larger models on short summaries. Outside researchers have not tested that.",
                    ["herald"],
                    "official_statement",
                ),
            ],
            "impact": [("Schools may be able to use it without sending pupils' text elsewhere.", ["gazette"])],
            "outlook": [("An independent review could follow, as privacy groups have asked.", ["gazette"])],
            "affected": ["Schools", "App developers"],
        },
        {
            "feeds": {"gazette": "health"},
            "title": {"gazette": "Fewer flu cases in Sample Region this month"},
            "text": {
                "gazette": f"Doctors in Sample Region recorded 1,150 flu cases this month, down from 1,900 in the same month last year, "
                f"the health office said on {weekday}. It said more people had been vaccinated. Hospitals reported no shortage of "
                "beds. The office still advises older people to get a vaccine. Schools will report absences every week until March."
            },
            "topic": "Health",
            "importance": "Medium",
            "event_date": (day.isoformat(), f"on {weekday}"),
            "facts": [
                (
                    "Sample Region recorded 1,150 flu cases this month, down from 1,900 a year earlier.",
                    ["gazette"],
                    "official_statement",
                )
            ],
            "impact": [("Cases fell because the winter was mild.", ["gazette"])],  # deliberate mistake: an invented cause
            "outlook": [],
            "affected": ["Older people", "Hospitals"],
        },
    ]


REGISTER = [
    # title, type, action, days until effect, days until comments close, days since publication, abstract, who
    ("Sample rule on student work forms", "Rule", "Final rule.", 45, None, 9,
     "The Sample Agency is changing Form X-100, which students file to ask for work permission. The final rule lets schools "
     "file the form online and removes one paper copy. Forms filed before the effective date follow the old steps.",
     "Students who file Form X-100, and their schools."),
    ("Sample proposal on work visa registration fees", "Proposed Rule", "Notice of proposed rulemaking.", None, 30, 20,
     "The Sample Agency proposes to raise the registration fee for the sample work visa from 10 to 25. It asks employers and "
     "workers to comment before it decides.",
     "Employers who register workers for the sample work visa."),
    ("Sample rule on visa interview appointments", "Rule", "Final rule.", -15, None, 60,
     "The Sample Agency now lets applicants for a visa interview change their appointment twice without a new fee.",
     "Applicants for a visa interview."),
]  # fmt: skip


# ---------------------------------------------------------------- the invented web


def demo_registry() -> Registry:
    def outlet(key: str, name: str, kind: str = "news", **more) -> dict:
        return {"key": key, "name": name, "type": kind, "domains": [f"{key}.example"], **more}

    def feed(name: str, publisher: str, **topics: str) -> dict:
        return {
            "id": name,
            "publisher": publisher,
            "url": f"{FEEDS}/{publisher}/{name.split('_')[-1]}",
            "confirmed": True,
            "for": topics,
        }

    return Registry.model_validate(
        {
            "publishers": {
                "gazette": outlet("gazette", "Sample Gazette"),
                "times": outlet("times", "Sample Times"),
                "herald": outlet("herald", "Sample Herald"),
                "ministry": outlet("ministry", "Sample Ministry", "official"),
                "fed_register": outlet("register", "Sample Register", "official"),
                "yahoo": outlet("prices", "Sample Prices", "data", page="https://prices.example/{id}"),
                "fred": outlet("figures", "Sample Figures", "data", page="https://figures.example/{id}"),
                "football_data": outlet("scores", "Sample Scores", "data", page="https://scores.example/football"),
                "cricket_data": outlet("cricket", "Sample Cricket Scores", "data", page="https://cricket.example/"),
            },
            "feeds": [
                feed("gazette_world", "gazette", daily_news="International"),
                feed("times_world", "times", daily_news="International"),
                feed("gazette_politics", "gazette", political="Global politics", daily_news="Politics"),
                feed("herald_politics", "herald", political="Global politics"),
                feed("ministry_bank", "ministry", financial="Central banks and interest rates"),
                feed("times_sport", "times", sports="Football"),
                feed("herald_tech", "herald", additional="Technology and AI"),
                feed("gazette_tech", "gazette", additional="Technology and AI"),
                feed("gazette_health", "gazette", additional="Health"),
                feed("times_offline", "times", additional="Science and research"),
            ],
            "pages": [],
            "federal_register": {"searches": [{"term": '"Sample Agency"', "topic": "Other immigration"}]},
            "news_searches": [
                {"id": "ferry", "agent": "daily_news", "topic": "International", "query": "sample ferry"},
            ],
            "markets": [
                {"symbol": "^NSEI", "name": "Sample India index", "group": "Index", "region": "India"},
                {"symbol": "^GSPC", "name": "Sample US index", "group": "Index", "region": "United States"},
                {"symbol": "^FTSE", "name": "Sample UK index", "group": "Index", "region": "United Kingdom"},
                {"symbol": "^N225", "name": "Sample Japan index", "group": "Index", "region": "Japan"},
                {
                    "symbol": "BZ=F",
                    "name": "Sample crude oil",
                    "group": "Commodity",
                    "region": "Global",
                    "unit": "USD per barrel",
                },
                {"symbol": "GC=F", "name": "Sample gold", "group": "Commodity", "region": "Global", "unit": "USD per ounce"},
                {
                    "symbol": "INR=X",
                    "name": "Sample rupee rate",
                    "group": "Currency",
                    "region": "India",
                    "unit": "rupees per dollar",
                },
            ],
            "market_pairs": [
                {"first": "^GSPC", "second": "^NSEI", "lag": 1},
                {"first": "BZ=F", "second": "INR=X", "lag": 0},
            ],
            "economy": [{"series": "UNRATE", "name": "Sample unemployment rate", "unit": "%"}],
            "football_competitions": {"PL": "Sample League"},
            "football_tables": ["PL"],
        }
    )


def demo_transport(now: datetime, day: date) -> httpx.MockTransport:
    stories = _stories(day)
    published = datetime(day.year, day.month, day.day, 20, 30, tzinfo=UTC)

    def address(outlet: str, story: dict) -> str:
        return f"https://{outlet}.example/{re.sub(r'[^a-z0-9]+', '-', story['title'][outlet].lower()).strip('-')}"

    def feed_xml(outlet: str, section: str) -> str:
        items = "".join(
            f"<item><title>{html.escape(s['title'][outlet])}</title><link>{address(outlet, s)}</link>"
            f"<pubDate>{published:%a, %d %b %Y %H:%M:%S GMT}</pubDate>"
            f"<description>{html.escape('. '.join(s['text'][outlet].split('. ')[:2]))}.</description></item>"
            for s in stories
            if s["feeds"].get(outlet) == section
        )
        return f'<?xml version="1.0"?><rss version="2.0"><channel><title>{outlet}</title>{items}</channel></rss>'

    def register_documents() -> list[dict]:
        today = now.date()
        return [
            {
                "title": title,
                "type": kind,
                "abstract": abstract,
                "document_number": f"SAMPLE-{number}",
                "html_url": f"https://register.example/documents/sample-{number}",
                "publication_date": (today - timedelta(days=age)).isoformat(),
                "effective_on": (today + timedelta(days=starts)).isoformat() if starts is not None else None,
                "comments_close_on": (today + timedelta(days=closes)).isoformat() if closes is not None else None,
                "action": action,
                "dates": "",
                "agencies": [{"name": "Sample Agency"}],
            }
            for number, (title, kind, action, starts, closes, age, abstract, _) in enumerate(REGISTER, start=1)
        ]

    def answer(request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        if path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        if host == "feeds.example":
            _, outlet, section = path.split("/")
            if section == "offline":
                return httpx.Response(404)
            return httpx.Response(200, text=feed_xml(outlet, section))
        if host == "api.gdeltproject.org":
            found = [
                {
                    "url": "https://herald.example/ferry",
                    "title": "Sample Lake ferry stops running for repairs",
                    "seendate": f"{published:%Y%m%dT%H%M%SZ}",
                    "domain": "herald.example",
                }
            ]
            wanted = "ferry" in parse_qs(request.url.query.decode()).get("query", [""])[0]
            return httpx.Response(200, json={"articles": found if wanted else []})
        if host == "www.federalregister.gov":
            return httpx.Response(200, json={"results": register_documents()})
        if host == "api.stlouisfed.org":
            return httpx.Response(
                200, json={"observations": [{"date": "2026-11-01", "value": "4.2"}, {"date": "2026-10-01", "value": "4.3"}]}
            )
        if host == "api.football-data.org":
            return httpx.Response(200, json=_football(path, day))
        if host == "api.cricapi.com":
            return httpx.Response(200, json=_cricket(day))
        for story in stories:
            for outlet in story["feeds"]:
                if str(request.url) == address(outlet, story):
                    body = "".join(f"<p>{html.escape(s)}.</p>" for s in story["text"][outlet].rstrip(".").split(". "))
                    page = f"<html><head><title>{html.escape(story['title'][outlet])}</title></head><body><article><h1>{html.escape(story['title'][outlet])}</h1>{body}</article></body></html>"
                    return httpx.Response(200, text=page, headers={"content-type": "text/html; charset=utf-8"})
        return httpx.Response(404)

    return httpx.MockTransport(answer)


def _football(path: str, day: date) -> dict:
    teams = ["Example Rovers", "Sample United", "Placeholder Town", "Demo City"]
    if path.endswith("/standings"):
        rows = [(0, 15, 10, 3, 2, 14), (1, 15, 9, 5, 1, 12), (3, 15, 7, 4, 4, 5), (2, 15, 4, 3, 8, -6)]
        table = [
            {
                "position": i, "team": {"name": teams[t], "shortName": teams[t]}, "playedGames": played, "won": won,
                "draw": drawn, "lost": lost, "goalDifference": gd, "points": won * 3 + drawn,
            }
            for i, (t, played, won, drawn, lost, gd) in enumerate(rows, start=1)
        ]  # fmt: skip
        return {"standings": [{"type": "TOTAL", "table": table}]}

    def match(home: int, away: int, offset: int, status: str, score: tuple | None) -> dict:
        when = datetime(day.year, day.month, day.day, 19, 0, tzinfo=UTC) + timedelta(days=offset)
        goals = {"home": score[0], "away": score[1]} if score else {"home": None, "away": None}
        return {
            "utcDate": f"{when:%Y-%m-%dT%H:%M:%SZ}", "status": status, "competition": {"name": "Sample League"},
            "homeTeam": {"shortName": teams[home]}, "awayTeam": {"shortName": teams[away]}, "score": {"fullTime": goals},
        }  # fmt: skip

    return {
        "matches": [
            match(0, 1, 0, "FINISHED", (2, 1)),
            match(3, 2, 0, "FINISHED", (0, 0)),
            match(2, 0, 3, "TIMED", None),
            match(1, 3, 3, "TIMED", None),
        ]
    }


def _cricket(day: date) -> dict:
    return {
        "status": "success",
        "data": [
            {
                "name": "Sample XI vs Example XI, 2nd ODI, Sample Trophy",
                "matchType": "odi",
                "status": "Sample XI won by 24 runs",
                "dateTimeGMT": f"{day.isoformat()}T09:00:00",
                "teams": ["Sample XI", "Example XI"],
                "score": [
                    {"r": 268, "w": 7, "o": 50, "inning": "Sample XI Inning 1"},
                    {"r": 244, "w": 10, "o": 47.2, "inning": "Example XI Inning 1"},
                ],
                "matchStarted": True,
                "matchEnded": True,
            }
        ],
    }


def demo_history(day: date):
    """Random prices. The Indian index is built to follow the US one a day later."""
    rng = np.random.default_rng(7)
    days = pd.bdate_range(end=pd.Timestamp(day), periods=125, tz="Asia/Kolkata")
    us = rng.normal(0.0004, 0.009, len(days))
    oil = rng.normal(0, 0.017, len(days))
    moves = {
        "^GSPC": (us, 6800),
        "^NSEI": (0.45 * np.concatenate([[0], us[:-1]]) + rng.normal(0.0002, 0.007, len(days)), 25800),
        "^FTSE": (0.5 * us + rng.normal(0, 0.006, len(days)), 9400),
        "^N225": (0.4 * np.concatenate([[0], us[:-1]]) + rng.normal(0, 0.01, len(days)), 48500),
        "BZ=F": (oil, 66),
        "GC=F": (rng.normal(0.0006, 0.009, len(days)), 4100),
        "INR=X": (0.05 * oil + rng.normal(0.0001, 0.0022, len(days)), 88),
    }

    closed_at = pd.Timestamp(days[-1].date()).tz_localize("UTC") + pd.Timedelta(hours=21)

    def load(symbol: str):
        steps, start = moves[symbol]
        return pd.Series(start * np.cumprod(1 + steps), index=days), {"regularMarketTime": closed_at}

    return load


# ---------------------------------------------------------------- the scripted stand-in for the AI model


class ScriptedModel:
    """Answers from the script above. It has the same interface as insighthub.llm.LLM."""

    def __init__(self, day: date):
        self.stories = _stories(day)
        self.usage: dict = {}
        self.usable, self.stopped_because = True, None

    def ask(self, schema, instructions: str, content: str, lead: bool = False):
        if issubclass(schema, StoryDraft):
            return self._story(schema, content)
        return {
            PlanDraft: self._plan,
            TriageDraft: self._triage,
            CheckDraft: self._check,
            CrossMarketDraft: self._cross_market,
            ReportDraft: self._report,
        }[schema](content)

    def _plan(self, content: str) -> PlanDraft:
        from .agents.main_agent import plan_by_keywords

        return plan_by_keywords(content.split("QUESTION: ", 1)[1])

    def _triage(self, content: str) -> TriageDraft:
        picks = []
        for line in content.splitlines():
            parts = [p.strip() for p in line.split(" | ")]
            if re.fullmatch(r"I\d+", parts[0]) and len(parts) >= 4:
                story = next((s for s in self.stories if parts[3] in s["title"].values()), None)
                topic, importance = (story["topic"], story["importance"]) if story else (parts[1], "Low")
                picks.append({"item": parts[0], "topic": topic, "importance": importance, "same_event_as": []})
        return TriageDraft(picks=picks)

    def _story(self, schema, content: str) -> StoryDraft:
        labels = {}  # outlet -> label
        titles = []
        for label, publisher, body in _source_blocks(content):
            labels[publisher.split()[-1].lower()] = label
            titles.append(body.splitlines()[0])
        story = next((s for s in self.stories if set(titles) & set(s["title"].values())), None)
        if story is None:
            return self._plain_story(schema, content, titles[0])

        def cited(outlets: list[str]) -> list[str]:
            return [labels[o] for o in outlets if o in labels] or ["S1"]

        conflicts = []
        if "conflict" in story and len(labels) > 1:
            point, versions = story["conflict"]
            conflicts = [{"point": point, "versions": [{"text": t, "source_ids": cited([o])} for t, o in versions]}]
        return StoryDraft(
            headline=titles[0],
            topic=story["topic"],
            event_date=story["event_date"][0],
            event_date_words=story["event_date"][1],
            facts=[{"text": t, "source_ids": cited(o), "basis": b} for t, o, b in story["facts"]],
            why=[],
            impact=[{"text": t, "source_ids": cited(o)} for t, o in story["impact"]],
            outlook=[{"text": t, "source_ids": cited(o)} for t, o in story["outlook"]],
            affected=story["affected"],
            importance=story["importance"],
            conflicts=conflicts,
        )

    @staticmethod
    def _plain_story(schema, content: str, title: str) -> StoryDraft:
        """For items outside the script: rules, and the headline that has no article behind it."""
        body = _source_blocks(content)[0][2]
        rule = next((r for r in REGISTER if r[0] == title), None)
        told = re.split(r"(?<=\.)\s+", rule[6])[:2] if rule else [title + "."]
        fields = {
            "headline": title,
            "topic": "Other immigration" if rule else "International",
            "event_date": None,
            "event_date_words": None,
            "facts": [
                {"text": t, "source_ids": ["S1"], "basis": "official_statement" if rule else "news_report"} for t in told
            ],
            "why": [],
            "impact": [{"text": "People who use this process may need to prepare for the change.", "source_ids": ["S1"]}]
            if rule
            else [],
            "outlook": [],
            "affected": [],
            "importance": "Medium" if rule else "Low",
            "conflicts": [],
        }
        if schema is not ImmigrationStoryDraft:
            return StoryDraft(**fields)
        return ImmigrationStoryDraft(
            **fields,
            who_is_affected=rule[7] if rule else body[:80],
            court_action="none_mentioned",
            court_action_source_ids=[],
            case_by_case=True,
        )

    @staticmethod
    def _check(content: str) -> CheckDraft:
        """Finds, for every claim, the source sentence that shares most of its words."""
        blocks = [(label, body) for label, _, body in _source_blocks(content)]
        checks = []
        for line in content.split("<source", 1)[0].splitlines():
            parts = [p.strip() for p in line.split(" | ")]
            if not re.fullmatch(r"[CW]\d+", parts[0]):
                continue
            claim, kind = parts[-1], parts[1]
            words = set(re.findall(r"[a-z0-9]{3,}", claim.lower()))
            backing, quotes = [], []
            for label, body in blocks:
                best = max(
                    re.split(r"(?<=[.!?])\s+|\n", body), key=lambda s: len(words & set(re.findall(r"[a-z0-9]{3,}", s.lower())))
                )
                shared = len(words & set(re.findall(r"[a-z0-9]{3,}", body.lower()))) / max(len(words), 1)
                if shared >= (0.65 if kind == "FACT" else 0.0) and best:
                    backing.append(label)
                    quotes.append(" ".join(best.split()[:24]))
            checks.append(
                {
                    "claim": parts[0],
                    "verdict": "supported" if backing else "not_supported",
                    "supporting_sources": backing,
                    "quotes": quotes,
                    "problem": "" if backing else "No source mentions this.",
                    "rewrite": None,
                }
            )
        return CheckDraft(checks=checks)

    @staticmethod
    def _cross_market(content: str) -> CrossMarketDraft:
        by_title = {body.splitlines()[0].split(" (")[0]: (label, body) for label, _, body in _source_blocks(content)}
        empty = {"facts": [], "analysis": [], "outlook": []}

        def value_line(name: str) -> dict:
            label, body = by_title[name]
            change = re.search(r"change ([+-][\d.]+)%", body).group(1)
            return {"text": f"{name} changed by {change}% on the latest trading day.", "source_ids": [label]}

        def section(first: str, second: str, analysis: str, outlook: str) -> dict:
            ids = [by_title[first][0], by_title[second][0]]
            return {
                "facts": [value_line(first), value_line(second)],
                "analysis": [{"text": analysis, "source_ids": ids}],
                "outlook": [{"text": outlook, "source_ids": ids}],
            }

        return CrossMarketDraft(
            us_markets_and_india=section(
                "Sample US index", "Sample India index",
                "India opens after New York closes, so a US move could reach Indian prices the next morning through foreign investors.",
                "If US prices swing more, Indian prices might too.",
            ),
            oil_and_india=section(
                "Sample crude oil", "Sample rupee rate",
                "India imports most of its oil, so dearer crude could raise import costs and weigh on the rupee.",
                "A further rise in crude might add to import costs.",
            ),
            rates_and_world_markets=empty,
            geopolitics_and_trade=empty,
        )  # fmt: skip

    @staticmethod
    def _report(content: str) -> ReportDraft:
        findings = {}
        for block in content.split("FINDINGS\n", 1)[1].split("\n\n"):
            found = re.match(r"\[(F\d+)\]", block)
            fact = re.search(r"^FACT \([^)]*\): (.+)$", block, re.M)
            if found and fact:
                findings[found.group(1)] = (block, fact.group(1))
        news = [(i, fact) for i, (block, fact) in findings.items() if "(Data)" not in block]
        metro = next((i for i, (block, _) in findings.items() if "metro line" in block and "housing" not in block), None)
        housing = next((i for i, (block, _) in findings.items() if "housing bill" in block), None)
        links = []
        if metro and housing:
            links.append(
                {
                    "text": "The new metro line may matter for the housing bill too, because both touch building in Sample City.",
                    "finding_ids": [metro, housing],
                }
            )
        return ReportDraft(
            summary=[{"text": fact, "finding_ids": [i]} for i, fact in news[:6]],
            connections=links,
            watch_next=[{"text": "The housing bill could become law if the governor signs it.", "finding_ids": [housing]}]
            if housing
            else [],
            not_answered=[],
        )


def _source_blocks(content: str) -> list[tuple[str, str, str]]:
    found = re.findall(r'<source id="(\w+)"([^>]*)>\n(.*?)\n</source>', content, re.S)
    return [(label, (re.search(r'publisher="([^"]*)"', head) or ["", ""])[1], body) for label, head, body in found]


# ---------------------------------------------------------------- putting it together


def demo_services(database_url: str, now: datetime | None = None, with_ai: bool = True) -> Services:
    now = now or utc_now()
    settings = load_settings()
    day = now.astimezone(settings.timezone).date() - timedelta(days=1)
    settings = type(settings)(
        **{
            **settings.__dict__,
            "database_url": database_url,
            "football_data_token": "demo",
            "cricket_api_key": "demo",
            "fred_api_key": "demo",
            "read_articles": "all",
        }
    )
    return Services(
        settings=settings,
        registry=demo_registry(),
        storage=Storage(database_url),
        http=Http(transport=demo_transport(now, day), sleep=lambda seconds: None, pacer=Pacer()),
        llm=ScriptedModel(day) if with_ai else None,
        load_history=demo_history(day),
        now=lambda: now,
    )


def build_demo() -> str:
    """Make a fresh sample database and return its address."""
    from .pipeline import run

    path = ROOT / "data" / "demo.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    for leftover in path.parent.glob("demo.db*"):
        leftover.unlink()
    url = f"sqlite:///{path.as_posix()}"
    run(services=demo_services(url))
    run(question="What do the sample stories say about housing policy?", services=demo_services(url))
    return url


if __name__ == "__main__":
    print(json.dumps({"database": build_demo()}))

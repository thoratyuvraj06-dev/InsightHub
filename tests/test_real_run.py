"""Faults seen in the first briefing made from live sources, on 21 December 2026.

The invented texts below have the same shape as what the real websites sent.
"""

import html
from dataclasses import replace
from datetime import UTC, date, datetime
from types import SimpleNamespace

import httpx
import pandas as pd
import pytest

from conftest import NOW, make_source
from insighthub.agents.base import Collected
from insighthub.agents.financial import FinancialAgent, market_sentence
from insighthub.agents.immigration import _is_relevant
from insighthub.agents.main_agent import Request
from insighthub.collectors import articles, feeds, markets, register
from insighthub.collectors.http import Http, Pacer
from insighthub.grouping import group_sources
from insighthub.pipeline import run
from insighthub.registry import load_registry
from insighthub.render import to_html, to_markdown
from insighthub.schemas import AgentName, Evidence, SourceType, TriageDraft
from insighthub.text import clean, in_latin_letters, is_a_tip, is_filler, sentences, states_something, tidy_summary

SITE = "https://www.federalregister.gov"
NOTICE = (
    "This site displays a prototype of a “Web 2.0” version of the daily Federal Register. It is not an official legal edition "
    "of the Federal Register, and does not replace the official print version."
)


def web(answers) -> Http:
    def handle(request):
        for start, answer in answers.items():
            if str(request.url).startswith(start):
                return answer(request) if callable(answer) else answer
        return httpx.Response(404)

    return Http(transport=httpx.MockTransport(handle), sleep=lambda seconds: None, pacer=Pacer())


def rss(*items) -> httpx.Response:
    rows = "".join(
        f"<item><title>{html.escape(title)}</title><link>{link}</link><pubDate>{when}</pubDate>"
        f"<description>{html.escape(text)}</description></item>"
        for title, link, when, text in items
    )
    return httpx.Response(200, text=f'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>{rows}</channel></rss>')


SUNDAY, MONDAY = "Sun, 20 Dec 2026 18:00:00 GMT", "Mon, 21 Dec 2026 15:00:00 GMT"


# ---------------------------------------------------------------- text


def test_text_that_was_escaped_twice_or_more():
    assert clean("The list has six names.&amp;amp;nbsp;") == "The list has six names."
    assert clean("&lt;p&gt;Cats &amp;amp; dogs&lt;/p&gt;") == "Cats & dogs"
    assert clean("AT&T rose, 5 < 6") == "AT&T rose, 5 < 6"


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("The rocket is moved to the pad on Thursday, Dec. 17, 2026, at the space center in Florida.", 1),
        ("It pays for work done by the agency, the U.S. Labor Department and others. It starts in March.", 2),
        ("I met J. K. Example at 5 p.m. Monday. We talked.", 2),
        ("He said “It works.” Then he left.", 2),
        ("Prices rose by Rs. 40 a liter. No. 1 on the list is oil.", 2),
    ],
)
def test_a_short_form_does_not_end_a_sentence(text, count):
    parts = sentences(text)
    assert len(parts) == count and " ".join(parts) == text


def test_what_websites_add_to_their_summaries_is_removed():
    title = "Island bid could widen the gap for students"
    assert tidy_summary(title, f"The island is a step closer. The post {title} appeared first on Example News.") == "The island is a step closer."
    assert tidy_summary("University to pay $25M", "University to pay $25M Emma Writer Mon, 12/21/2026 - 04:29 PM Byline(s) Emma Writer") == ""
    assert tidy_summary("x", "The breach hit more than 26 million people. [...]") == "The breach hit more than 26 million people."
    assert tidy_summary("x", "A new frog was described. The paper came out 15 years after its […]") == "A new frog was described."
    assert tidy_summary("x", "The bank will hold an auction on Tuesday, as under: Sl. No. Amount Tenor 1 1,25,000 28") == "The bank will hold an auction on Tuesday"
    assert tidy_summary("x", "The bridge is closed. Continue reading...") == "The bridge is closed."
    assert tidy_summary("x", "Children who read more do better at school.") == "Children who read more do better at school."
    begins_alike = "Heavy rain in the north is expected until Tuesday."
    assert tidy_summary("Heavy rain in the north", begins_alike) == begins_alike


def test_only_statements_count_as_facts():
    assert not states_something("Do you agree with the coach and his choices?")
    assert not states_something("The paper came out fifteen years after its…")
    assert not states_something("Amount (crore) Tenor (day) Window 1 1,25,000 28 09:30 AM to 10:00 AM January 19, 2027 2.")
    assert states_something("The minister says the meeting was good for everyone in the state")  # many summaries have no full stop
    assert states_something("The agency received 343,981 forms for 2027, down 26.9 percent from 470,342.")


def test_tips_and_fillers_are_recognized():
    assert is_a_tip("Example Bank, Sample Power and more: broker shares New Year 2027 picks; check targets")
    assert is_a_tip("Rocket shares are in children's accounts. This is the best way to use that investment.")
    assert not is_a_tip("Sample Power shares fall 3% after results")
    assert is_filler("Who has made the team of the week?") and is_filler("Seven of the biggest discoveries this year")
    assert not is_filler("Council recommends a new secretary-general")


def test_other_scripts_are_recognized():
    assert not in_latin_letters("विश्व ध्यान दिवस 2026 मनाया गया")
    assert in_latin_letters("Müller trifft Šarić") and in_latin_letters("2-0")


# ---------------------------------------------------------------- feeds


def test_items_that_no_report_can_use_are_left_out(registry):
    pib = next(f for f in registry.feeds if f.id == "pib_releases")
    page = rss(
        ("विश्व ध्यान दिवस 2026 मनाया गया", "https://pib.gov.in/PressReleasePage.aspx?PRID=1", SUNDAY, "मंत्रालय ने दिवस मनाया"),
        ("Ministry opens a new laboratory", "https://pib.gov.in/PressReleasePage.aspx?PRID=2", SUNDAY, "The laboratory tests water."),
    )
    assert [i.title for i in feeds.read_feed(pib, web({pib.url: page}))] == ["Ministry opens a new laboratory"]

    alerts = next(f for f in registry.feeds if f.id == "gdacs_alerts")
    page = rss(
        ("Green forest fire notification in Exampleland", "https://www.gdacs.org/report.aspx?eventid=1", SUNDAY, "A small fire."),
        ("Orange earthquake alert in Exampleland", "https://www.gdacs.org/report.aspx?eventid=2", SUNDAY, "A strong earthquake."),
    )
    assert [i.title for i in feeds.read_feed(alerts, web({alerts.url: page}))] == ["Orange earthquake alert in Exampleland"]


def test_news_from_abroad_in_an_indian_feed_is_filed_as_world_news(registry):
    feed = next(f for f in registry.feeds if f.id == "ndtv_top")
    page = rss(
        ("WATCH: Leaders meet in the capital", "https://www.ndtv.com/world-news/leaders-meet-1", SUNDAY, "They met on Sunday."),
        ("Police freeze accounts", "https://www.ndtv.com/india-news/police-freeze-2", SUNDAY, "They froze 57 accounts."),
    )
    items = feeds.read_feed(feed, web({feed.url: page}))
    assert items[0].title == "Leaders meet in the capital"
    assert [s.topics for s in feeds.to_sources(feed, "Indian politics", items, registry)] == [["Global politics"], ["Indian politics"]]
    assert feeds.to_sources(feed, "National: India", items, registry)[0].topics == ["International"]


# ---------------------------------------------------------------- the Federal Register


def record(title, number, kind="Presidential Document", abstract=None):
    return {
        "title": title, "type": kind, "abstract": abstract, "document_number": number, "publication_date": "2026-09-23",
        "html_url": f"{SITE}/documents/2026/09/23/{number}/x", "effective_on": None, "action": None, "dates": None,
        "comments_close_on": None, "agencies": [],
    }  # fmt: skip


def xml(*paragraphs) -> httpx.Response:
    rows = "".join(f"<FP>{p}</FP>" for p in paragraphs)
    return httpx.Response(200, text=f'<PRESDOCU><PROCLA><TITLE3>Title 3—</TITLE3><HD SOURCE="HED">T</HD>{rows}</PROCLA></PRESDOCU>')


ENTRY = xml(
    "The H-1B program was created to bring workers with special skills to the United States.",
    "Proclamation 10973 restricted the entry of certain H–1B workers for 12 months.<PRTPAGE P=\"99999\"/>",
    "NOW, THEREFORE, I, J. Q. EXAMPLE, President of the United States of America, hereby find that the entry should be subject to restrictions.",
    '<E T="04">Section 1</E>. The restriction on the entry of certain H-1B workers is extended until September 21, 2027.',
    "This proclamation shall be implemented consistent with applicable law.",
)
LABOR_DAY = xml(
    "On Labor Day we honor the workers of this country and everything that they have built over many generations.",
    "My Administration has acted on wages, on training and on the H-1B program, and it will keep doing so in the coming year.",
    "I call upon all citizens to observe this day with appropriate programs, ceremonies and activities.",
)
FEE = "The Department proposes a fee for certain H-1B petitions, payable at the time of filing."


def register_answers(more=None):
    return {
        f"{SITE}/robots.txt": httpx.Response(200, text="User-agent: *\nAllow: /"),
        register.URL: httpx.Response(
            200,
            json={
                "results": [
                    record("Restriction on Entry of Certain Nonimmigrant Workers", "2026-19554"),
                    record("Labor Day, 2026", "2026-18573"),
                    record("Fee for Certain H-1B Petitions", "C1-2026-17324", kind="Proposed Rule"),
                    record("Fee for Certain H-1B Petitions", "2026-17324", kind="Proposed Rule", abstract=FEE),
                ]
            },
        ),
        f"{SITE}/documents/full_text/xml/2026/09/23/2026-19554.xml": ENTRY,
        f"{SITE}/documents/full_text/xml/2026/09/23/2026-18573.xml": LABOR_DAY,
        f"{SITE}/documents/2026": httpx.Response(
            200, text=f"<html><body><article><p>{NOTICE}</p></article></body></html>", headers={"content-type": "text/html"}
        ),
        **(more or {}),
    }


def test_a_correction_does_not_become_a_second_story(registry):
    found = register.search('"H-1B"', "H-1B", date(2026, 9, 1), registry, web(register_answers()))
    assert [r.title for r in found].count("Fee for Certain H-1B Petitions") == 1
    alone = {register.URL: httpx.Response(200, json={"results": [record("Fee for Certain H-1B Petitions", "C1-2026-17324", "Proposed Rule")]})}
    assert register.search('"H-1B"', "H-1B", date(2026, 9, 1), registry, web(alone))[0].title.startswith("Correction: ")


def test_a_document_is_read_from_its_own_text_not_from_the_web_page(registry):
    http = web(register_answers())
    found = {r.title: articles.read_article(r, registry, http, "all") for r in register.search('"H-1B"', "H-1B", date(2026, 9, 1), registry, http)}
    entry, labor_day = found["Restriction on Entry of Certain Nonimmigrant Workers"], found["Labor Day, 2026"]
    assert entry.evidence is Evidence.FULL_TEXT and "prototype" not in entry.body and "99999" not in entry.body
    assert entry.summary == "The restriction on the entry of certain H-1B workers is extended until September 21, 2027."
    assert register.is_about(entry) and not register.is_about(labor_day)
    fee = found["Fee for Certain H-1B Petitions"]
    assert fee.summary.startswith(FEE) and "prototype" not in fee.body  # no text to read: it keeps the official abstract


def test_without_the_text_the_title_decides(registry):
    answers = {register.URL: register_answers()[register.URL], f"{SITE}/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow: /")}
    http = web(answers)
    found = [articles.read_article(r, registry, http, "all") for r in register.search('"H-1B"', "H-1B", date(2026, 9, 1), registry, http)]
    assert [r.title for r in found if register.is_about(r)][0] == "Restriction on Entry of Certain Nonimmigrant Workers"
    assert "Labor Day, 2026" not in [r.title for r in found if register.is_about(r)]


def test_student_news_from_other_countries_is_not_us_immigration():
    news = dict(url="https://thepienews.com/x", publisher="The PIE News", owner="The PIE News", collected_by="pie_news_all")
    assert not _is_relevant(make_source(title="Island bid could widen the gap for international students", summary="", **news))
    assert _is_relevant(make_source(title="US plans new fees for international students", summary="", **news))
    assert _is_relevant(make_source(title="Man sentenced for smuggling", summary="", source_type=SourceType.OFFICIAL, collected_by="uscis_all"))


# ---------------------------------------------------------------- markets


def test_the_last_close_is_used_even_when_the_history_lacks_it(registry):
    days = pd.DatetimeIndex(["2026-12-17", "2026-12-18"], tz="Europe/London")
    closes = pd.Series([100.0, 110.0], index=days)
    closed = int(datetime(2026, 12, 21, 16, 35, tzinfo=UTC).timestamp())
    notes = {"regularMarketPrice": 121.0, "regularMarketTime": closed}
    item = next(m for m in registry.markets if m.symbol == "^FTSE")
    late = datetime(2026, 12, 22, 2, 15, tzinfo=UTC)
    snapshots, *_ = markets.load_markets([item], registry, lambda s: (markets.with_latest_price(closes, notes), notes), late)
    assert snapshots[0].trading_date == date(2026, 12, 21) and snapshots[0].change_pct == 10.0
    assert market_sentence(snapshots[0]) == "FTSE 100 closed at 121.00 on 21 Dec 2026, up 10.00% from 110.00."
    for nothing_new in ({}, {"regularMarketPrice": None, "regularMarketTime": closed}, {**notes, "regularMarketTime": days[-1]}):
        assert markets.with_latest_price(closes, nothing_new) is closes


def test_an_exchange_rate_shows_the_decimals_that_move(registry):
    days = pd.DatetimeIndex(["2026-12-18", "2026-12-21"], tz="UTC")
    item = next(m for m in registry.markets if m.symbol == "INR=X")
    snapshots, *_ = markets.load_markets([item], registry, lambda s: (pd.Series([92.2957, 92.3049], index=days), {}), NOW)
    assert "92.3049" in market_sentence(snapshots[0]) and "92.2957" in market_sentence(snapshots[0])


# ---------------------------------------------------------------- picking stories without AI


def task_for(services, question=None):
    from insighthub.agents.main_agent import MainAgent

    main = MainAgent()
    return main.task_for(AgentName.FINANCIAL, main.plan(Request(question=question), services), question)


def story(title, moment, owner="BBC", summary="", topic="Trade and tariffs"):
    slug = title.lower().replace(" ", "-")
    return make_source(f"https://www.bbc.co.uk/news/{slug}", title=title, summary=summary, published_at=moment, owner=owner, topics=[topic])


def test_business_news_is_sorted_by_its_own_words(demo_without_ai):
    day = datetime(2026, 12, 20, 18, 0, tzinfo=UTC)
    groups = group_sources([
        story("Superhero film breaks the box office record", day),
        story("How to handle a romance at work", day),
        story("Congress limits chip exports", day),
        story("Broker names five stocks to buy in 2027", day),
        story("Shares of Example Motors fall 4%", day),
    ])  # fmt: skip
    chosen = FinancialAgent()._pick_without_ai(groups, 10, task_for(demo_without_ai))
    assert {g.lead.title: g.topic for g in chosen} == {
        "Congress limits chip exports": "Trade and tariffs",
        "Shares of Example Motors fall 4%": "Stock markets",
    }


def evening_world():
    """Seen on Monday evening: the feeds are full of Monday, and Monday's news has more outlets than Sunday's."""
    sunday, night, monday = (datetime(2026, 12, day, hour, 0, tzinfo=UTC) for day, hour in ((20, 18), (21, 8), (21, 20)))
    return group_sources([
        *(story(f"{metal} tariffs take effect", monday, owner=owner) for metal in ("Steel", "Tin", "Zinc") for owner in ("BBC", "CNBC", "NPR")),
        story("Copper export ban announced", sunday),
        story("Trade deal signed late in the evening", night),
    ])  # fmt: skip


def test_a_briefing_takes_the_news_of_its_day_first(demo_without_ai):
    agent = FinancialAgent()

    def picked(question=None):
        task = task_for(demo_without_ai, question)
        collected = Collected(sources=[s for g in evening_world() for s in g.sources])
        demo_without_ai.settings = replace(demo_without_ai.settings, max_stories_per_agent=2)
        return agent._shortlist({"task": task, "collected": collected}, SimpleNamespace(context=demo_without_ai))["groups"]

    assert {g.lead.title for g in picked()} == {"Copper export ban announced", "Trade deal signed late in the evening"}
    assert "Steel tariffs take effect" in {g.lead.title for g in picked("What about steel tariffs?")}


def test_the_ai_model_sees_when_each_story_came_out(demo):
    seen = []

    class Reader:
        usable, stopped_because, usage = True, None, {}

        def ask(self, schema, instructions, content, lead=False):
            seen.append((instructions, content))
            return TriageDraft(picks=[])

    demo.llm = Reader()
    FinancialAgent()._pick_with_ai(evening_world(), 3, task_for(demo), demo)
    instructions, content = seen[0]
    assert "REPORT PERIOD: 20 December 2026" in content and "Pick events of the report period" in instructions
    assert "| BBC; Sun 20 Dec | Copper export ban announced |" in content
    assert "; Mon 21 Dec | Steel tariffs take effect |" in content


# ---------------------------------------------------------------- one whole run on the real list of sources


def test_none_of_it_reaches_a_briefing(demo_without_ai, tmp_path):
    registry = load_registry()
    url = {f.id: f.url for f in registry.feeds}
    demo_without_ai.registry = registry
    demo_without_ai.http = web(register_answers({
        url["pib_releases"]: rss(("विश्व ध्यान दिवस 2026 मनाया गया", "https://pib.gov.in/PressReleasePage.aspx?PRID=1", SUNDAY, "मंत्रालय")),
        url["gdacs_alerts"]: rss(("Green forest fire notification in Exampleland", "https://www.gdacs.org/r.aspx?eventid=1", SUNDAY, "Small.")),
        url["bbc_business"]: rss(
            ("Superhero film breaks the box office record", "https://www.bbc.co.uk/news/articles/a1", SUNDAY, "It sold many tickets in one weekend."),
            ("Congress limits chip exports", "https://www.bbc.co.uk/news/articles/a2", SUNDAY, "Lawmakers passed the limits on Sunday after a long debate."),
        ),
        url["nasa_news"]: rss(("Booster heads to the pad", "https://www.nasa.gov/image/a", SUNDAY, "The booster is seen on Thursday, Dec. 17, 2026, at the space center in Florida.")),
        url["pie_news_all"]: rss(("Island bid could widen the gap", "https://thepienews.com/a", SUNDAY, "The island is a step closer to joining the travel area. The post Island bid could widen the gap appeared first on The PIE News.")),
        url["mint_markets"]: rss(("Example Bank profit rises", "https://www.livemint.com/market/a", SUNDAY, "Profit at Example Bank rose in the last quarter.&amp;amp;nbsp;")),
        url["bbc_football"]: rss(("Who makes the team of the week?", "https://www.bbc.co.uk/sport/a", SUNDAY, "Our expert picks his team of the week. Do you agree with his choices?")),
    }))  # fmt: skip
    report = run(services=demo_without_ai)
    shown = to_markdown(report)
    stories = shown.split("## Left out after checking")[0].split("## Not covered")[0]
    for fault in ("prototype", "Labor Day", "Green forest", "मनाया", "&nbsp;", "appeared first on", "Do you agree", "Superhero film breaks the box office record\n\nTrade"):
        assert fault not in stories, fault
    assert "Thursday, Dec. 17, 2026, at the space center" in stories
    assert "is extended until September 21, 2027" in stories
    assert stories.count("### Fee for Certain H-1B Petitions") == 1
    assert "### Congress limits chip exports" in stories
    assert to_html(report).count("prototype") == 0

    answer = run("How could US markets affect India?", services=demo_without_ai)
    assert "## Related stories (AI is off, so this is not an answer)" in to_markdown(answer)

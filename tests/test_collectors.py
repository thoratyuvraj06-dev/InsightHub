from datetime import UTC, date, datetime, timedelta

import httpx
import pandas as pd
import pytest

from conftest import NOW, make_source
from insighthub.collectors import articles, feeds, gdelt, markets, pages, register, scores
from insighthub.collectors.http import FetchError, Http, Pacer
from insighthub.registry import Feed
from insighthub.schemas import AgentName, Evidence, LegalStatus


def web(answers) -> Http:
    """A pretend internet: {address start: response or function}."""

    def handle(request):
        for start, answer in answers.items():
            if str(request.url).startswith(start):
                return answer(request) if callable(answer) else answer
        return httpx.Response(404)

    return Http(transport=httpx.MockTransport(handle), sleep=lambda seconds: None, pacer=Pacer())


RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>
<item><title>Money Market &amp; Operations</title><link>https://www.rbi.org.in/a.aspx?prid=1</link>
<pubDate>Mon, 21 Dec 2026 09:00:00</pubDate><description>&lt;table&gt;&lt;tr&gt;&lt;td&gt;Net liquidity stood at&lt;/td&gt;&lt;td&gt;5,00,000 crore today&lt;/td&gt;&lt;/tr&gt;&lt;/table&gt;</description></item>
<item><title>Somewhere else</title><link>https://unknown-site.example/x</link></item>
<item><title>Script link</title><link>javascript:alert(1)</link></item>
</channel></rss>"""


def test_feed_items_keep_their_link_date_and_clean_text(registry):
    feed = next(f for f in registry.feeds if f.id == "rbi_press")
    items = feeds.read_feed(feed, web({feed.url: httpx.Response(200, text=RSS)}))
    records = feeds.to_sources(feed, feed.topics[AgentName.FINANCIAL], items, registry)
    assert [r.url for r in records] == ["https://www.rbi.org.in/a.aspx?prid=1"]  # untrusted and script links are gone
    assert records[0].summary == "Net liquidity stood at 5,00,000 crore today"
    assert records[0].published_at == datetime(2026, 12, 21, 3, 30, tzinfo=UTC)
    assert records[0].publisher == "Reserve Bank of India"


def test_a_page_that_is_not_a_feed_is_reported():
    feed = Feed(id="x", publisher="bbc", url="https://a.example/feed", **{"for": {"sports": "Cricket"}})
    with pytest.raises(FetchError):
        feeds.read_feed(feed, web({"https://a.example": httpx.Response(200, text="<html>Please enable JavaScript</html>")}))


def test_gdelt_keeps_trusted_headlines_only_and_does_not_invent_a_publication_date(registry):
    data = {
        "articles": [
            {"url": "https://www.deccanherald.com/karnataka/x", "title": "Cabinet clears plan", "seendate": "20261220T120000Z"},
            {"url": "https://random-blog.example/x", "title": "Rumour", "seendate": "20261220T120000Z"},
        ]
    }
    found = gdelt.search(
        "q",
        NOW - timedelta(days=1),
        NOW,
        "Indian state politics",
        "s",
        registry,
        web({gdelt.URL: httpx.Response(200, json=data)}),
    )
    assert [r.publisher for r in found] == ["Deccan Herald"]
    assert found[0].evidence is Evidence.HEADLINE
    assert found[0].published_at is None and found[0].first_seen_at.day == 20


def test_gdelt_plain_text_errors_become_a_clear_message(registry):
    with pytest.raises(FetchError, match="too short"):
        gdelt.search(
            "q", NOW, NOW, "Cricket", "s", registry, web({gdelt.URL: httpx.Response(200, text="Your query was too short")})
        )


# Two real Federal Register records, as the API returned them on 21 December 2026 (abstracts shortened).
REAL_DOCUMENTS = [
    {
        "title": "Improving Wage Protections for the Temporary and Permanent Employment of Certain Foreign Nationals in the United States",
        "type": "Rule",
        "abstract": "The Department of Labor (Department or DOL) is issuing this final rule to adopt amendments proposed in a Notice of "
        "Proposed Rulemaking (NPRM) to revise Employment and Training Administration (ETA) regulations governing the prevailing wages "
        "for employment opportunities, through H-1B, H-1B1, or E-3 nonimmigrant visas.",
        "document_number": "2026-25225",
        "html_url": "https://www.federalregister.gov/documents/2026/12/11/2026-25225/improving-wage-protections-for-the-temporary-and-permanent-employment-of-certain-foreign-nationals",
        "publication_date": "2026-12-11",
        "effective_on": "2027-02-09",
        "action": "Final rule.",
        "dates": "This final rule is effective February 9, 2027.",
        "comments_close_on": None,
        "agencies": [{"raw_name": "DEPARTMENT OF LABOR", "name": "Labor Department", "slug": "labor-department"}],
    },
    {
        "title": "Agency Information Collection Activities; Comment Request; Joint Quarterly Narrative Report",
        "type": "Notice",
        "abstract": "The Department of Labor invites comments on an information collection.",
        "document_number": "2026-00000",
        "html_url": "https://www.federalregister.gov/documents/2026/11/01/2026-00000/x",
        "publication_date": "2026-11-01",
        "effective_on": None,
        "action": "Notice.",
        "dates": "",
        "comments_close_on": None,
        "agencies": [],
    },
]


def test_federal_register_records_and_passing_mentions(registry):
    http = web({register.URL: httpx.Response(200, json={"results": REAL_DOCUMENTS})})
    found = register.search('"H-1B"', "H-1B", date(2026, 9, 1), registry, http)
    assert len(found) == 1, "a paper that never names H-1B in its title or abstract is skipped"
    status, reason = register.legal_status(found[0].details, today=date(2026, 12, 21))
    assert status is LegalStatus.FINALIZED and "9 February 2027" in reason
    status, _ = register.legal_status(found[0].details, today=date(2027, 2, 9))
    assert status is LegalStatus.EFFECTIVE


@pytest.mark.parametrize(
    ("details", "expected"),
    [
        ({"document_type": "Proposed Rule", "effective_on": "2026-01-01"}, LegalStatus.PROPOSED),
        ({"document_type": "Rule"}, LegalStatus.FINALIZED),
        (
            {"document_type": "Rule", "action": "Final rule; delay of effective date.", "effective_on": "2026-01-01"},
            LegalStatus.DELAYED,
        ),
        ({"document_type": "Proposed Rule", "action": "Proposed rule; withdrawal."}, LegalStatus.WITHDRAWN),
        ({"document_type": "Notice"}, LegalStatus.NOTICE),
    ],
)
def test_legal_status_comes_from_the_document(details, expected):
    assert register.legal_status(details, date(2026, 12, 21))[0] is expected


PAGE = "<html><body><article><h1>What's New</h1>{}</article></body></html>"
OLD = "<p>SEVP has updated the guidance on reporting employer information for students on practical training.</p>"
NEW = "<p>Starting in January, schools must confirm each student's address in SEVIS within ten days of arrival.</p>"


def test_watched_page_reports_only_new_text(registry):
    page = registry.pages[0]
    http = web({page.url: httpx.Response(200, text=PAGE.format(OLD)), "https://www.ice.gov/robots.txt": httpx.Response(404)})
    baseline, change = pages.check_page(page, "F-1 and OPT", None, registry, http)
    assert change is None, "old text on a first visit is not news"
    http = web(
        {page.url: httpx.Response(200, text=PAGE.format(OLD + NEW)), "https://www.ice.gov/robots.txt": httpx.Response(404)}
    )
    _, change = pages.check_page(page, "F-1 and OPT", baseline, registry, http)
    assert "within ten days" in change.summary and "updated the guidance" not in change.summary
    assert change.published_at is None


ARTICLE = (
    '<html><head><meta property="article:published_time" content="2026-12-19T10:00:00Z"></head><body><article><h1>T</h1>'
    + "".join(
        f"<p>Paragraph {n} of the article says something useful about the council and its housing plan.</p>" for n in range(6)
    )
    + "</article></body></html>"
)
HTML = {"content-type": "text/html"}


def test_article_is_read_only_where_allowed(registry):
    source = make_source(evidence=Evidence.HEADLINE, summary="", published_at=None)
    allowed = {"https://www.bbc.co.uk/robots.txt": httpx.Response(200, text="User-agent: *\nAllow: /")}
    page = {"https://www.bbc.co.uk/news": httpx.Response(200, text=ARTICLE, headers=HTML)}
    read = articles.read_article(source, registry, web(allowed | page), "all")
    assert read.evidence is Evidence.FULL_TEXT and "Paragraph 5" in read.text
    assert read.published_at.day == 19

    blocked = {"https://www.bbc.co.uk/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow: /news")}
    assert articles.read_article(source, registry, web(blocked | page), "all") == source
    assert articles.read_article(source, registry, web(allowed | page), "off") == source
    assert articles.read_article(source, registry, web(allowed | page), "official") == source


def test_a_redirect_away_from_trusted_sites_is_ignored(registry):
    source = make_source()
    http = web(
        {
            "https://www.bbc.co.uk/robots.txt": httpx.Response(404),
            "https://www.bbc.co.uk/news": httpx.Response(302, headers={"location": "https://evil.example/page"}),
            "https://evil.example/page": httpx.Response(200, text=ARTICLE, headers=HTML),
        }
    )
    assert articles.read_article(source, registry, http, "all") == source


def test_market_change_is_calculated_from_the_closes(registry):
    days = pd.DatetimeIndex(["2026-12-17", "2026-12-18"], tz="Asia/Kolkata")
    item = next(m for m in registry.markets if m.symbol == "^NSEI")
    load = lambda symbol: (pd.Series([25000.0, 25250.0], index=days), {})  # noqa: E731
    snapshots, sources, _, gaps = markets.load_markets([item], registry, load, NOW)
    assert snapshots[0].change_pct == 1.0 and snapshots[0].previous_close == 25000.0
    assert snapshots[0].trading_date == date(2026, 12, 18) and not gaps
    assert sources[0].url == "https://finance.yahoo.com/quote/%5ENSEI/"


def test_stale_or_missing_prices_are_left_out_and_named(registry):
    old = pd.DatetimeIndex(["2026-11-01", "2026-11-02"], tz="UTC")

    def load(symbol):
        if symbol == "^GSPC":
            raise RuntimeError("no connection")
        return pd.Series([1.0, 2.0], index=old), {}

    chosen = [m for m in registry.markets if m.symbol in ("^NSEI", "^GSPC")]
    snapshots, _, _, gaps = markets.load_markets(chosen, registry, load, NOW)
    assert snapshots == [] and len(gaps) == 2


def test_market_link_pairs_a_us_day_with_the_next_indian_day():
    days = pd.bdate_range("2026-06-01", periods=80)
    steps = pd.Series([0.01 if n % 3 else -0.015 for n in range(80)], index=days)
    us = 100 * (1 + steps).cumprod()
    india = 100 * (1 + steps.shift(1).fillna(0)).cumprod()
    assert markets.measure_link(us, india, lag=1)[0] == pytest.approx(1.0)
    assert markets.measure_link(us, india, lag=0)[0] < 0.5
    assert markets.measure_link(us.head(20), india.head(20), lag=1) is None, "too few days to say anything"


def test_inflation_is_the_twelve_month_change():
    points = [(date(2026, 11, 1), 330.0), (date(2026, 10, 1), 329.0)]
    points += [(date(2025, 11, 1), 320.0), (date(2025, 10, 1), 319.0)]
    latest, previous, day = markets._economy_value(points, "yearly_change")
    assert round(latest, 3) == 3.125 and round(previous, 2) == 3.13 and day == date(2026, 11, 1)


def test_football_and_cricket_errors_are_reported_not_raised(registry):
    refused = web(
        {
            "https://api.football-data.org": httpx.Response(403),
            scores.CRICKET_URL: httpx.Response(200, json={"status": "failure", "reason": "Invalid API Key"}),
        }
    )
    matches, tables, sources, gaps = scores.load_football(
        date(2026, 12, 20), date(2026, 12, 22), "secret-token", registry, refused
    )
    assert not matches and not tables and not sources and gaps
    assert "secret-token" not in " ".join(gaps)
    assert scores.load_cricket("secret-key", registry, refused)[2] == ["Cricket results: Invalid API Key"]


def test_web_client_retries_outages_but_not_refusals():
    calls = []

    def flaky(request):
        calls.append(request.url.path)
        return httpx.Response(503 if len(calls) < 3 else 200, text="ok")

    assert web({"https://a.example/flaky": flaky}).get("https://a.example/flaky").text == "ok"
    with pytest.raises(FetchError, match="404"):
        web({}).get("https://a.example/missing")


def test_gdelt_requests_are_spaced_out():
    waits = []
    http = Http(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})), sleep=waits.append, pacer=Pacer())
    for _ in range(3):
        http.get(gdelt.URL)
    assert len(waits) == 2 and waits[0] > 5 and waits[1] > 10


def test_presidential_documents_without_an_abstract_are_kept(registry):
    document = {
        **REAL_DOCUMENTS[1], "type": "Presidential Document", "abstract": None, "title": "Restriction on Entry of Certain Workers",
        "html_url": "https://www.federalregister.gov/documents/2026/11/01/2026-00001/y",
    }  # fmt: skip
    found = register.search(
        '"H-1B"', "H-1B", date(2026, 9, 1), registry, web({register.URL: httpx.Response(200, json={"results": [document]})})
    )
    assert len(found) == 1 and found[0].evidence is Evidence.HEADLINE


def test_a_host_that_is_down_is_given_up_on_quickly():
    calls = []

    def dead(request):
        calls.append(1)
        raise httpx.ConnectError("no route")

    http = Http(transport=httpx.MockTransport(dead), sleep=lambda seconds: None, pacer=Pacer())
    for _ in range(6):
        with pytest.raises(FetchError):
            http.get("https://down.example/x")
    assert len(calls) == 6, "two requests with two retries each, then no more"


def test_one_missing_page_does_not_block_the_rest_of_a_site():
    http = web({"https://a.example/good": httpx.Response(200, text="ok")})
    for _ in range(4):
        with pytest.raises(FetchError):
            http.get("https://a.example/missing")
    assert http.get("https://a.example/good").text == "ok"

"""Tests every feed, key and service, and says what works."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import timedelta

import openai

from .collectors import feeds, gdelt, markets, pages, register, scores
from .collectors.http import FetchError
from .services import Services


@dataclass
class Result:
    name: str
    state: str  # "ok", "failed" or "off"
    message: str


def check_services(services: Services) -> list[Result]:
    settings, registry, http = services.settings, services.registry, services.http
    today = services.today()
    results = []

    def attempt(name: str, work) -> None:
        try:
            results.append(Result(name, "ok", work()))
        except (FetchError, openai.OpenAIError, ValueError, KeyError) as error:
            results.append(Result(name, "failed", str(error)[:200]))
        except Exception as error:  # yfinance raises its own kinds
            results.append(Result(name, "failed", f"{type(error).__name__}: {error}"[:200]))

    if settings.openai_api_key:
        attempt("OpenAI", lambda: f"Key works, {_openai(services)}")
    else:
        results.append(Result("OpenAI", "off", "No OPENAI_API_KEY. The app shows publishers' summaries without analysis."))

    attempt("Yahoo Finance prices", lambda: f"S&P 500 close {services.load_history('^GSPC')[0].iloc[-1]:,.2f}")

    def register_search() -> str:
        found = register.search('"H-1B"', "H-1B", today - timedelta(days=120), registry, http)
        return f"{len(found)} H-1B documents in 120 days"

    attempt("Federal Register", register_search)

    def gdelt_search() -> str:
        end = services.now()
        found = gdelt.search(
            '"India" sourcelang:english', end - timedelta(days=1), end, "Indian politics", "check", registry, http
        )
        return f"{len(found)} results from trusted publishers"

    attempt("GDELT news search", gdelt_search)

    if settings.fred_api_key:
        attempt("FRED economic data", lambda: _economy(services))
    else:
        results.append(Result("FRED economic data", "off", "No FRED_API_KEY (free)."))
    if settings.football_data_token:
        attempt("Football scores", lambda: _football(services))
    else:
        results.append(Result("Football scores", "off", "No FOOTBALL_DATA_TOKEN (free)."))
    if settings.cricket_api_key:
        attempt("Cricket scores", lambda: _cricket(services))
    else:
        results.append(Result("Cricket scores", "off", "No CRICKET_API_KEY (free)."))
    return results


def try_key(name: str, services: Services) -> tuple[bool, str]:
    """Use one key once. Returns whether it works, and a sentence for the person who entered it."""
    check = {
        "OPENAI_API_KEY": _openai,
        "FRED_API_KEY": _economy,
        "FOOTBALL_DATA_TOKEN": _football,
        "CRICKET_API_KEY": _cricket,
    }[name]
    try:
        return True, f"Saved. It works: {check(services)}"
    except openai.AuthenticationError:
        return False, "OpenAI does not accept this key. Copy it again, all of it, and paste it here."
    except openai.PermissionDeniedError:
        return True, "Saved, but not tested: this key is not allowed to look up models."
    except openai.NotFoundError:
        settings = services.settings
        return False, f"This key cannot use {settings.fast_model} or {settings.lead_model}. Choose other models with OPENAI_FAST_MODEL and OPENAI_LEAD_MODEL."
    except openai.APIConnectionError:
        return False, "OpenAI could not be reached. Check the internet connection and try again."
    except openai.RateLimitError:
        return True, "Saved, but not tested: OpenAI is limiting requests right now."
    except Exception as error:
        return False, f"It did not work: {str(error)[:200] or type(error).__name__}"


def _openai(services: Services) -> str:
    settings = services.settings
    client = openai.OpenAI(api_key=settings.openai_api_key, timeout=30)
    names = dict.fromkeys([settings.fast_model, settings.lead_model])
    for name in names:
        client.models.retrieve(name)  # free: looks the model up, uses no tokens
    return "models " + ", ".join(names)


def _economy(services: Services) -> str:
    figures, _, gaps = markets.load_economy(
        services.registry.economy[:1], services.settings.fred_api_key, services.registry, services.http
    )
    if not figures:
        raise FetchError("; ".join(gaps))
    return f"{figures[0].name}: {figures[0].value}{figures[0].unit}"


def _football(services: Services) -> str:
    today = services.today()
    matches, _, _, gaps = scores.load_football(
        today - timedelta(days=3),
        today + timedelta(days=3),
        services.settings.football_data_token,
        services.registry,
        services.http,
    )
    if not matches and gaps:
        raise FetchError(gaps[0])
    return f"{len(matches)} matches this week"


def _cricket(services: Services) -> str:
    matches, _, gaps = scores.load_cricket(services.settings.cricket_api_key, services.registry, services.http)
    if gaps:
        raise FetchError(gaps[0])
    return f"{len(matches)} current matches"


def check_feeds(services: Services) -> list[Result]:
    def feed_result(feed) -> Result:
        try:
            items = feeds.read_feed(feed, services.http)
        except FetchError as error:
            services.storage.record_feed(feed.id, False, str(error))
            return Result(feed.id, "failed", str(error))
        services.storage.record_feed(feed.id, True, "Working", len(items))
        newest = max((i.published_at for i in items if i.published_at), default=None)
        dated = f", newest {newest:%d %b %Y}" if newest else ", no dates given"
        return Result(feed.id, "ok", f"{len(items)} items{dated}")

    def page_result(page) -> Result:
        try:
            if not services.http.may_read(page.url):
                raise FetchError("the site could not be reached, or its robots.txt does not allow reading this page")
            lines = pages.page_lines(services.http.get(page.url).text)
            if not lines:
                raise FetchError("no readable text was found")
        except FetchError as error:
            services.storage.record_feed(page.id, False, str(error))
            return Result(page.id, "failed", str(error))
        services.storage.record_feed(page.id, True, "Working", len(lines))
        return Result(page.id, "ok", f"{len(lines)} passages")

    with ThreadPoolExecutor(max_workers=10) as pool:
        return [
            *pool.map(feed_result, [f for f in services.registry.feeds if f.enabled]),
            *pool.map(page_result, [p for p in services.registry.pages if p.enabled]),
        ]

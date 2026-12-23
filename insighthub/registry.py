"""Loads config/sources.yaml and answers "who published this address?"."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import quote
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel, Field, model_validator

from .config import ROOT
from .schemas import TOPICS, AgentName, SourceType
from .text import host_matches, host_of

_TYPES = {
    "official": SourceType.OFFICIAL,
    "data": SourceType.DATA,
    "research": SourceType.RESEARCH,
    "news": SourceType.NEWS,
}


class Publisher(BaseModel):
    key: str
    name: str
    type: Literal["official", "data", "research", "news"]
    domains: list[str] = Field(min_length=1)
    owner: str = ""
    page: str = ""  # data providers: the public page for a symbol or series

    def page_for(self, item_id: str = "") -> str:
        return self.page.format(id=quote(item_id, safe=""))

    @property
    def source_type(self) -> SourceType:
        return _TYPES[self.type]

    @property
    def group(self) -> str:
        return self.owner or self.name


class Feed(BaseModel):
    id: str
    publisher: str
    url: str
    confirmed: bool = False
    timezone: str = "UTC"  # used only when the feed's dates leave the zone out
    topics: dict[AgentName, str] = Field(alias="for")
    skip: str = ""  # a regular expression: items whose title matches it are left out
    enabled: bool = True

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


class WatchedPage(Feed):
    title: str


class NewsSearch(BaseModel):
    id: str
    agent: AgentName
    topic: str
    query: str


class RegisterSearch(BaseModel):
    term: str
    topic: str


class FederalRegister(BaseModel):
    days_back: int = 120
    searches: list[RegisterSearch]


class MarketItem(BaseModel):
    symbol: str
    name: str
    group: Literal["Index", "Commodity", "Currency"]
    region: str
    unit: str = ""


class MarketPair(BaseModel):
    first: str
    second: str
    lag: int = Field(ge=0, le=5)


class EconomySeries(BaseModel):
    series: str
    name: str
    unit: str = ""
    show: Literal["level", "yearly_change", "monthly_change"] = "level"


class Registry(BaseModel):
    publishers: dict[str, Publisher]
    feeds: list[Feed]
    pages: list[WatchedPage]
    federal_register: FederalRegister
    news_searches: list[NewsSearch]
    markets: list[MarketItem]
    market_pairs: list[MarketPair]
    economy: list[EconomySeries]
    football_competitions: dict[str, str]
    football_tables: list[str]

    @model_validator(mode="after")
    def _check_references(self) -> Registry:
        ids = [f.id for f in (*self.feeds, *self.pages, *self.news_searches)]
        repeated = {i for i in ids if ids.count(i) > 1}
        if repeated:
            raise ValueError(f"sources.yaml uses these IDs twice: {sorted(repeated)}")
        for feed in (*self.feeds, *self.pages):
            if feed.publisher not in self.publishers:
                raise ValueError(f"{feed.id}: unknown publisher {feed.publisher!r}")
            for agent, topic in feed.topics.items():
                if topic not in TOPICS[agent]:
                    raise ValueError(f"{feed.id}: {topic!r} is not a topic of the {agent} agent")
            try:
                re.compile(feed.skip)
            except re.error as error:
                raise ValueError(f"{feed.id}: skip is not a valid pattern ({error})") from error
        for search in self.news_searches:
            if search.topic not in TOPICS[search.agent]:
                raise ValueError(f"{search.id}: {search.topic!r} is not a topic of the {search.agent} agent")
        symbols = {m.symbol for m in self.markets}
        for pair in self.market_pairs:
            if not {pair.first, pair.second} <= symbols:
                raise ValueError(f"market pair {pair.first}/{pair.second} uses a symbol that is not listed")
        return self

    def publisher_of(self, url: str) -> Publisher | None:
        """The registered publisher that owns this address, or None if it is not a trusted one."""
        host = host_of(url)
        for publisher in self.publishers.values():
            if any(host_matches(host, domain) for domain in publisher.domains):
                return publisher
        return None

    def feeds_for(self, agent: AgentName) -> list[Feed]:
        return [f for f in self.feeds if f.enabled and agent in f.topics]

    def pages_for(self, agent: AgentName) -> list[WatchedPage]:
        return [p for p in self.pages if p.enabled and agent in p.topics]

    def searches_for(self, agent: AgentName) -> list[NewsSearch]:
        return [s for s in self.news_searches if s.agent == agent]


@lru_cache(maxsize=4)
def load_registry(path: Path = ROOT / "config" / "sources.yaml") -> Registry:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["publishers"] = {key: {"key": key, **value} for key, value in raw["publishers"].items()}
    return Registry.model_validate(raw)

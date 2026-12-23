"""Everything an agent needs to do its work, passed around as one object."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from .collectors.http import Http, RunCache
from .collectors.markets import Loader, yahoo_history
from .config import Settings
from .llm import LLM
from .registry import Registry, load_registry
from .schemas import utc_now
from .stopping import StopSign
from .storage import Storage


@dataclass(frozen=True)
class Step:
    """One piece of progress: a sentence for the log, and the same thing in parts for the office on screen."""

    message: str
    agent: str = ""  # "main", "verification" or a specialist, for example "sports"
    doing: str = ""  # collecting, choosing, reading, writing, checking, planning, merging, finished or failed
    done: int = 0
    total: int = 0
    detail: str = ""  # for example the headline that was just written
    agents: tuple[str, ...] = ()  # the specialists the Main Agent picked


@dataclass
class Services:
    settings: Settings
    registry: Registry
    storage: Storage
    http: Http
    llm: LLM | None
    load_history: Loader = yahoo_history
    now: Callable[[], datetime] = utc_now
    tell: Callable[..., None] = lambda message, **step: None  # takes the fields of Step
    cache: RunCache = field(default_factory=RunCache)
    stop: StopSign = field(default_factory=StopSign)

    def __post_init__(self) -> None:
        self.http.stop = self.stop
        if self.llm:
            self.llm.stop = self.stop

    @property
    def ai(self) -> LLM | None:
        """The AI model, or None when there is no key or it has stopped working."""
        return self.llm if self.llm and self.llm.usable else None

    def today(self):
        return self.now().astimezone(self.settings.timezone).date()


def build_services(settings: Settings, storage: Storage | None = None) -> Services:
    llm = None
    if settings.openai_api_key:
        llm = LLM(settings.openai_api_key, settings.fast_model, settings.lead_model, settings.reasoning_effort)
    return Services(
        settings=settings,
        registry=load_registry(),
        storage=storage or Storage(settings.database_url),
        http=Http(),
        llm=llm,
    )

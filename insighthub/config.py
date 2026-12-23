"""Settings. Everything here comes from the environment, a .env file, or what was saved in the app."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import dotenv_values, load_dotenv, set_key

ROOT = Path(__file__).resolve().parent.parent

# What can be entered in the app, under Settings.
KEYS = ("OPENAI_API_KEY", "FRED_API_KEY", "FOOTBALL_DATA_TOKEN", "CRICKET_API_KEY")
SAVED_IN_APP = (*KEYS, "APP_PASSWORD")
SHORTEST_PASSWORD = 8

# US dollars per million tokens (input, output), as listed on
# https://developers.openai.com/api/docs/models on 21 December 2026.
# Only used to show an estimated cost next to each run. Update when prices change.
MODEL_PRICES: dict[str, tuple[float, float]] = {
    "gpt-6.3-astra": (8.00, 40.00),
    "gpt-6.2-sol": (2.00, 10.00),
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-6-luna": (0.10, 0.50),
}


@dataclass(frozen=True)
class Settings:
    openai_api_key: str | None
    fast_model: str  # sorting, story writing and claim checking (many small calls)
    lead_model: str  # the Main Agent's report and cross-market analysis (few calls)
    reasoning_effort: str | None

    fred_api_key: str | None
    football_data_token: str | None
    cricket_api_key: str | None

    database_url: str
    reports_dir: Path
    timezone: ZoneInfo

    read_articles: str  # "all", "official" or "off"
    max_stories_per_agent: int
    max_articles_per_agent: int
    briefing_time: str  # "HH:MM" in the reporting timezone
    daily_briefing: bool  # should the office make the briefing by itself every day?
    app_password: str | None  # needed to use the office from any other device

    @property
    def ai_enabled(self) -> bool:
        return bool(self.openai_api_key)


def _text(name: str, default: str | None = None) -> str | None:
    value = (os.getenv(name) or "").strip()
    return value or default


def _number(name: str, default: int, low: int, high: int) -> int:
    raw = _text(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as error:
        raise ValueError(f"{name} in .env must be a whole number, not {raw!r}") from error
    if not low <= value <= high:
        raise ValueError(f"{name} in .env must be between {low} and {high}, not {value}")
    return value


def private_folder() -> Path:
    """Where the database and the keys entered in the app are kept.

    On Windows this is AppData\\Local\\InsightHub, outside the project. The project folder can then be shared or
    put on GitHub without the keys, and OneDrive does not sync a database that is in use, which can damage it.
    """
    app_data = os.getenv("LOCALAPPDATA")  # only set on Windows
    return Path(app_data) / "InsightHub" if app_data else ROOT / "data"


def save_setting(name: str, value: str) -> None:
    """Remember a key or password that was entered in the app. An empty value removes it."""
    if name not in SAVED_IN_APP:
        raise ValueError(f"{name} cannot be changed in the app")
    file = private_folder() / ".env"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.touch(mode=0o600)
    set_key(file, name, value)
    os.environ[name] = value


def load_settings(env_file: Path | None = None) -> Settings:
    load_dotenv(env_file or ROOT / ".env")  # fills in only what the environment does not set
    for name, value in dotenv_values(private_folder() / ".env").items():
        if name in SAVED_IN_APP and value:  # what was entered in the app wins
            os.environ[name] = value

    database_url = _text("DATABASE_URL", f"sqlite:///{(private_folder() / 'insighthub.db').as_posix()}")
    if database_url.startswith(("postgres://", "postgresql://")):  # as hosting companies write it
        database_url = "postgresql+psycopg://" + database_url.partition("://")[2]
    if database_url.startswith("sqlite:///"):
        path = Path(database_url.removeprefix("sqlite:///"))
        if not path.is_absolute():
            path = ROOT / path
        path.parent.mkdir(parents=True, exist_ok=True)
        database_url = f"sqlite:///{path.as_posix()}"

    read_articles = _text("READ_ARTICLES", "all").lower()
    if read_articles not in {"all", "official", "off"}:
        raise ValueError("READ_ARTICLES in .env must be all, official or off")

    briefing_time = _text("BRIEFING_TIME", "06:30")
    hour, _, minute = briefing_time.partition(":")
    if not (hour.isdigit() and minute.isdigit() and int(hour) < 24 and int(minute) < 60):
        raise ValueError("BRIEFING_TIME in .env must look like 06:30")

    app_password = _text("APP_PASSWORD")
    if app_password and len(app_password) < SHORTEST_PASSWORD:
        raise ValueError(f"APP_PASSWORD must have at least {SHORTEST_PASSWORD} characters")

    reports_dir = Path(_text("REPORTS_DIR", "reports"))
    if not reports_dir.is_absolute():
        reports_dir = ROOT / reports_dir

    return Settings(
        openai_api_key=_text("OPENAI_API_KEY"),
        fast_model=_text("OPENAI_FAST_MODEL", "gpt-6-luna"),
        lead_model=_text("OPENAI_LEAD_MODEL", "gpt-6.2-sol"),
        reasoning_effort=_text("OPENAI_REASONING_EFFORT"),
        fred_api_key=_text("FRED_API_KEY"),
        football_data_token=_text("FOOTBALL_DATA_TOKEN"),
        cricket_api_key=_text("CRICKET_API_KEY"),
        database_url=database_url,
        reports_dir=reports_dir,
        timezone=ZoneInfo(_text("REPORT_TIMEZONE", "America/New_York")),
        read_articles=read_articles,
        max_stories_per_agent=_number("MAX_STORIES_PER_AGENT", 8, 1, 30),
        max_articles_per_agent=_number("MAX_ARTICLES_PER_AGENT", 16, 0, 80),
        briefing_time=briefing_time,
        daily_briefing=_text("DAILY_BRIEFING", "off").lower() in {"on", "true", "yes", "1"},
        app_password=app_password,
    )


def estimated_cost(usage: dict[str, dict[str, int]]) -> float | None:
    """Cost in US dollars for {model: {"input": n, "output": n}}. None if a price is unknown."""
    total = 0.0
    for model, tokens in usage.items():
        if model not in MODEL_PRICES:
            return None
        price_in, price_out = MODEL_PRICES[model]
        total += tokens["input"] / 1e6 * price_in + tokens["output"] / 1e6 * price_out
    return total

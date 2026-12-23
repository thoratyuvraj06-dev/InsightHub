import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from insighthub.config import load_settings  # noqa: E402
from insighthub.demo import demo_services  # noqa: E402
from insighthub.registry import load_registry  # noqa: E402
from insighthub.schemas import Evidence, SourceRecord, SourceType  # noqa: E402
from insighthub.text import source_id_for  # noqa: E402

NOW = datetime(2026, 12, 21, 17, 0, tzinfo=UTC)  # Monday noon in New York


@pytest.fixture(autouse=True)
def no_real_keys(monkeypatch, tmp_path):
    """Tests never use the person's own keys, database or .env file."""
    for name in ("OPENAI_API_KEY", "FRED_API_KEY", "FOOTBALL_DATA_TOKEN", "CRICKET_API_KEY", "DATABASE_URL", "APP_PASSWORD", "DAILY_BRIEFING"):
        monkeypatch.setenv(name, "")


@pytest.fixture
def registry():
    return load_registry()


@pytest.fixture
def settings():
    return load_settings()


@pytest.fixture
def demo(tmp_path):
    return demo_services(f"sqlite:///{(tmp_path / 'test.db').as_posix()}", now=NOW)


@pytest.fixture
def demo_without_ai(tmp_path):
    return demo_services(f"sqlite:///{(tmp_path / 'test.db').as_posix()}", now=NOW, with_ai=False)


def make_source(url="https://www.bbc.co.uk/news/articles/abc", **changes) -> SourceRecord:
    fields = {
        "source_id": source_id_for(url),
        "url": url,
        "title": "Council approves plan",
        "publisher": "BBC",
        "owner": "BBC",
        "source_type": SourceType.NEWS,
        "evidence": Evidence.SUMMARY,
        "published_at": datetime(2026, 12, 20, 18, 0, tzinfo=UTC),
        "retrieved_at": NOW,
        "summary": "The council approved a plan for 42 homes on Sunday. The mayor said work would start in March.",
        "topics": ["International"],
    }
    return SourceRecord(**{**fields, **changes})

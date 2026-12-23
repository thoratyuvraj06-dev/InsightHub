"""Opens every dashboard page the way Streamlit does and fails on any error."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from insighthub.pipeline import run

APP = str(Path(__file__).resolve().parent.parent / "dashboard" / "app.py")
PAGES = ["briefing", "ask", "politics", "markets", "immigration", "sports", "more", "sources", "runs"]


def open_page(page: str, database: str, monkeypatch) -> AppTest:
    import streamlit as st

    st.cache_resource.clear()
    st.cache_data.clear()
    monkeypatch.setenv("DATABASE_URL", database)
    app = AppTest.from_file(APP, default_timeout=60).run()
    return app if page == "briefing" else app.switch_page(f"views/{page}.py").run()


@pytest.mark.parametrize("page", PAGES)
def test_pages_open_before_the_first_run(page, tmp_path, monkeypatch):
    app = open_page(page, f"sqlite:///{(tmp_path / 'empty.db').as_posix()}", monkeypatch)
    assert not app.exception, app.exception


@pytest.mark.parametrize("page", PAGES)
def test_pages_open_with_a_briefing(page, demo, monkeypatch):
    run(services=demo)
    run(question="What do the sample stories say about housing policy?", services=demo)
    app = open_page(page, f"sqlite:///{demo.storage.engine.url.database}", monkeypatch)
    assert not app.exception, app.exception


@pytest.mark.parametrize("page", PAGES)
def test_pages_open_with_a_briefing_made_without_ai(page, demo_without_ai, monkeypatch):
    run(services=demo_without_ai)
    app = open_page(page, f"sqlite:///{demo_without_ai.storage.engine.url.database}", monkeypatch)
    assert not app.exception, app.exception


def test_story_text_from_the_web_cannot_add_code_to_the_page(demo, monkeypatch):
    import sys

    sys.path.insert(0, str(Path(APP).parent))
    from parts import Citations, story_html

    report = run(services=demo)
    finding = next(f for f in report.findings if f.claims[0].support)
    finding.headline = "<img src=x onerror=alert(1)>"
    finding.claims[0].text = "<script>alert(1)</script>"
    finding.claims[0].support[0].quote = '"><b>x</b>'
    page = story_html(finding, Citations(report.findings, report))
    assert "<img" not in page and "<script" not in page and "<b>x</b>" not in page

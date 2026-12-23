"""The InsightHub AI dashboard. Start it with: python -m insighthub dashboard"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for folder in (str(HERE.parent), str(HERE)):  # Streamlit runs this file again on every click
    if folder not in sys.path:
        sys.path.insert(0, folder)

import streamlit as st  # noqa: E402

st.set_page_config(page_title="InsightHub AI", layout="wide")

from parts import DEMO, add_style, get_settings, get_storage  # noqa: E402

views = HERE / "views"
pages = {
    "": [
        st.Page(views / "briefing.py", title="Briefing", icon=":material/newspaper:", default=True),
        st.Page(views / "ask.py", title="Ask a question", icon=":material/search:"),
    ],
    "Topics": [
        st.Page(views / "politics.py", title="Politics", icon=":material/account_balance:"),
        st.Page(views / "markets.py", title="Markets", icon=":material/show_chart:"),
        st.Page(views / "immigration.py", title="Immigration", icon=":material/badge:"),
        st.Page(views / "sports.py", title="Sports", icon=":material/sports_cricket:"),
        st.Page(views / "more.py", title="More topics", icon=":material/category:"),
    ],
    "Evidence": [
        st.Page(views / "sources.py", title="Sources and checks", icon=":material/fact_check:"),
        st.Page(views / "runs.py", title="Runs and connections", icon=":material/settings:"),
    ],
}

get_storage()
add_style()
if DEMO:
    st.warning(
        "Sample data. Every story, outlet and price here is invented to show how the app works.", icon=":material/science:"
    )
elif not get_settings().ai_enabled:
    st.info(
        "AI is off, so stories appear in the publishers' own words without analysis. "
        "Add your OpenAI key in the office, under Settings, then open this dashboard again.",
        icon=":material/key:",
    )
st.navigation(pages).run()

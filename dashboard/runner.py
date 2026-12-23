"""Starts a briefing or a question in the background, so you can keep using the dashboard."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date

import streamlit as st

from insighthub.pipeline import run, save_files
from insighthub.services import build_services
from parts import DEMO, get_settings, get_storage, when


@st.cache_resource
def _worker() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(max_workers=2)  # a briefing and a question can run side by side


def start(question: str | None = None, day: date | None = None) -> str:
    settings, storage = get_settings(), get_storage()
    run_id = storage.start_run("question" if question else "briefing", question)

    def work() -> None:
        try:
            if DEMO:
                from insighthub.demo import demo_services

                services = demo_services(settings.database_url)
            else:
                services = build_services(settings)
        except Exception as error:
            storage.end_run(run_id, "failed", f"{type(error).__name__}: {error}")
            return
        try:
            report = run(question=question, day=day, services=services, run_id=run_id)
        except Exception:
            return  # the pipeline has already recorded what went wrong
        if not DEMO:
            save_files(report, settings.reports_dir)

    _worker().submit(work)
    return run_id


def active_run(kind: str) -> str | None:
    """The run of this kind that is still going, if any."""
    get_storage().close_abandoned_runs()
    return next((r.run_id for r in get_storage().runs(10) if r.status == "running" and r.kind == kind), None)


@st.fragment(run_every=2)
def show_progress(run_id: str) -> None:
    """Refreshes itself every two seconds until the run ends."""
    storage = get_storage()
    current = storage.run(run_id)
    if current is None:
        return
    if current.status == "running":
        events = storage.events(run_id)
        box = st.status(events[-1].message if events else "Starting", expanded=True, state="running")
        for item in events[-12:]:
            box.write(f"{when(item.at).split(', ')[1]}  {item.message}")
        box.caption("A full briefing takes a few minutes. You can open other pages and come back.")
    else:
        st.rerun()


def show_failure(run_id: str) -> None:
    current = get_storage().run(run_id)
    if current and current.status in ("failed", "stopped"):
        st.error(f"This run stopped. {current.problem}")

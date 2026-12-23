import streamlit as st

from insighthub.dates import day_label
from insighthub.render import SECTION_ORDER, SECTION_TITLES, to_html, to_markdown
from parts import Citations, by_importance, get_storage, load_report, show_points, show_prices, show_stories, when
from runner import active_run, show_failure, show_progress, start

storage = get_storage()
finished = [r for r in storage.runs(60) if r.kind == "briefing" and r.status == "finished"]
running = active_run("briefing")

if not finished:
    st.title("Daily intelligence briefing")
    if running:
        show_progress(running)
        st.stop()
    if last := st.session_state.get("briefing_run"):
        show_failure(last)
    st.write("The six agents collect yesterday's news, check it against its sources and write one briefing.")
    if st.button("Make the briefing", type="primary"):
        st.session_state.briefing_run = start()
        st.rerun()
    st.stop()

title, choose, make = st.columns([5, 2.2, 1.6], vertical_alignment="bottom")
by_id = {r.run_id: r for r in finished}
periods = [r.period for r in finished]
if (latest := st.session_state.get("briefing_run")) in by_id:  # a run that just ended is shown at once
    st.session_state.briefing_choice = latest
    del st.session_state.briefing_run


def name_of(run_id: str) -> str:
    run = by_id[run_id]
    return run.period if periods.count(run.period) == 1 else f"{run.period} ({when(run.finished_at)})"


chosen = choose.selectbox("Briefing for", list(by_id), format_func=name_of, key="briefing_choice")
if make.button("Make a new one", width="stretch", disabled=bool(running)):
    st.session_state.briefing_run = start()
    st.rerun()

report = load_report(chosen)
title.title("Daily intelligence briefing")
title.subheader(f"{report.window.first_day:%A}, {day_label(report.window.first_day)}", anchor=False)

if running:
    show_progress(running)
elif last := st.session_state.get("briefing_run"):
    show_failure(last)

cites = Citations(report.findings, report)
removed = [c for c in report.checks if c.action == "removed"]
collected = sum(report.items_collected.values())
st.caption(
    f"Written {when(report.generated_at)} from {collected:,} collected items. "
    f"{len(report.findings)} findings are shown and {len(removed)} claims were left out after checking."
)

lead, side = st.columns([1.7, 1], gap="large")
with lead:
    st.header("Main developments", anchor=False)
    if report.summary:
        show_points(report.summary, cites)
    else:
        st.info("No story passed the checks for this day.")
with side:
    if report.markets:
        st.header("Markets", anchor=False)
        wanted = ["^NSEI", "^BSESN", "^GSPC", "^IXIC", "BZ=F", "GC=F", "INR=X"]
        rows = {m.symbol: m for m in report.markets}
        show_prices([rows[symbol] for symbol in wanted if symbol in rows])
        st.caption("Latest price and the change from the previous close. More on the Markets page.")

if report.connections or report.watch_next:
    left, right = st.columns(2, gap="large")
    with left:
        st.header("Connections", anchor=False, help="Analysis: links between findings from different topics.")
        if report.connections:
            show_points(report.connections, cites, small=True)
        else:
            st.caption("No link between topics had enough evidence.")
    with right:
        st.header("What to watch", anchor=False, help="Forecast: things that could happen, not confirmed facts.")
        if report.watch_next:
            show_points(report.watch_next, cites, small=True)
        else:
            st.caption("Nothing to add.")

st.header("All findings", anchor=False)
present = [a for a in SECTION_ORDER if any(f.agent_name is a for f in report.findings)]
section = st.segmented_control(
    "Show",
    ["All", *present],
    default="All",
    format_func=lambda a: a if a == "All" else SECTION_TITLES[a],
    label_visibility="collapsed",
)
if section in (None, "All"):
    shown = [f for f in report.findings if f.written_by != "data"]
    st.caption("Prices and scores are in the table above and under their own headings.")
else:
    shown = [f for f in report.findings if f.agent_name is section]
show_stories(by_importance(shown), cites, "Nothing here for this day.")

if removed:
    with st.expander(f"Left out after checking ({len(removed)})"):
        for check in removed:
            st.markdown(f"**{check.reason}**")
            st.text(check.claim)
if report.gaps:
    with st.expander(f"Not covered ({len(report.gaps)})", expanded=not report.findings):
        for gap in report.gaps:
            st.text(gap)

stem = f"briefing-{report.window.last_day.isoformat()}"
with st.container(horizontal=True):
    st.download_button("Download as web page", to_html(report), f"{stem}.html", "text/html")
    st.download_button("Download as Markdown", to_markdown(report), f"{stem}.md", "text/markdown")

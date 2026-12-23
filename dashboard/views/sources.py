import pandas as pd
import streamlit as st

from parts import Citations, get_storage, load_report, show_stories, source_rows, when

st.title("Sources and checks")
storage = get_storage()
checks, library, search = st.tabs(["What was checked", "Source library", "Search findings"])

with search:
    left, right = st.columns([3, 1])
    words = left.text_input("Words in the headline or text", placeholder="interest rate")
    days = right.selectbox("From", [7, 30, 90, 365], index=1, format_func=lambda d: f"The last {d} days")
    if words.strip():
        found = storage.recent_findings(words=words.strip(), days=days, limit=100)
        st.caption(f"{len(found)} findings")
        show_stories(found[:40], Citations(found), "No finding contains these words.")

with library:
    rows = source_rows(storage.sources(2000))
    if not rows:
        st.info("Sources appear here after the first briefing.")
    else:
        table = pd.DataFrame(rows)
        left, right = st.columns(2)
        publishers = left.multiselect("Publisher", sorted(table["Publisher"].unique()), placeholder="All publishers")
        kinds = right.multiselect("Type", sorted(table["Type"].unique()), placeholder="All types")
        if publishers:
            table = table[table["Publisher"].isin(publishers)]
        if kinds:
            table = table[table["Type"].isin(kinds)]
        st.caption(f"{len(table):,} sources")
        st.dataframe(
            table,
            hide_index=True,
            height=560,
            column_config={
                "Title": st.column_config.TextColumn(width="large"),
                "Published": st.column_config.DatetimeColumn(format="D MMM YYYY"),
                "Last retrieved": st.column_config.DatetimeColumn(format="D MMM YYYY, HH:mm"),
                "Link": st.column_config.LinkColumn(display_text="Open"),
            },
        )

with checks:
    finished = [r for r in storage.runs(60) if r.status == "finished"]
    if not finished:
        st.info("The checks for each run appear here.")
    else:
        run = st.selectbox(
            "Run", finished, format_func=lambda r: f"{r.question or 'Briefing for ' + r.period} ({when(r.finished_at)})"
        )
        report = load_report(run.run_id)
        names = {"removed": "Left out", "reworded": "Cut back", "note": "Note", "kept": "Kept"}
        for column, (action, label) in zip(st.columns(4), names.items(), strict=True):
            column.metric(label, sum(c.action == action for c in report.checks))
        picked = st.segmented_control("Show", list(names), default="removed", format_func=names.get)
        rows = [
            {"Claim": c.claim, "Why": c.reason, "Story": c.headline}
            for c in report.checks
            if picked is None or c.action == picked
        ]
        if rows:
            wide = st.column_config.TextColumn(width="large")
            st.dataframe(pd.DataFrame(rows), hide_index=True, column_config={"Claim": wide, "Why": wide})
        else:
            st.info("No claim in this run falls in this group.")

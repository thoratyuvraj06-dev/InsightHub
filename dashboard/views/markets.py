import pandas as pd
import streamlit as st

import charts
from insighthub.agents.financial import link_sentence
from insighthub.dates import day_label
from insighthub.schemas import AgentName
from parts import Citations, by_importance, get_storage, no_briefing_yet, show_stories, when

CHART = {"displayModeBar": False}

st.title("Markets and economy")
storage = get_storage()
report = storage.latest_report(agent=AgentName.FINANCIAL)
if report is None:
    no_briefing_yet()
    st.stop()

rows = [m for m in report.markets if m.group != "Economy"]
urls = {s.source_id: s.url for s in report.sources}
if not rows:
    st.info("No prices could be collected in the latest briefing. See Not covered on the Briefing page for the reason.")
else:
    st.caption(
        f"Prices collected {when(report.generated_at)}. They can be delayed. This is information, not investment advice."
    )
    st.header("Latest values", anchor=False)
    table = pd.DataFrame(
        [
            {
                "Market": m.name,
                "Region": m.region,
                "Value": m.value,
                "Previous close": m.previous_close,
                "Change": m.change_pct,
                "Trading date": m.trading_date,
                "Time": m.as_of,
                "Session": m.session,
                "Source": urls[m.source_id],
            }
            for m in rows
        ]
    )
    st.dataframe(
        table,
        hide_index=True,
        placeholder="",
        height=36 * (len(table) + 1) + 2,
        column_config={
            "Value": st.column_config.NumberColumn(format="%,.2f"),
            "Previous close": st.column_config.NumberColumn(format="%,.2f"),
            "Change": st.column_config.NumberColumn(format="%+.2f%%"),
            "Trading date": st.column_config.DateColumn(format="D MMM YYYY"),
            "Time": st.column_config.DatetimeColumn(format="D MMM, HH:mm", timezone=report.timezone),
            "Source": st.column_config.LinkColumn(display_text="Open"),
        },
    )
    moved = [m for m in rows if m.change_pct is not None]
    if moved:
        st.header("Change on the latest trading day", anchor=False)
        st.plotly_chart(
            charts.day_changes([m.name for m in moved], [m.change_pct for m in moved]), theme=None, config=CHART, width=760
        )

    history = storage.history([m.symbol for m in rows])
    indices = [m for m in rows if m.group == "Index" and m.symbol in history]
    if indices:
        st.header("Six months, on one scale", anchor=False)
        names = {m.symbol: m.name for m in indices}
        first_choice = [s for s in ("^NSEI", "^GSPC", "^FTSE", "^N225") if s in names]
        picked = st.multiselect(
            "Markets, up to four", list(names), default=first_choice, format_func=names.get, max_selections=4
        )
        # A market keeps the color it first got, so adding or removing one never repaints the rest.
        slots = {s: n for s, n in st.session_state.get("slots", {}).items() if s in picked}
        for symbol in picked:
            if symbol not in slots:
                slots[symbol] = next(n for n in range(4) if n not in slots.values())
        st.session_state.slots = slots
        if picked:
            st.plotly_chart(charts.performance(history[picked].dropna(how="all"), names, slots), theme=None, config=CHART)

    others = [m for m in rows if m.group != "Index" and m.symbol in history]
    if others:
        st.header("Oil, gold and currencies", anchor=False)
        columns = st.columns(3, gap="large")
        for position, market in enumerate(others[:6]):
            with columns[position % 3]:
                st.markdown(f"**{market.name}**  \n{market.unit}")
                st.plotly_chart(
                    charts.single_line(history[market.symbol].dropna()), theme=None, config=CHART, key=market.symbol
                )

if report.market_links:
    st.header("How markets have moved together", anchor=False)
    st.write(
        "Correlation of daily moves. 1 means they always moved the same way, 0 means no pattern. "
        "It shows how prices moved, not why, and it can change."
    )
    links = report.market_links
    labels = [f"{x.first} and {x.second}{' (next day)' if x.lag_days else ''}" for x in links]
    st.plotly_chart(charts.correlations(labels, [x.correlation for x in links]), theme=None, config=CHART)
    with st.expander("The same figures in words"):
        for link in links:
            st.text(link_sentence(link))

figures = [m for m in report.markets if m.group == "Economy"]
if figures:
    st.header("US economic figures", anchor=False)
    for column, figure in zip(st.columns(len(figures)), figures, strict=True):
        unit = "%" if figure.unit == "%" else f" {figure.unit}"
        column.metric(
            figure.name, f"{figure.value:,.2f}{unit}", f"{figure.value - figure.previous_close:+,.2f}", delta_color="off"
        )
        column.caption(f"Period starting {day_label(figure.trading_date)}. [Source]({urls[figure.source_id]})")

findings = [f for f in report.findings if f.agent_name is AgentName.FINANCIAL and f.written_by != "data"]
cites = Citations(report.findings, report)
impact = [f for f in findings if f.topic_category == "Cross-market impact"]
if impact:
    st.header("Cross-market impact", anchor=False)
    show_stories(impact, cites, "")
st.header("Stories", anchor=False)
show_stories(
    by_importance(f for f in findings if f not in impact),
    cites,
    f"No finance story passed the checks for {report.window.label}.",
)

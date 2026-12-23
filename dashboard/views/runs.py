import pandas as pd
import streamlit as st

from insighthub.config import estimated_cost
from insighthub.demo import demo_registry
from insighthub.registry import load_registry
from parts import DEMO, get_settings, get_storage, when

st.title("Runs and connections")
settings, storage = get_settings(), get_storage()
history, connections = st.tabs(["Runs", "Connections"])

with history:
    runs = storage.runs(100)
    if not runs:
        st.info("Every briefing and question is listed here once it has started.")
    else:
        rows = []
        for run in runs:
            minutes = (run.finished_at - run.started_at).total_seconds() / 60 if run.finished_at else None
            rows.append(
                {
                    "Started": when(run.started_at),
                    "What": run.question or f"Briefing {run.period}",
                    "Result": run.status.capitalize(),
                    "Minutes": minutes,
                    "AI tokens": sum(m["input"] + m["output"] for m in run.usage.values()),
                    "Estimated cost": estimated_cost(run.usage),
                    "Problem": run.problem or "",
                }
            )
        st.dataframe(
            pd.DataFrame(rows),
            hide_index=True,
            column_config={
                "What": st.column_config.TextColumn(width="large"),
                "Minutes": st.column_config.NumberColumn(format="%.1f"),
                "AI tokens": st.column_config.NumberColumn(format="%,d"),
                "Estimated cost": st.column_config.NumberColumn(
                    format="$%.3f", help="From OpenAI's list prices in insighthub/config.py. Your bill is on OpenAI's site."
                ),
            },
        )

with connections:
    st.write(
        f"The daily briefing is set for {settings.briefing_time} ({settings.timezone.key}) when `python -m insighthub schedule` is running."
    )
    keys = {
        "OpenAI": (settings.openai_api_key, f"analysis with {settings.fast_model} and {settings.lead_model}"),
        "FRED": (settings.fred_api_key, "US interest rates, inflation and jobs"),
        "football-data.org": (settings.football_data_token, "football scores and tables"),
        "CricketData.org": (settings.cricket_api_key, "cricket scores"),
    }
    st.dataframe(
        pd.DataFrame(
            [{"Service": name, "Key added": "Yes" if key else "No", "Used for": use} for name, (key, use) in keys.items()]
        ),
        hide_index=True,
    )
    if not DEMO and st.button("Test every connection and feed", help="Opens each feed once. Takes about a minute."):
        from insighthub.checkup import check_feeds, check_services
        from insighthub.services import build_services

        with st.spinner("Testing"):
            services = build_services(settings)
            tested = check_services(services)
            check_feeds(services)
        for result in tested:
            text = f"**{result.name}**: {result.message}"
            {"ok": st.success, "failed": st.error, "off": st.info}[result.state](text)

    st.subheader("Feeds and watched pages", anchor=False)
    registry, health = demo_registry() if DEMO else load_registry(), storage.feed_health()
    rows = []
    for feed in (*registry.feeds, *registry.pages):
        known = health.get(feed.id)
        rows.append(
            {
                "Feed": feed.id,
                "Publisher": registry.publishers[feed.publisher].name,
                "State": "Not tried yet" if known is None else "Works" if known.ok else "Fails",
                "Items": known.items if known else None,
                "Message": known.message if known and not known.ok else "",
                "Last tried": when(known.checked_at) if known else "",
                "Address": feed.url,
            }
        )
    st.dataframe(
        pd.DataFrame(rows).sort_values("State"),
        hide_index=True,
        height=480,
        placeholder="",
        column_config={"Address": st.column_config.LinkColumn()},
    )

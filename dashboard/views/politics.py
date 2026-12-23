import pandas as pd
import streamlit as st

from insighthub.india import ALL_REGIONS, UNION_TERRITORIES
from insighthub.schemas import AgentName
from parts import Citations, by_importance, get_storage, no_briefing_yet, show_stories

st.title("Politics")
st.write(
    "Statements, confirmed events, accusations and analysis are labeled separately. "
    "A government statement stays labeled as a statement, however many outlets repeat it."
)

report = get_storage().latest_report(agent=AgentName.POLITICAL)
if report is None:
    no_briefing_yet()
    st.stop()

findings = [f for f in report.findings if f.agent_name is AgentName.POLITICAL]
cites = Citations(report.findings, report)
india, states, world = st.tabs(["Indian politics", "Indian states", "Global politics"])

with india:
    show_stories(
        by_importance(f for f in findings if f.topic_category == "Indian politics"),
        cites,
        f"No national story passed the checks for {report.window.label}.",
    )

with states:
    stories = by_importance(f for f in findings if f.topic_category == "Indian state politics")
    pick = st.selectbox("State or union territory", ["All", *ALL_REGIONS])
    if pick != "All":
        stories = [f for f in stories if pick in f.places]
    show_stories(
        stories, cites, f"No verified state story for {pick if pick != 'All' else 'any state'} on {report.window.label}."
    )

    st.subheader("Coverage", anchor=False)
    st.write(
        "All 28 states and 8 union territories are searched. Zero means nothing was found in the sources checked, not that nothing happened."
    )
    table = pd.DataFrame(
        [
            {
                "Region": region,
                "Kind": "Union territory" if region in UNION_TERRITORIES else "State",
                "Items collected": report.places_seen.get(region, 0),
                "Findings shown": sum(region in f.places for f in findings),
            }
            for region in ALL_REGIONS
        ]
    ).sort_values(["Findings shown", "Items collected"], ascending=False)
    st.dataframe(table, hide_index=True, height=420)

with world:
    show_stories(
        by_importance(f for f in findings if f.topic_category == "Global politics"),
        cites,
        f"No global story passed the checks for {report.window.label}.",
    )

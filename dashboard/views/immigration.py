import pandas as pd
import streamlit as st

from insighthub.agents.immigration import NOTICE
from insighthub.schemas import TOPICS, AgentName
from parts import Citations, get_storage, no_briefing_yet, show_stories

st.title("US immigration")
st.warning(NOTICE, icon=":material/gavel:")

findings = get_storage().recent_findings(agent=AgentName.IMMIGRATION, days=120)
if not findings:
    no_briefing_yet()
    st.stop()

findings.sort(key=lambda f: f.publication_date.timestamp() if f.publication_date else 0, reverse=True)
left, right = st.columns(2)
topics = left.multiselect("Topic", TOPICS[AgentName.IMMIGRATION], placeholder="All topics")
statuses = right.multiselect(
    "Status", sorted({f.immigration.status.value for f in findings if f.immigration}), placeholder="All statuses"
)
shown = [
    f
    for f in findings
    if (not topics or f.topic_category in topics)
    and (not statuses or (f.immigration and f.immigration.status.value in statuses))
]

st.header("Status tracker", anchor=False)
st.write("The status of a rule is read from the Federal Register's own record, not decided by AI.")
st.dataframe(
    pd.DataFrame(
        [
            {
                "Update": f.headline,
                "Status": f.immigration.status.value,
                "Published": f.publication_date.date() if f.publication_date else None,
                "Effective date": f.immigration.effective_date,
                "Comments close": f.immigration.comment_deadline,
                "Source": f.original_url,
            }
            for f in shown
            if f.immigration
        ],
        columns=["Update", "Status", "Published", "Effective date", "Comments close", "Source"],
    ),
    hide_index=True,
    placeholder="",
    column_config={
        "Update": st.column_config.TextColumn(width=330),
        "Status": st.column_config.TextColumn(width=175),
        "Published": st.column_config.DateColumn(format="D MMM YYYY"),
        "Effective date": st.column_config.DateColumn(format="D MMM YYYY"),
        "Comments close": st.column_config.DateColumn(format="D MMM YYYY"),
        "Source": st.column_config.LinkColumn(display_text="Open"),
    },
)

st.header("Details", anchor=False)
show_stories(shown[:30], Citations(shown), "Nothing matches these filters.")

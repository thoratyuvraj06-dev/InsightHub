import streamlit as st

from insighthub.schemas import TOPICS, AgentName
from parts import Citations, by_importance, get_storage, no_briefing_yet, show_stories

st.title("More topics")
report = get_storage().latest_report(agent=AgentName.ADDITIONAL)
if report is None:
    no_briefing_yet()
    st.stop()

topics = TOPICS[AgentName.ADDITIONAL]
findings = [f for f in report.findings if f.agent_name is AgentName.ADDITIONAL]
counts = {topic: sum(f.topic_category == topic for f in findings) for topic in topics}
topic = st.pills("Topic", topics, format_func=lambda t: f"{t} ({counts[t]})")
shown = [f for f in findings if topic is None or f.topic_category == topic]
show_stories(
    by_importance(shown),
    Citations(report.findings, report),
    f"No story on this topic passed the checks for {report.window.label}.",
)

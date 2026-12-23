import streamlit as st

from parts import Citations, by_importance, get_storage, load_report, show_points, show_stories, when
from runner import active_run, show_failure, show_progress, start

EXAMPLES = [
    "What happened in India and globally yesterday?",
    "Give me today's important cricket and football updates.",
    "What is happening in the global stock markets?",
    "How could US financial market developments affect India?",
    "What are the latest F-1 and H-1B immigration updates?",
    "What are the biggest political developments in India?",
    "Which Indian state governments announced important policies?",
    "What are the biggest AI developments this week?",
]

st.title("Ask a question")
st.write("The Main Agent picks the specialists it needs, and every line of the answer links to its sources.")

running = active_run("question")
with st.form("ask", border=False):
    question = st.text_input(
        "Your question", placeholder="What are the latest F-1 and H-1B immigration updates?", max_chars=300
    )
    asked = st.form_submit_button("Ask", type="primary", disabled=bool(running))
example = st.pills("Or try one of these", EXAMPLES, key="example", disabled=bool(running))

chosen = question.strip() if asked else None
if example and example != st.session_state.get("last_example"):
    st.session_state.last_example = example
    chosen = example
if asked and not chosen:
    st.warning("Type a question first.")
if chosen and not running:
    st.session_state.question_run = start(question=chosen)
    st.rerun()

if running:
    show_progress(running)
elif last := st.session_state.get("question_run"):
    show_failure(last)

answered = [r for r in get_storage().runs(80) if r.kind == "question" and r.status == "finished"]
if not answered:
    st.stop()

newest = next((i for i, r in enumerate(answered) if r.run_id == st.session_state.get("question_run")), 0)
run = answered[newest]
if len(answered) > 1:
    run = st.selectbox("Answers so far", answered, index=newest, format_func=lambda r: f"{r.question} ({when(r.finished_at)})")
report = load_report(run.run_id)
cites = Citations(report.findings, report)

st.header(report.question, anchor=False)
asked_agents = ", ".join(a.label.replace(" Intelligence Agent", "") for a in report.agents)
st.caption(
    f"Period: {report.window.label}. Specialists asked: {asked_agents}. {sum(report.items_collected.values()):,} items collected."
)
if report.summary:
    show_points(report.summary, cites)
for missing in report.not_answered:
    st.warning(missing)
if report.connections:
    st.subheader("Connections", anchor=False, help="Analysis, not fact.")
    show_points(report.connections, cites, small=True)
if report.watch_next:
    st.subheader("What to watch", anchor=False, help="Possible scenarios, not confirmed facts.")
    show_points(report.watch_next, cites, small=True)
if report.findings:
    st.subheader("The findings behind this answer", anchor=False)
    show_stories(by_importance(report.findings), cites, "")
if report.gaps:
    with st.expander(f"Not covered ({len(report.gaps)})"):
        for gap in report.gaps:
            st.text(gap)

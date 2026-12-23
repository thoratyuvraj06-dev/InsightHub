import pandas as pd
import streamlit as st

from insighthub.schemas import AgentName
from parts import Citations, by_importance, get_settings, get_storage, no_briefing_yet, show_stories

st.title("Sports")
report = get_storage().latest_report(agent=AgentName.SPORTS)
if report is None:
    no_briefing_yet()
    st.stop()

findings = [f for f in report.findings if f.agent_name is AgentName.SPORTS and f.written_by != "data"]
cites = Citations(report.findings, report)
settings = get_settings()
KEYS = {
    "Cricket": (settings.cricket_api_key, "CRICKET_API_KEY from cricketdata.org"),
    "Football": (settings.football_data_token, "FOOTBALL_DATA_TOKEN from football-data.org"),
}

for tab, sport in zip(st.tabs(list(KEYS)), KEYS, strict=True):
    with tab:
        matches = [m for m in report.matches if m.sport == sport]
        done = [m for m in matches if m.finished]
        ahead = [m for m in matches if not m.finished]
        if matches:
            for title, group in (("Results", done), ("Live and coming up", ahead)):
                st.header(title, anchor=False)
                if not group:
                    st.caption("None in this period.")
                    continue
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "Match": f"{m.home} v {m.away}",
                                "Score": m.score,
                                "Competition": m.competition,
                                "Status": m.status,
                                "Starts": m.starts_at,
                            }
                            for m in sorted(group, key=lambda m: m.starts_at.timestamp() if m.starts_at else 0)
                        ]
                    ),
                    hide_index=True,
                    column_config={
                        "Match": st.column_config.TextColumn(width="medium"),
                        "Starts": st.column_config.DatetimeColumn(format="D MMM, HH:mm", timezone=report.timezone),
                    },
                )
        elif not KEYS[sport][0]:
            st.info(f"Scores are off. Add a free {KEYS[sport][1]} in the office, under Settings, to turn them on.")

        tables = [t for t in report.tables if sport == "Football"]
        for competition in dict.fromkeys(t.competition for t in tables):
            st.header(competition, anchor=False)
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "": t.position, "Team": t.team, "Played": t.played, "Won": t.won, "Drawn": t.drawn,
                            "Lost": t.lost, "Goal difference": t.goal_difference, "Points": t.points,
                        }
                        for t in tables
                        if t.competition == competition
                    ]
                ),
                hide_index=True,
            )  # fmt: skip
        st.header("Stories", anchor=False)
        show_stories(
            by_importance(f for f in findings if f.topic_category == sport),
            cites,
            f"No {sport.lower()} story passed the checks for {report.window.label}.",
        )

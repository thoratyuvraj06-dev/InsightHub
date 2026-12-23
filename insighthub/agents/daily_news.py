"""Agent 5: the previous day's most important news."""

from __future__ import annotations

from ..schemas import AgentName
from .base import SpecialistAgent


class DailyNewsAgent(SpecialistAgent):
    name = AgentName.DAILY_NEWS
    extra_stories = 4
    brief = """\
You prepare a briefing on the most important events of the report period: national news from India and the United
States, international affairs, politics, the economy, technology, business, the environment and science, public policy,
emergencies and disasters.
The date an event happened matters most here. An article published in the period may be about something older. Work out
the true event date from the text. If the text does not show it, use null. Never assume it is the publication date."""

"""Agent 2: Indian national politics, Indian state politics and global politics."""

from __future__ import annotations

from ..india import ALL_REGIONS, regions_in, search_groups
from ..schemas import AgentName, Finding
from ..services import Services
from .base import AgentTask, Collected, SpecialistAgent

STATE_WORDS = '(government OR assembly OR "chief minister" OR cabinet OR election OR policy)'


class PoliticalAgent(SpecialistAgent):
    name = AgentName.POLITICAL
    feeds_match_topics = True
    extra_stories = 4
    brief = """\
You cover politics in three parts.
Indian politics: central government, Parliament, elections and parties, national laws and policy, the Prime Minister and
cabinet, India's foreign relations.
Indian state politics: chief ministers, state governments, assemblies, state elections and policy, in all 28 states and
8 union territories.
Global politics: the United States, United Kingdom, European Union, China, Russia, the Middle East and other major events.
Stay neutral. Use the same tone for every party, leader and country, and never say who is right.
Say who made each statement. Keep government statements, confirmed events, accusations and analysis apart.
In impact, cover economic and political effects where the sources support them."""

    def collect(self, task: AgentTask, services: Services) -> Collected:
        collected = super().collect(task, services)
        if not task.topics or "Indian state politics" in task.topics:
            groups = [[ALL_REGIONS[s][0] for s in task.states]] if task.states else search_groups()
            searches = []
            for number, names in enumerate(groups, start=1):
                places = " OR ".join(f'"{name}"' for name in names)
                places = f"({places})" if len(names) > 1 else places
                query = f"{places} {STATE_WORDS} sourcecountry:IN sourcelang:english"
                searches.append((f"states_{number}", query, "Indian state politics"))
            self.run_searches(searches, collected, task, services)
        for source in collected.sources:
            for region in regions_in(source.title):
                collected.places_seen[region] = collected.places_seen.get(region, 0) + 1
        return collected

    def add_details(self, finding: Finding, draft, sources, task, services) -> Finding:
        if finding.topic_category == "Indian state politics":
            finding.places = finding.places or regions_in(" ".join(s.body for s in sources))[:3]
        elif finding.topic_category == "Global politics":
            finding.places = []
        return finding

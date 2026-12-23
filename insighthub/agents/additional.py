"""Agent 6: technology, business, science, health, environment, education and cybersecurity."""

from __future__ import annotations

from ..schemas import AgentName
from .base import SpecialistAgent


class AdditionalAgent(SpecialistAgent):
    name = AgentName.ADDITIONAL
    feeds_match_topics = True
    extra_stories = 4
    brief = """\
You cover what the other agents do not.
Technology and AI: new models and products, major technology companies, software.
Business: company announcements, mergers and acquisitions, industry trends.
Science and research: discoveries, space, academic research.
Health: public health, medical research, health policy.
Environment: climate, natural disasters, environmental policy.
Education: international education policy, universities, research opportunities.
Cybersecurity: breaches, attacks, vulnerabilities.
Choose significant developments over product reviews, deals and minor updates.
Attribute company claims to the company. Say when research is early, small or not yet peer reviewed, if the source says so.
For a vulnerability, say what is affected and whether a fix exists. Give no instructions for exploiting it."""

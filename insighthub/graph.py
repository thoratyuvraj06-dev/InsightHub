"""The main LangGraph: how the agents work together.

plan ──> the specialists that were chosen, in parallel ──> merge ──> verify ──> report
"""

from __future__ import annotations

import operator
from functools import lru_cache
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Send

from .agents.additional import AdditionalAgent
from .agents.base import AgentTask, SpecialistAgent
from .agents.daily_news import DailyNewsAgent
from .agents.financial import FinancialAgent
from .agents.immigration import ImmigrationAgent
from .agents.main_agent import MainAgent, Plan, Request
from .agents.political import PoliticalAgent
from .agents.sports import SportsAgent
from .agents.verification import SourceVerificationAgent
from .schemas import AgentReport, CheckRecord, Finding, IntelligenceReport, SourceRecord
from .services import Services
from .stopping import Stopped

SPECIALISTS: list[type[SpecialistAgent]] = [
    SportsAgent,
    PoliticalAgent,
    FinancialAgent,
    ImmigrationAgent,
    DailyNewsAgent,
    AdditionalAgent,
]


class MainState(TypedDict, total=False):
    run_id: str
    request: Request
    plan: Plan
    task: AgentTask  # set only inside a specialist's branch
    reports: Annotated[list[AgentReport], operator.add]  # each branch adds its own
    findings: list[Finding]
    sources: dict[str, SourceRecord]
    checks: list[CheckRecord]
    report: IntelligenceReport


@lru_cache(maxsize=1)
def build_graph():
    main, verifier = MainAgent(), SourceVerificationAgent()

    def plan(state: MainState, runtime: Runtime[Services]) -> dict:
        runtime.context.tell("Main Agent: planning", agent="main", doing="planning")
        decided = main.plan(state["request"], runtime.context)
        names = ", ".join(agent.label.replace(" Intelligence Agent", "") for agent in decided.agents)
        runtime.context.tell(
            f"Main Agent: {decided.window.label}. Asking {names}",
            agent="main",
            doing="waiting",
            agents=tuple(decided.agents),
        )
        return {"plan": decided}

    def assign(state: MainState) -> list[Send]:
        question = state["request"].question
        return [
            Send(node_name(agent.value), {"task": main.task_for(agent, state["plan"], question)})
            for agent in state["plan"].agents
        ]

    def specialist_node(agent: SpecialistAgent):
        def work(state: MainState, runtime: Runtime[Services]) -> dict:
            try:
                report = agent.run(state["task"], runtime.context)
            except Stopped:
                raise
            except Exception as error:  # one failing agent must not lose the others' work
                runtime.context.tell(
                    f"{agent.name.label}: stopped with an error ({type(error).__name__})", agent=agent.name, doing="failed"
                )
                report = AgentReport(
                    agent=agent.name, ok=False, gaps=[f"The agent stopped: {type(error).__name__}: {error}"]
                )
            return {"reports": [report]}

        return work

    def merge(state: MainState, runtime: Runtime[Services]) -> dict:
        runtime.context.tell("Main Agent: joining the findings", agent="main", doing="merging")
        findings, sources, checks = main.merge(state["reports"], runtime.context)
        runtime.context.tell(f"Main Agent: {len(findings)} findings go to the source checker", agent="main", doing="waiting")
        return {"findings": findings, "sources": sources, "checks": checks}

    def verify(state: MainState, runtime: Runtime[Services]) -> dict:
        findings, records = verifier.run(state["findings"], state["sources"], runtime.context)
        return {"findings": findings, "checks": state["checks"] + records}

    def report(state: MainState, runtime: Runtime[Services]) -> dict:
        finished = main.write_report(
            state["run_id"],
            state["request"],
            state["plan"],
            state["reports"],
            state["findings"],
            state["sources"],
            state["checks"],
            runtime.context,
        )
        runtime.context.tell("Main Agent: the report is ready", agent="main", doing="finished")
        return {"report": finished}

    graph = StateGraph(MainState, context_schema=Services)
    graph.add_node("main_agent_plan", plan)
    graph.add_node("main_agent_merge", merge)
    graph.add_node("source_verification_agent", verify)
    graph.add_node("main_agent_report", report)
    nodes = []
    for specialist in SPECIALISTS:
        agent = specialist()
        nodes.append(node_name(agent.name.value))
        graph.add_node(nodes[-1], specialist_node(agent))
        graph.add_edge(nodes[-1], "main_agent_merge")
    graph.add_edge(START, "main_agent_plan")
    graph.add_conditional_edges("main_agent_plan", assign, nodes)
    graph.add_edge("main_agent_merge", "source_verification_agent")
    graph.add_edge("source_verification_agent", "main_agent_report")
    graph.add_edge("main_agent_report", END)
    return graph.compile(name="InsightHub AI")


def node_name(agent: str) -> str:
    return f"{agent}_agent"

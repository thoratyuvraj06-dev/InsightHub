from datetime import date

import pytest

from insighthub.agents.main_agent import MainAgent, Request, plan_by_keywords
from insighthub.agents.sports import SportsAgent
from insighthub.llm import LLMError
from insighthub.pipeline import run, save_files
from insighthub.render import to_html, to_markdown
from insighthub.schemas import AgentName, Kind, PlanDraft

A = AgentName


@pytest.mark.parametrize(
    ("question", "agents", "period"),
    [  # the example questions from the specification
        ("What happened in India and globally yesterday?", {A.DAILY_NEWS, A.POLITICAL}, "yesterday"),
        ("Give me today's important cricket and football updates.", {A.SPORTS}, "today"),
        ("What is happening in the global stock markets?", {A.FINANCIAL}, "latest"),
        ("How could US financial market developments affect India?", {A.FINANCIAL}, "latest"),
        ("What are the latest F-1 and H-1B immigration updates?", {A.IMMIGRATION}, "latest"),
        ("What are the biggest political developments in India?", {A.POLITICAL}, "latest"),
        ("Which Indian state governments announced important policies?", {A.POLITICAL}, "latest"),
        ("What are the biggest AI developments this week?", {A.ADDITIONAL}, "this_week"),
    ],
)
def test_example_questions_reach_the_right_agents_without_ai(question, agents, period):
    plan = plan_by_keywords(question)
    assert set(plan.agents) == agents and plan.period == period


def test_a_complete_briefing_asks_everyone(demo_without_ai):
    plan = MainAgent().plan(Request(question="Give me a complete daily intelligence briefing."), demo_without_ai)
    assert set(plan.agents) == set(AgentName) and plan.window.first_day == date(2026, 12, 20)


def test_the_plan_ignores_topics_and_states_that_do_not_exist(demo):
    class Planner:
        usable, stopped_because, usage = True, None, {}

        def ask(self, schema, *args, **kwargs):
            return PlanDraft(agents=["political"], period="latest", topics=["Indian state politics", "Gossip"],
                             states=["tamil nadu", "Atlantis"], search_terms=['a "quoted" name'], whole_briefing=False)  # fmt: skip

    demo.llm = Planner()
    plan = MainAgent().plan(Request(question="q"), demo)
    assert plan.topics == ["Indian state politics"] and plan.states == ["Tamil Nadu"] and plan.search_terms == ["a quoted name"]


# ---------------------------------------------------------------- whole runs on the invented world


def test_briefing_from_start_to_finish(demo, tmp_path):
    report = run(services=demo)
    assert report.window.first_day == date(2026, 12, 20) and report.ai_used
    assert {f.agent_name for f in report.findings} == set(AgentName)

    # Deliberate mistakes in the script are caught, each for the right reason.
    removed = {c.claim: c.reason for c in report.checks if c.action == "removed"}
    assert "not in the source: 900" in removed["The project cost 900 million."]
    assert "certain" in removed["The second line will open within two years."]
    assert "cause" in removed["Cases fell because the winter was mild."]
    assert "not on the report day" in removed["How Sample Valley is recovering from the storm"]
    shown = to_markdown(report).split("## Left out after checking")[0]
    assert "900 million" not in shown and "within two years" not in shown

    # The housing bill was found by two agents and appears once.
    housing = [f for f in report.findings if "housing bill" in f.headline.lower()]
    assert len(housing) == 1 and AgentName.DAILY_NEWS in housing[0].also_found_by

    # The metro story has two outlets that disagree on one number, and says so.
    metro = next(f for f in report.findings if "metro" in f.headline.lower())
    assert metro.conflicts and metro.claims[0].independent_outlets == 2
    assert next(f for f in report.findings if "ferry" in f.headline).finding_id in report.undated

    # Everything shown can be traced to a collected source.
    known = {s.source_id for s in report.sources}
    for finding in report.findings:
        assert set(finding.source_ids) <= known and finding.original_url in {s.url for s in report.sources}
        for claim in finding.claims:
            assert claim.kind in Kind and set(claim.source_ids) <= known

    saved = demo.storage.latest_report()
    assert saved.model_dump() == report.model_dump()
    markdown, page = save_files(report, tmp_path / "out")
    assert "[[1]](https://" in markdown.read_text(encoding="utf-8") and page.read_text(encoding="utf-8").startswith(
        "<!DOCTYPE html>"
    )


def test_without_a_key_the_app_still_reports_but_adds_nothing(demo_without_ai):
    report = run(services=demo_without_ai)
    assert not report.ai_used and "AI is off" in report.gaps[0]
    stories = [f for f in report.findings if f.written_by != "data"]
    sources = {s.source_id: s for s in report.sources}
    assert stories
    for finding in stories:
        assert finding.written_by == "publisher" and not finding.immediate_impact and not finding.future_implications
        for claim in finding.claims:
            source = sources[claim.source_ids[0]]
            assert claim.text in f"{source.title} {source.summary}", "only the publisher's own words"


def test_one_broken_agent_does_not_stop_the_others(demo, monkeypatch):
    monkeypatch.setattr(SportsAgent, "collect", lambda *args: 1 / 0)
    from insighthub.graph import build_graph

    build_graph.cache_clear()
    report = run(services=demo)
    build_graph.cache_clear()
    assert any("Sports Intelligence Agent: The agent stopped: ZeroDivisionError" in gap for gap in report.gaps)
    assert AgentName.POLITICAL in {f.agent_name for f in report.findings}


def test_a_key_that_stops_working_falls_back_to_headlines(demo):
    class Refused:
        usable, stopped_because, usage = True, None, {}

        def ask(self, *args, **kwargs):
            self.usable, self.stopped_because = False, "The OpenAI account has no credit left."
            raise LLMError(self.stopped_because)

    demo.llm = Refused()
    report = run(services=demo)
    assert report.gaps[0] == "AI stopped during this run: The OpenAI account has no credit left."
    assert all(f.written_by != "ai" for f in report.findings) and report.findings


def test_a_question_with_no_answer_says_so(demo):
    report = run(question="Any cricket news about Atlantis?", services=demo)
    demo.registry.feeds.clear()
    report = run(question="What are the biggest AI developments this week?", services=demo)
    assert report.summary == [] and "could not be verified" in report.not_answered[-1]


def test_a_failed_run_is_recorded(demo, monkeypatch):
    monkeypatch.setattr(MainAgent, "merge", lambda *args: 1 / 0)
    from insighthub.graph import build_graph

    build_graph.cache_clear()
    with pytest.raises(ZeroDivisionError):
        run(services=demo)
    build_graph.cache_clear()
    assert demo.storage.runs()[0].status == "failed"


def test_report_text_cannot_inject_code_into_the_page(demo):
    report = run(services=demo)
    report.findings[0].headline = "<script>alert(1)</script> [x](javascript:alert(1))"
    page = to_html(report)
    assert "<script>alert(1)" not in page and "&lt;script&gt;" in page
    assert "[x](javascript" not in to_markdown(report)

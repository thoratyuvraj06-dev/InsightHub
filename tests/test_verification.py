"""The strict rules of the spec, tested against an AI model that breaks all of them."""

from datetime import date

import pytest
from pydantic import ValidationError

from conftest import make_source
from insighthub.agents.base import AgentTask
from insighthub.agents.immigration import ImmigrationAgent
from insighthub.agents.verification import SourceVerificationAgent, independent_outlets, rule_problem
from insighthub.grouping import StoryGroup
from insighthub.llm import LLMError
from insighthub.schemas import (
    AgentName,
    AgentReport,
    Basis,
    CheckDraft,
    Claim,
    Conflict,
    Evidence,
    Finding,
    ImmigrationStoryDraft,
    Kind,
    LegalStatus,
    Level,
    SourceType,
    StoryDraft,
    Verdict,
)


class Model:
    """Stands in for the AI model and returns prepared answers."""

    usable, stopped_because, usage = True, None, {}

    def __init__(self, *answers):
        self.answers = list(answers)

    def ask(self, schema, instructions, content, lead=False):
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def claim(text, part="what", basis=Basis.NEWS_REPORT, sources=None) -> Claim:
    kind = {"what": Kind.FACT, "why": Kind.FACT, "impact": Kind.ANALYSIS, "outlook": Kind.FORECAST}[part]
    ids = sources or [make_source().source_id]
    return Claim(text=text, part=part, kind=kind, basis=basis if kind is Kind.FACT else None, source_ids=ids)


def finding(*claims, sources=None, **changes) -> Finding:
    lead = (sources or [make_source()])[0]
    fields = {
        "finding_id": "t1",
        "agent_name": AgentName.DAILY_NEWS,
        "topic_category": "International",
        "classification": Kind.FACT,
        "headline": "Council approves plan",
        "description": "",
        "publisher": lead.publisher,
        "original_url": lead.url,
        "source_type": lead.source_type,
        "confidence": Level.LOW,
        "importance": Level.HIGH,
        "source_ids": [s.source_id for s in (sources or [make_source()])],
        "last_retrieved_at": lead.retrieved_at,
        "claims": list(claims),
    }
    return Finding(**{**fields, **changes})


def check(item, sources, services, *answers):
    services.llm = Model(*answers) if answers else None
    return SourceVerificationAgent().check(item, {s.source_id: s for s in sources}, services)


def verdicts(*rows) -> CheckDraft:
    return CheckDraft(
        checks=[
            {"claim": c, "verdict": v, "supporting_sources": s, "quotes": q, "problem": "", "rewrite": r}
            for c, v, s, q, r in rows
        ]
    )


HEADLINE_OK = ("C0", "supported", ["S1"], ["council approved a plan"], None)


@pytest.fixture
def services(demo, registry):
    demo.registry = registry
    return demo


@pytest.mark.parametrize(
    ("text", "kind", "reason"),
    [
        ("The council approved 420 homes.", Kind.FACT, "number is not in the source: 420"),
        ("The mayor said “we will build it by Christmas”.", Kind.FACT, "quoted words"),
        ("Rents fell because the plan was approved.", Kind.FACT, "cause"),
        ("Rents fell because the plan was approved.", Kind.ANALYSIS, "cause"),
        ("Work will finish early.", Kind.FORECAST, "certain"),
        ("Now is a good time to buy shares in builders, which could rise.", Kind.FORECAST, "advice"),
        ("The council approved a plan for 42 homes on Sunday 20 December 2026.", Kind.FACT, None),
        ("Rents could fall because of the plan.", Kind.ANALYSIS, None),
    ],
)
def test_rules_catch_what_the_source_does_not_say(text, kind, reason):
    source = make_source()
    item = finding(claim("x"), event_date=date(2026, 12, 20))
    problem = rule_problem(text, kind, [source], item)
    assert (problem is None) if reason is None else (reason in problem)


def test_unsupported_claims_are_cut_and_logged(services):
    source = make_source()
    item = finding(
        claim("The council approved a plan for 42 homes."), claim("The mayor resigned."), claim("Rents may change.", "impact")
    )
    checked, log = check(
        item, [source], services,
        verdicts(
            HEADLINE_OK,
            ("C1", "supported", ["S1"], ["approved a plan for 42 homes"], None),
            ("C2", "not_supported", [], [], None),
            ("C3", "supported", ["S1"], [], None),
        ),
    )  # fmt: skip
    assert checked.description == "The council approved a plan for 42 homes."
    assert checked.claims[0].verdict is Verdict.SUPPORTED and checked.claims[0].support[0].quote
    assert [r.claim for r in log if r.action == "removed"] == ["The mayor resigned."]


def test_a_supported_verdict_with_an_invented_quote_is_not_trusted(services):
    item = finding(claim("The council approved a plan."))
    checked, log = check(
        item,
        [make_source()],
        services,
        verdicts(HEADLINE_OK, ("C1", "supported", ["S1"], ["the vote was unanimous and final"], None)),
    )
    assert checked is None
    assert "No fact in this story could be confirmed" in log[-1].reason


@pytest.mark.parametrize("quote", ["the council", "work would start in March"])
def test_a_scrap_or_an_unrelated_quote_is_not_support(services, quote):
    item = finding(claim("The council approved a plan."))
    assert check(item, [make_source()], services, verdicts(HEADLINE_OK, ("C1", "supported", ["S1"], [quote], None)))[0] is None


def test_an_accusation_is_never_shown_as_a_verified_fact(services):
    source = make_source(summary="Opposition leaders accused the mayor of hiding the cost of the council plan.")
    item = finding(claim("Opposition leaders accused the mayor of hiding the cost."), headline="Mayor accused over plan")
    ok = ("C0", "supported", ["S1"], ["accused the mayor of hiding"], None)
    answer = verdicts(ok, ("C1", "supported", ["S1"], ["accused the mayor of hiding the cost"], None))
    checked, _ = check(item, [source], services, answer)
    assert checked.claims[0].label == "Allegation" and checked.confidence is Level.LOW


def test_partly_supported_claims_are_cut_back_or_removed(services):
    good = verdicts(
        HEADLINE_OK, ("C1", "partly", ["S1"], ["approved a plan for 42 homes"], "The council approved a plan for 42 homes.")
    )
    checked, _ = check(finding(claim("The council approved and paid for 42 homes.")), [make_source()], services, good)
    assert checked.claims[0].verdict is Verdict.REWORDED and "paid" not in checked.description
    bad = verdicts(HEADLINE_OK, ("C1", "partly", ["S1"], ["approved a plan for 42 homes"], "The council approved 99 homes."))
    assert check(finding(claim("The council approved and paid for 42 homes.")), [make_source()], services, bad)[0] is None


def test_an_overstated_headline_is_replaced_by_the_publishers(services):
    item = finding(claim("The council approved a plan."), headline="Council solves housing crisis")
    answer = verdicts(("C0", "not_supported", [], [], None), ("C1", "supported", ["S1"], ["council approved a plan"], None))
    assert check(item, [make_source()], services, answer)[0].headline == "Council approves plan"


def test_source_with_a_false_address_is_dropped(services):
    impostor = make_source(url="https://bbc-news.example/story")  # says BBC, but is not a BBC address
    item = finding(claim("The council approved a plan.", sources=[impostor.source_id]), sources=[impostor])
    checked, log = check(item, [impostor], services)
    assert checked is None and any("address" in r.reason for r in log)


def test_event_date_must_be_shown_by_the_source(services):
    ok = verdicts(HEADLINE_OK, ("C1", "supported", ["S1"], ["council approved a plan"], None))
    right = finding(claim("The council approved a plan."), event_date=date(2026, 12, 20), event_date_note="on Sunday")
    assert check(right, [make_source()], services, ok)[0].event_date == date(2026, 12, 20)
    ok = verdicts(HEADLINE_OK, ("C1", "supported", ["S1"], ["council approved a plan"], None))
    wrong = finding(claim("The council approved a plan."), event_date=date(2026, 12, 18), event_date_note="on Friday")
    checked = check(wrong, [make_source()], services, ok)[0]
    assert checked.event_date is None and "do not state" in checked.event_date_note


def test_confidence_depends_on_evidence(services):
    def rated(sources, **changes):
        item = finding(
            claim("The council approved a plan.", sources=[s.source_id for s in sources], **changes), sources=sources
        )
        rows = [f"S{i}" for i in range(1, len(sources) + 1)]
        answer = verdicts(HEADLINE_OK, ("C1", "supported", rows, ["council approved a plan"], None))
        return check(item, sources, services, answer)[0]

    one = rated([make_source()])
    assert one.confidence is Level.MEDIUM and "second one" in one.confidence_reason
    guardian = make_source(
        "https://www.theguardian.com/x", publisher="The Guardian", owner="The Guardian",
        summary="After a long meeting the town council approved a plan that will bring new housing to the riverside, officials confirmed.",
    )  # fmt: skip
    two = rated([make_source(), guardian])
    assert two.confidence is Level.HIGH and two.claims[0].independent_outlets == 2
    assert two.claims[0].standing == "Independently verified by 2 outlets"
    headline_only = rated([make_source(evidence=Evidence.HEADLINE, summary="", title="Council approved a plan")])
    assert headline_only.confidence is Level.LOW
    said = rated([make_source(), guardian], basis=Basis.OFFICIAL_STATEMENT)
    assert said.claims[0].standing == "Official statement", "two papers repeating a statement do not verify it"
    accused = rated([make_source(), guardian], basis=Basis.ALLEGATION)
    assert accused.claims[0].label == "Allegation" and accused.confidence is Level.LOW


def test_same_owner_or_same_agency_text_is_not_independent():
    text = "The council approved a plan for 42 homes on Sunday. The mayor said work would start in March. Residents spoke for an hour."
    toi = make_source(
        "https://timesofindia.indiatimes.com/a", publisher="The Times of India", owner="The Times Group", summary=text
    )
    et = make_source(
        "https://economictimes.indiatimes.com/a",
        publisher="The Economic Times",
        owner="The Times Group",
        summary="Other words entirely.",
    )
    ndtv = make_source("https://www.ndtv.com/a", publisher="NDTV", owner="NDTV", summary=text)
    assert independent_outlets([toi, et]) == 1
    assert independent_outlets([toi, ndtv]) == 1, "identical agency copy counts once"


def test_conflicts_are_kept_only_if_both_versions_are_real(services):
    sources = [
        make_source(),
        make_source(
            "https://www.theguardian.com/x",
            publisher="The Guardian",
            owner="The Guardian",
            summary="The council approved a plan for 45 homes.",
        ),
    ]
    ids = [s.source_id for s in sources]

    def with_versions(first, second):
        conflict = Conflict(
            point="number of homes",
            versions=[{"text": first, "source_ids": [ids[0]]}, {"text": second, "source_ids": [ids[1]]}],
        )
        item = finding(claim("The council approved a plan."), sources=sources, conflicts=[conflict])
        return check(
            item, sources, services, verdicts(HEADLINE_OK, ("C1", "supported", ["S1"], ["council approved a plan"], None))
        )[0]

    assert with_versions("42 homes", "45 homes").conflicts
    assert not with_versions("42 homes", "60 homes").conflicts


def test_if_the_ai_check_fails_the_finding_says_so(services):
    checked, _ = check(
        finding(claim("The council approved a plan for 42 homes.")),
        [make_source()],
        services,
        LLMError("OpenAI could not be reached."),
    )
    assert checked.confidence is Level.LOW and checked.claims[0].verdict is Verdict.RULES_ONLY
    assert "Only the rule checks" in checked.flags[0]


# ---------------------------------------------------------------- the report format itself


def test_a_finding_cannot_exist_without_a_source():
    with pytest.raises(ValidationError):
        finding(claim("x"), source_ids=[])
    with pytest.raises(ValidationError):
        Claim(text="x", part="what", kind=Kind.FACT, source_ids=[])
    with pytest.raises(ValidationError, match="without a source record"):
        AgentReport(agent=AgentName.SPORTS, findings=[finding(claim("x"))], sources=[])


def test_a_forecast_cannot_be_labeled_as_fact():
    with pytest.raises(ValidationError):
        Claim(text="It will rain.", part="outlook", kind=Kind.FACT, source_ids=["S1"])


def test_the_ai_model_has_no_field_for_urls_publishers_or_publication_dates():
    for draft in (StoryDraft, ImmigrationStoryDraft):
        assert not {"url", "publisher", "publication_date", "source_type", "confidence", "status"} & set(draft.model_fields)


# ---------------------------------------------------------------- a dishonest writer


def story(**changes) -> dict:
    fields = {
        "headline": "Rule changes wages", "topic": "H-1B", "event_date": None, "event_date_words": None,
        "facts": [{"text": "The department proposes new wage levels.", "source_ids": ["S1"], "basis": "official_statement"}],
        "why": [], "impact": [], "outlook": [], "affected": [], "importance": "High", "conflicts": [],
        "who_is_affected": "", "court_action": "none_mentioned", "court_action_source_ids": [], "case_by_case": True,
    }  # fmt: skip
    return {**fields, **changes}


def proposed_rule():
    return make_source(
        "https://www.federalregister.gov/documents/2026/11/17/x", publisher="Federal Register", owner="Federal Register",
        source_type=SourceType.OFFICIAL, title="Proposed wage levels", summary="The department proposes new wage levels.",
        collected_by="federal_register", details={"document_type": "Proposed Rule", "action": "Notice of proposed rulemaking."},
    )  # fmt: skip


def write(services, draft, *sources):
    agent = ImmigrationAgent()
    services.llm = Model(draft)
    from insighthub.agents.main_agent import MainAgent, Request

    plan = MainAgent().plan(Request(), services)
    task = AgentTask(window=plan.window, published_until=plan.published_until)
    return agent._write_with_ai(StoryGroup("I1", list(sources), "H-1B", importance=Level.HIGH), task, services)


def test_invented_source_ids_never_reach_a_finding(services):
    draft = ImmigrationStoryDraft(**story(facts=[
        {"text": "The department proposes new wage levels.", "source_ids": ["S1", "S9"], "basis": "official_statement"},
        {"text": "The lottery is cancelled.", "source_ids": ["S7"], "basis": "news_report"},
    ]))  # fmt: skip
    made, notes = write(services, draft, proposed_rule())
    assert [c.text for c in made.claims] == ["The department proposes new wage levels."]
    assert made.claims[0].source_ids == [proposed_rule().source_id]
    assert notes[0].reason == "It cites no source that was collected."


def test_the_ai_cannot_turn_a_proposal_into_law(services):
    draft = ImmigrationStoryDraft(**story(headline="New wage rule is now law"))
    made, _ = write(services, draft, proposed_rule())
    assert made.immigration.status is LegalStatus.PROPOSED
    assert "not law" in made.immigration.status_reason


def test_a_court_status_needs_a_source_that_mentions_a_court(services):
    claimed = story(court_action="blocked", court_action_source_ids=["S1"])
    made, _ = write(services, ImmigrationStoryDraft(**claimed), proposed_rule())
    assert made.immigration.status is LegalStatus.PROPOSED
    ruling = make_source(summary="A federal judge blocked the rule on Friday and granted an injunction.")
    made, _ = write(services, ImmigrationStoryDraft(**{**claimed, "court_action_source_ids": ["S2"]}), proposed_rule(), ruling)
    assert made.immigration.status is LegalStatus.BLOCKED and "BBC" in made.immigration.status_reason


def test_news_without_an_official_source_is_marked_unconfirmed(services):
    made, _ = write(services, ImmigrationStoryDraft(**story()), make_source(summary="The department proposes new wage levels."))
    assert made.immigration.status is LegalStatus.UNCLEAR and made.immigration.official_source_id is None

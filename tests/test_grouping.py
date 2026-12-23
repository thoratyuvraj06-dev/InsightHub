from datetime import timedelta

from conftest import NOW, make_source
from insighthub.agents.base import _within_period
from insighthub.grouping import best_sources, group_sources, matching_first, spread_over_topics
from insighthub.schemas import SourceType


def report(number, title, summary, owner="A", **changes):
    return make_source(f"https://www.bbc.co.uk/{number}", title=title, summary=summary, owner=owner, publisher=owner, **changes)


def test_two_reports_of_one_event_are_joined_and_others_are_not():
    groups = group_sources(
        [
            report(
                1, "Central bank holds repo rate at 5.5%", "The committee voted to keep the repo rate unchanged at 5.5%.", "A"
            ),
            report(
                2,
                "Repo rate unchanged at 5.5 pc, EMIs to stay steady",
                "Home loan EMIs stay the same after the bank held the repo rate.",
                "B",
            ),
            report(
                3,
                "Floods kill 23 after cyclone makes landfall",
                "At least 23 people have died in floods on the east coast.",
                "A",
            ),
            report(
                4,
                "City 2-1 Rovers: stoppage-time header takes champions top",
                "The champions moved to the top of the table.",
                "B",
            ),
        ]
    )
    assert sorted(len(g.sources) for g in groups) == [1, 1, 2]
    assert groups[0].outlets == 2, "the event with the widest coverage comes first"


def test_two_federal_documents_are_never_joined():
    same = {"collected_by": "federal_register", "source_type": SourceType.OFFICIAL}
    title = "Wage Protections for the Employment of Certain Foreign Nationals"
    assert (
        len(
            group_sources(
                [report(1, title, "Final rule on wages.", **same), report(2, title, "Proposed rule on wages.", **same)]
            )
        )
        == 2
    )


def test_the_same_headline_a_week_apart_is_a_different_event():
    title, text = "Markets close higher as IT shares lead gains", "The benchmark indices rose with technology stocks leading."
    old = report(2, title, text, "B", published_at=NOW - timedelta(days=8))
    assert len(group_sources([report(1, title, text), old])) == 2


def test_a_busy_topic_cannot_push_out_the_others():
    groups = group_sources([report(n, f"Unrelated headline number {n} about thing{n}", f"Text{n} thing{n}") for n in range(12)])
    for group in groups[:10]:
        group.topic = "Busy"
    for group in groups[10:]:
        group.topic = "Quiet"
    assert sum(g.topic == "Quiet" for g in spread_over_topics(groups, 6)) == 2


def test_a_question_pulls_up_the_stories_it_is_about():
    groups = group_sources(
        [
            report(1, "Parliament debates the budget", "Members spoke for hours.", "A"),
            report(2, "Karnataka cabinet approves library plan", "The cabinet met on Sunday.", "A"),
        ]
    )
    assert "Karnataka" in matching_first(groups, "What did the Karnataka cabinet decide?")[0].lead.title


def test_different_outlets_are_preferred_over_repeats():
    group = group_sources(
        [report(n, "Council approves housing plan", "The council approved the plan.", owner) for n, owner in enumerate("AAAB")]
    )[0]
    assert {s.owner for s in best_sources(group, limit=2)} == {"A", "B"}


def test_an_undated_item_is_news_only_once(demo):
    item = report(1, "Undated release", "A release without a date.", published_at=None)
    start = NOW + timedelta(days=400)  # after the moment the item is first seen
    assert _within_period([item], NOW - timedelta(days=1), NOW, demo)[0] == [item]
    assert _within_period([item], start, start, demo)[0] == []

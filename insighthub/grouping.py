"""Puts reports of the same event together, and ranks events by how widely they are covered."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np

from .schemas import Evidence, Level, SourceRecord, SourceType, Window
from .text import key_terms, similarity_matrix

# Two reports this similar are treated as one event. Set on 58 test headlines about 32
# events: 0.25 joined 25 of 27 true pairs and no false ones; 0.15 began joining strangers.
SAME_EVENT = 0.25
MAX_DAYS_APART = 3
NIGHT = timedelta(hours=6)


@dataclass
class StoryGroup:
    group_id: str
    sources: list[SourceRecord]
    topic: str
    score: float = 0.0
    importance: Level | None = None
    text_read: bool = field(default=False, repr=False)

    @property
    def lead(self) -> SourceRecord:
        return self.sources[0]

    @property
    def outlets(self) -> int:
        """Independent outlets covering this event."""
        return len({s.owner for s in self.sources})

    @property
    def first_published(self) -> datetime | None:
        moments = [moment for s in self.sources if (moment := s.published_at or s.first_seen_at)]
        return min(moments, default=None)

    def published_in(self, window: Window) -> bool:
        """Did the news come out in this period, or in the night after it? Late events are often reported after midnight."""
        moment = self.first_published
        return moment is not None and window.start <= moment < window.end + NIGHT


def group_sources(sources: list[SourceRecord]) -> list[StoryGroup]:
    """Greedy grouping: each report joins the most similar group, or starts a new one.

    A report must be similar to the group on average, not just to one member, so
    that a chain of loosely related headlines does not become one story.
    """
    unique = list({s.source_id: s for s in sources}.values())
    unique.sort(key=_preference)
    if not unique:
        return []
    similar = similarity_matrix([s.title for s in unique], [s.summary[:400] for s in unique])
    moments = np.array([_timestamp(s) for s in unique])
    register = np.array([s.collected_by == "federal_register" for s in unique])
    members: list[list[int]] = []
    group_of = np.zeros(len(unique), dtype=int)
    for index in range(len(unique)):
        if members:
            earlier = group_of[:index]
            sizes = np.bincount(earlier)
            scores = np.bincount(earlier, weights=similar[index, :index]) / sizes  # average similarity to each group
            first = moments[[group[0] for group in members]]
            scores[np.abs(first - moments[index]) > MAX_DAYS_APART * 86400] = 0  # unknown dates (nan) are let through
            if register[index]:  # two Federal Register documents are always separate, however alike their titles are
                scores[np.bincount(earlier, weights=register[:index]) > 0] = 0
            best = len(scores) - 1 - int(np.argmax(scores[::-1]))
            if scores[best] >= SAME_EVENT:
                members[best].append(index)
                group_of[index] = best
                continue
        group_of[index] = len(members)
        members.append([index])

    groups = []
    for number, group in enumerate(members, start=1):
        reports = [unique[i] for i in group]
        groups.append(StoryGroup(group_id=f"I{number}", sources=reports, topic=reports[0].topics[0], score=_score(reports)))
    groups.sort(key=lambda g: g.score, reverse=True)
    return groups


def _preference(source: SourceRecord) -> tuple:
    """Official sources first, then reports with more text, then newer ones."""
    moment = source.published_at or source.first_seen_at
    return (
        source.source_type is not SourceType.OFFICIAL,
        source.evidence is Evidence.HEADLINE,
        -(moment.timestamp() if moment else 0),
        source.source_id,
    )


def _timestamp(source: SourceRecord) -> float:
    moment = source.published_at or source.first_seen_at
    return moment.timestamp() if moment else math.nan


def _score(reports: list[SourceRecord]) -> float:
    outlets = len({r.owner for r in reports})
    score = 2.0 * outlets
    if any(r.source_type is SourceType.OFFICIAL for r in reports):
        score += 1.0
    if all(r.evidence is Evidence.HEADLINE for r in reports):
        score -= 1.0
    return score


def matching_first(groups: list[StoryGroup], question: str) -> list[StoryGroup]:
    """Rank stories that share words with the question higher."""
    asked = set(key_terms(question))
    for group in groups:
        words = set(key_terms(f"{group.lead.title} {group.lead.summary}"))
        group.score += 2.0 * len(asked & words)
    return sorted(groups, key=lambda g: g.score, reverse=True)


def spread_over_topics(groups: list[StoryGroup], limit: int) -> list[StoryGroup]:
    """Take the best group of each topic in turn, so one busy topic can't fill the list."""
    queues: dict[str, list[StoryGroup]] = {}
    for group in groups:
        queues.setdefault(group.topic, []).append(group)
    chosen: list[StoryGroup] = []
    while len(chosen) < limit and any(queues.values()):
        for queue in queues.values():
            if queue and len(chosen) < limit:
                chosen.append(queue.pop(0))
    return chosen


def best_sources(group: StoryGroup, limit: int = 4) -> list[SourceRecord]:
    """Up to `limit` reports, preferring different outlets over repeats from one."""
    picked, owners = [], set()
    for source in group.sources:
        if source.owner not in owners:
            picked.append(source)
            owners.add(source.owner)
    picked += [s for s in group.sources if s not in picked]
    return picked[:limit]

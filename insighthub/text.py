"""Small text helpers used by the collectors and the verification agent."""

from __future__ import annotations

import hashlib
import html
import math
import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import numpy as np
from rapidfuzz import fuzz

# ---------------------------------------------------------------- cleaning


class _TagStripper(HTMLParser):
    _SKIP = {"script", "style"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skipping = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self._skipping += 1
        self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in self._SKIP and self._skipping:
            self._skipping -= 1
        self.parts.append(" ")

    def handle_data(self, data):
        if not self._skipping:
            self.parts.append(data)


def clean(value: str | None, limit: int | None = None) -> str:
    """Remove HTML and extra spaces. Cuts at a word end when a limit is given."""
    if not value:
        return ""
    for _ in range(3):  # some feeds escape their text two or three times over
        before = value
        if "<" in value:
            stripper = _TagStripper()
            stripper.feed(value)
            stripper.close()
            value = "".join(stripper.parts)
        value = html.unescape(value)
        if value == before:
            break
    value = re.sub(r"\s+", " ", value).strip()
    value = re.sub(r"\s+([,.;:!?])", r"\1", value)
    if limit and len(value) > limit:
        value = value[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return value


_SIGN_OFF = re.compile(r"\s*The post\b.{3,300}?\b(?:appeared first|first appeared) on\b.{2,80}$")
_CUT_OFF = re.compile(
    r"\s*\[\s*(?:…|\.{3})\s*\]\s*(?:(?:Continue reading|Read more|READ MORE)\b.{0,80})?$|"
    r"(?<=[.!?…])\s*(?:Continue reading|Read more|READ MORE)\b.{0,80}$"
)
_BYLINE = re.compile(  # "Emma Writer Mon, 12/21/2026 - 04:29 PM Byline(s) Emma Writer"
    r"^.{0,80}?\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun), \d{1,2}/\d{1,2}/\d{4} - \d{1,2}:\d{2} [AP]M\s*|\s*\bByline\(s\).{0,120}$"
)
_TABLE = re.compile(r",? as (?:under|below|follows):?\s+S(?:l|r)?\.? ?No\b.*$")  # a press release's table, as one long line


def tidy_summary(title: str, summary: str) -> str:
    """A feed's summary without what the website's software adds to it: sign-offs, bylines and the title once more."""
    rest = summary[len(title) :].lstrip(" .:-–—") if summary.startswith(title) else ""
    if len(title) >= 12 and rest and not rest[0].islower():  # not when the first sentence simply begins like the title
        summary = rest
    for pattern in (_SIGN_OFF, _BYLINE, _TABLE):
        summary = pattern.sub("", summary)
    shorter = _CUT_OFF.sub("", summary)
    if shorter != summary and not re.search(r"[.!?][\"”’)]*$", shorter):  # the feed stops in the middle of a sentence
        whole = sentences(shorter)[:-1]
        shorter = " ".join(whole) if whole else f"{shorter}…"
    return shorter.strip()


def in_latin_letters(value: str) -> bool:
    """False for Hindi, Arabic, Chinese and so on. The reports are in English, so such items can't be used."""
    letters = [c for c in value if c.isalpha()]
    return 2 * sum(c < "\u0250" for c in letters) >= len(letters)


# A full stop after one of these does not end a sentence: "on Dec. 17", "the U.S. Labor Department".
_SHORT_FORM = re.compile(
    r"(?:^|[\s(\"“‘])(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec|Mr|Mrs|Ms|Dr|Prof|Sen|Rep|Gov|Gen|Lt|Col|Sgt|St|Nos?|Sl|"
    r"Sr|Jr|Inc|Ltd|Co|Corp|Dept|Rs|Fig|Vol|Sec|Art|vs?|a\.m|p\.m|i\.e|e\.g|(?:[A-Za-z]\.)*[A-Z])\.$"
)


def sentences(value: str) -> list[str]:
    parts: list[str] = []
    for piece in re.split(r"(?:(?<=[.!?])|(?<=[.!?][\"”’)]))\s+(?=[\"“‘(]*[A-Z0-9])", value.strip()):
        if parts and _SHORT_FORM.search(parts[-1]):
            parts[-1] += f" {piece}"
        elif piece:
            parts.append(piece)
    return parts


def states_something(sentence: str) -> bool:
    """A statement a reader can use: not a question, a line that was cut off, or a row of a table."""
    if len(sentence) < 25 or re.search(r"(?:\?|…|\.{3})[\"”’)]*$", sentence):
        return False
    words = re.findall(r"[^\W\d_]{2,}", sentence)
    figures = re.findall(r"\d[\d,.:]*", sentence)
    return len(words) >= 4 and len(figures) * 4 <= len(words) + 8


# ---------------------------------------------------------------- web addresses

_TRACKING = re.compile(r"^(utm_|at_|ns_|cmp|ftag|fbclid|gclid|mc_|ito$|source$|ref$|partner$|traffic_source$|cid$)", re.I)


def canonical_url(url: str) -> str:
    """The same article always gets the same address: no tracking codes, no #fragment."""
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _TRACKING.match(k)]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def host_matches(host: str, domain: str) -> bool:
    """True for the domain itself and its subdomains, but not for look-alikes."""
    return host == domain or host.endswith("." + domain)


def source_id_for(url: str) -> str:
    return "S" + hashlib.sha1(canonical_url(url).encode()).hexdigest()[:10]


# ---------------------------------------------------------------- evidence checks

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_WORD_NUMBERS = {
    word: Decimal(value)
    for value, word in enumerate(
        ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"]
    )
} | {
    "thirty": Decimal(30), "forty": Decimal(40), "fifty": Decimal(50), "sixty": Decimal(60),
    "seventy": Decimal(70), "eighty": Decimal(80), "ninety": Decimal(90), "hundred": Decimal(100),
    "first": Decimal(1), "second": Decimal(2), "third": Decimal(3), "fourth": Decimal(4),
    "fifth": Decimal(5), "sixth": Decimal(6), "seventh": Decimal(7), "eighth": Decimal(8),
    "ninth": Decimal(9), "tenth": Decimal(10),
}  # fmt: skip


def numbers(value: str, include_words: bool = False) -> set[Decimal]:
    """Numbers in a text. '5,00,000' and '500,000' are the same number."""
    found: set[Decimal] = set()
    for match in _NUMBER.findall(value):
        try:
            found.add(Decimal(match.replace(",", "")).normalize())
        except InvalidOperation:
            continue
    if include_words:
        for word in re.findall(r"[a-z]+", value.lower()):
            if word in _WORD_NUMBERS:
                found.add(_WORD_NUMBERS[word].normalize())
    return found


def missing_numbers(claim: str, evidence: str) -> list[str]:
    """Numbers the claim states that the evidence never mentions."""
    known = numbers(evidence, include_words=True)
    return sorted(format(n.normalize(), "f") for n in numbers(claim) if n not in known)


def quotations(value: str) -> list[str]:
    """Passages of three words or more inside double quotation marks."""
    found = re.findall(r"[“\"]([^”\"]+)[”\"]", value)
    return [q.strip() for q in found if len(q.split()) >= 3]


def _plain(value: str) -> str:
    value = value.lower().replace("’", "'").replace("‘", "'")
    return " ".join(re.findall(r"[^\W_]+(?:'[^\W_]+)?", value))


def says(evidence: str, words: str) -> bool:
    """True if the evidence contains these words. Punctuation and tiny differences are ignored."""
    haystack = _plain(evidence)
    parts = [part for part in map(_plain, re.split(r"\.{3}|…", words)) if part]

    def found(needle: str) -> bool:
        if needle in haystack:
            return True
        return len(needle) >= 20 and len(haystack) >= len(needle) and fuzz.partial_ratio(needle, haystack) >= 92

    return bool(parts) and all(found(part) for part in parts)


_POSSIBILITY = re.compile(
    r"\b(could|may|might|would|possible|possibly|potential|potentially|likely|unlikely|if|expected|"
    r"scheduled|due to (?:be|take|start|begin|open|meet|play|face)|set to|plans? to|risk|depends?|unclear)\b",
    re.I,
)


def is_worded_as_possibility(value: str) -> bool:
    return bool(_POSSIBILITY.search(value))


_CAUSE = re.compile(
    r"\b(because|caused|causing|led to|leads to|resulted in|as a result of|triggered|"
    r"due to(?! (?:be|meet|start|begin|open|take|play|face|hold|vote|return|arrive|expire|end|leave|visit|speak|appear|"
    r"launch|publish|release|announce|decide|go|come|run|finish|receive|sign|report)\b)|"
    r"thanks to|driven by|prompted by|owing to|sparked by|fuelled by|fueled by|on the back of)\b",
    re.I,
)


def states_a_cause(value: str) -> bool:
    return bool(_CAUSE.search(value))


_CAUSE_IN_SOURCE = re.compile(
    _CAUSE.pattern + r"|\b(after|amid|following|on (?:hopes|fears|concerns|worries|news)|as (?=\w+ (?:rose|fell|climbed|"
    r"dropped|raised|cut|weighed|hit))|boosted by|lifted by|dragged|weighed on|spurred|blamed|attributed|over (?=\w))\b",
    re.I,
)


def source_offers_a_cause(value: str) -> bool:
    return bool(_CAUSE_IN_SOURCE.search(value))


_ACCUSATION = re.compile(r"\b(alleg(?:e|es|ed|edly|ing|ations?)|accus(?:e|es|ed|ing|ations?))\b", re.I)


def reports_an_accusation(value: str) -> bool:
    return bool(_ACCUSATION.search(value))


_ADVICE = re.compile(
    r"\b(you should|we recommend|investors should|consider (?:buying|selling|investing)|"
    r"(?:buy|sell|hold) (?:now|this|these|the stock|shares)|good time to (?:buy|sell|invest)|"
    r"add to your portfolio|book profits?)\b",
    re.I,
)


def gives_advice(value: str) -> bool:
    return bool(_ADVICE.search(value))


_TIP = re.compile(
    r"\b(stocks? to (?:buy|sell|watch|avoid|bet on)|(?:stock|share|top|new year(?: \d{4})?) picks?|shares? (?:\w+ ){0,6}picks|"
    r"should you (?:buy|sell|invest|exit|hold)|(?:best|smartest) way to (?:use|invest|spend)|where to invest|check targets?|"
    r"buy or sell|multibaggers?)\b",
    re.I,
)


def is_a_tip(headline: str) -> bool:
    """Tells readers what to do with their money, instead of what happened."""
    return gives_advice(headline) or bool(_TIP.search(headline))


_FILLER = re.compile(
    r"\?$|\b(quiz|crossword|horoscope|podcast|newsletter|live blog|live updates|opinion|commentary|explained|round-?up|"
    r"(?:team|photos?|pictures?|goal|player) of the (?:week|day|month|year)|(?:this|the) year in|(?:biggest|best|worst) .*(?:this|of the) year)\b",
    re.I,
)


def is_filler(headline: str) -> bool:
    """Questions, quizzes, columns and lists: nothing that happened that day."""
    return bool(_FILLER.search(headline.strip(" '\"’”")))


# ---------------------------------------------------------------- similarity

_STOP = set(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "but",
        "by",
        "for",
        "from",
        "had",
        "has",
        "have",
        "he",
        "her",
        "his",
        "how",
        "in",
        "into",
        "is",
        "it",
        "its",
        "more",
        "new",
        "no",
        "not",
        "of",
        "on",
        "or",
        "over",
        "said",
        "says",
        "say",
        "she",
        "than",
        "that",
        "the",
        "their",
        "them",
        "they",
        "this",
        "to",
        "up",
        "was",
        "we",
        "were",
        "what",
        "when",
        "which",
        "who",
        "will",
        "with",
        "after",
        "about",
        "against",
        "amid",
        "during",
        "out",
        "off",
        "you",
        "your",
        "live",
        "updates",
        "update",
        "news",
        "report",
        "reports",
    ]
)


def key_terms(value: str) -> list[str]:
    """The meaningful words of a text, with simple endings removed."""
    words = re.findall(r"[^\W_]+", value.lower())
    terms = []
    for word in words:
        if word in _STOP or (len(word) < 3 and not word.isdigit()):
            continue
        for ending in ("ing", "ed", "es", "s"):
            if len(word) > len(ending) + 3 and word.endswith(ending):
                word = word[: -len(ending)]
                break
        terms.append(word)
    return terms


def similarity_matrix(titles: list[str], bodies: list[str]) -> np.ndarray:
    """TF-IDF cosine similarity between items. Title words count three times.

    It adds up word by word. A table of every item against every word would need hundreds of megabytes on a busy day.
    """
    items_with: dict[str, dict[int, float]] = {}
    for item, (title, body) in enumerate(zip(titles, bodies, strict=True)):
        for term, times in Counter(key_terms(title) * 3 + key_terms(body)).items():
            items_with.setdefault(term, {})[item] = math.log1p(times)
    similar = np.zeros((len(titles), len(titles)), dtype=np.float32)
    squares = np.zeros(len(titles))
    for found in items_with.values():
        items = np.fromiter(found.keys(), dtype=int)
        weights = np.fromiter(found.values(), dtype=float) * (math.log((1 + len(titles)) / (1 + len(items))) + 1)
        squares[items] += weights**2
        if len(items) > 1:
            similar[np.ix_(items, items)] += np.outer(weights, weights)
    lengths = np.sqrt(np.where(squares == 0, 1, squares)).astype(np.float32)
    similar /= lengths
    similar /= lengths[:, None]
    np.fill_diagonal(similar, squares > 0)
    return similar


def same_wire_copy(first: str, second: str) -> bool:
    """Two outlets printing the same agency text are not independent."""
    first, second = _plain(first)[:700], _plain(second)[:700]
    if min(len(first), len(second)) < 80:
        return False
    return fuzz.ratio(first, second) >= 88

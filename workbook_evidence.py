"""Verify ranked course rows against the requested facts before the harness publishes them."""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import combinations
import re

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS


WORDS = re.compile(r"[a-z]+|[+-]?\d+(?:[.,]\d+)*", re.I)
NUMBERS = re.compile(r"(?<!\w)[$€£]?[+-]?\d+(?:[.,]\d+)*%?(?!\w)")
NEGATIVE = re.compile(r"\b(?:not|never|without|except|excluding|instead of|rather than)\b|n['’]t\b", re.I)
FUTURE = re.compile(r"\b(?:will|tomorrow|next (?:week|month|quarter|year))\b", re.I)
# These are evidence types used across topics; they never select a source row.
TIME = frozenset("when date year month day".split())
PLACE = frozenset("where place city town country location".split())
STOP = ENGLISH_STOP_WORDS | {"did", "does", "s", "tell", "please"}


def words(text):
    return [w.casefold() for w in WORDS.findall(text)]


def focus(text):
    tokens = set(words(text)[:6])
    if tokens & TIME:
        return "time"
    if tokens & PLACE:
        return "place"
    return None


def ordered_subset(needles, haystack):
    iterator = iter(haystack)
    return all(any(word == wanted for word in iterator) for wanted in needles)


def digits(text):
    return NUMBERS.findall(text)


def anchors(question, title, evidence):
    """Reject changes to named participants, explicit values, polarity or requested slot."""
    qwords, twords = words(question), words(title)
    names = {w.casefold() for w in re.findall(r"\b[A-Z][a-zA-Z]+\b", question + " " + title)
             if w.casefold() not in STOP}
    requested = [w for w in qwords if w in names]
    doc_words = words(title + " " + evidence)
    if not set(requested) <= set(doc_words):
        return False
    shared = set(requested) & set(twords)
    q_names = [w for w in qwords if w in shared]
    t_names = [w for w in twords if w in shared]
    if not ordered_subset(q_names, t_names):
        # Reordered named phrases are safe when they retain their syntactic roles,
        # e.g. moving a location adjunct to the start of the question.
        def role_bindings(seq):
            bindings = []
            role = ""
            for i, token in enumerate(seq):
                if token not in shared:
                    continue
                previous = seq[i - 1] if i else ""
                if previous not in shared:
                    role = previous if previous in {"to", "from", "by", "at", "in", "of", "on", "with"} else ""
                bindings.append((role, token))
            return sorted(bindings)
        if role_bindings(qwords) != role_bindings(twords):
            return False
    # A person and a requested time/place alone cannot identify the event.
    # Check topic words separately so changing the predicate cannot borrow a
    # well-known date from a different question about the same person.
    slot = focus(question)
    if slot:
        topic = set(qwords) - names - STOP - TIME - PLACE
        cited_topic = set(twords) - names - STOP - TIME - PLACE
        if topic and not topic.intersection(doc_words):
            related = any(a[0] == b[0] and SequenceMatcher(None, a, b).ratio() >= 0.4
                          for a in topic for b in cited_topic)
            if not related:
                return False
    if digits(question) and not ordered_subset(digits(question), digits(title) + digits(evidence)):
        return False
    if bool(NEGATIVE.search(question)) != bool(NEGATIVE.search(title)):
        return False
    if bool(FUTURE.search(question)) != bool(FUTURE.search(title)):
        return False
    return slot is None or slot == focus(title)


# A literal quantity carries its unit. Matching digits cannot corroborate
# claims made in different currencies, measures, scales or time intervals.
UNIT_NAMES = {
    "percent": "%", "percentage": "%", "basis point": "bp", "basis points": "bp", "bps": "bp",
    "dollar": "USD", "dollars": "USD", "euro": "EUR", "euros": "EUR",
    "kilogram": "kg", "kilograms": "kg", "pound": "lb", "pounds": "lb",
    "mile": "mi", "miles": "mi", "kilometer": "km", "kilometers": "km",
    "days": "day", "weeks": "week", "months": "month", "years": "year",
}
UNITS = sorted(set(UNIT_NAMES) | set(UNIT_NAMES.values()) | {"million", "billion", "thousand"}, key=len, reverse=True)
QUANTITY_UNIT = re.compile(r"([+-]?\d+(?:[.,]\d+)*)\s*(" + "|".join(map(re.escape, UNITS)) + r")(?!\w)", re.I)


def stated_units(text):
    units = {}
    for number, unit in QUANTITY_UNIT.findall(text):
        unit = unit.casefold()
        units.setdefault(number, set()).add(UNIT_NAMES.get(unit, unit).casefold())
    return units


def same_issue(query, left, right):
    """Nearby results may explain different mechanisms; determine whether they compete."""
    a = set(words(left.title)) - STOP
    b = set(words(right.title)) - STOP
    if a == b or len(a & b) / max(len(a | b), 1) >= 0.6:
        return True
    # Distinct phrasings of the same time or place request still compete.
    slot = focus(query)
    return slot is not None and slot == focus(left.title) == focus(right.title)


def consistent(a, b):
    """Compare operands in order and look for corroborating answer content."""
    left_units, right_units = stated_units(a), stated_units(b)
    if any(left_units[n].isdisjoint(right_units[n]) for n in left_units.keys() & right_units.keys()):
        return False
    left, right = digits(a), digits(b)
    if left and right and not (ordered_subset(left, right) or ordered_subset(right, left)):
        return False
    if bool(NEGATIVE.search(a)) != bool(NEGATIVE.search(b)):
        return False
    a_terms = set(words(a)) - STOP
    b_terms = set(words(b)) - STOP
    if not a_terms or not b_terms:
        return a.casefold().strip() == b.casefold().strip()
    return len(a_terms & b_terms) / min(len(a_terms), len(b_terms)) >= 0.35


@dataclass(frozen=True)
class WorkbookDecision:
    rows: tuple
    status: str
    reason: str
    fallback_rows: tuple = ()
    conflicting_rows: tuple = ()


def assess(question, candidates, catalog):
    """Rerank on evidence coverage, then check the strongest witnesses together."""
    ranked = []
    requested = set(words(question)) - STOP
    slot = focus(question)
    if slot is not None:
        requested = (requested - TIME - PLACE) | {slot}
    for candidate in candidates:
        row = candidate.evidence
        if catalog.get(row.id) != row:
            return WorkbookDecision((), "invalid", "A ranked row failed the workbook source check.")
        if not anchors(question, row.title, row.text):
            continue
        evidence_words = set(words(row.title + " " + row.text))
        if slot is not None:
            evidence_words.add(slot)
        coverage = len(requested & evidence_words) / max(1, len(requested))
        # Preserve the lexical path for exact/near-verbatim questions. A dense
        # similarity score alone cannot override missing anchors or establish support.
        lexical = candidate.lexical_score if candidate.lexical_score is not None else candidate.score
        rank = 0.65 * lexical + 0.35 * coverage if lexical >= 0.24 and coverage >= 0.55 else 0.0
        # MS MARCO is a passage-relevance classifier. Require positive logits
        # on two views (the full Q&A and the source question) before authorizing
        # a paraphrase, independently of the candidate's embedding rank.
        if (candidate.passage_logit is not None and candidate.passage_logit >= 2.0
                and candidate.question_logit >= 0.0):
            rank = max(rank, candidate.score)
        if rank >= 0.54:
            ranked.append((rank, candidate))
    if not ranked:
        return WorkbookDecision((), "unsupported", "No retrieved workbook row supports the requested facts.")
    ranked.sort(key=lambda pair: -pair[0])
    best = ranked[0][0]
    # Near-tied witnesses may disagree even when they use precisely the same question.
    # Test all such answers before passing their IDs to the writer.
    peers = [c.evidence for score, c in ranked if score >= best - 0.035]
    if any(same_issue(question, a, b) and not consistent(a.text, b.text) for a, b in combinations(peers, 2)):
        locations = ", ".join(row.source.rsplit(" · ", 1)[-1] for row in peers)
        return WorkbookDecision((), "ambiguous",
                                f"The retrieved sources do not establish a single answer. Compare {locations}.",
                                conflicting_rows=tuple(peers))
    # A model may choose between additional corroborating rows. Only the closest
    # witnesses are eligible for direct offline rendering or transport fallback.
    # Unrelated near-ties cannot supplement the winning row or establish a
    # conflict. Offline publication uses only corroborating witnesses.
    peers = [row for row in peers if consistent(peers[0].text, row.text)]
    options = [c.evidence for score, c in ranked if score >= best - 0.12
               and consistent(peers[0].text, c.evidence.text)]
    return WorkbookDecision(tuple(options[:4]), "supported",
                            "Ranked workbook evidence covers the requested facts.", tuple(peers[:4]))

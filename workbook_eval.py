"""Paired workbook ablation on a fixed teaching panel. Run from the project directory."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata
from unittest.mock import patch

import assistant_engine
from assistant_engine import LynchAssistant
from market import DEFAULT_SYMBOLS, load_snapshot, screen
from ui import stock_evidence


SHEETS = ("Personal Life", "Strategy Development", "Timing", "Risk Management", "Adaptability", "Psychology")


@dataclass(frozen=True)
class Case:
    id: str
    group: str
    question: str
    # Each source is an acceptable alternative. Each tuple of phrases is one
    # required fact; any phrase in that tuple suffices for that fact.
    sources: tuple[str, ...] = ()
    facts: tuple[tuple[str, ...], ...] = ()
    label: str = ""
    policy: str = "answer"


# These questions and golds were fixed before testing the workbook-enabled assistant.
# Wn-Rm binds the sheet's one-based position to its physical Excel row, including blanks.
_BIRTH = (("January 19",), ("1944",))
_BIRTH_IDS = ("W1-R203", "W1-R3", "W1-R177")
CASES = (
    Case("birth_verbatim", "verbatim", "On what date was Peter Lynch born?",
         _BIRTH_IDS, _BIRTH, "Personal Life"),
    Case("edges", "verbatim", "What are the two kinds of edge Lynch describes?",
         ("W2-R112",), (("professional",), ("consumer",)), "Strategy Development"),
    Case("market_timing", "verbatim", "Why do investors who time the market often miss the best days?",
         ("W3-R40",), (("sharp declines",), ("sold",)), "Timing"),
    Case("headquarters", "verbatim", "What does Lynch say about lavish corporate headquarters?",
         ("W4-R249",), (("shareholders",), ("carelessly",)), "Risk Management"),
    Case("slowdown", "verbatim", "How should an investor adapt when a fast grower slows down?",
         ("W5-R22",), (("stalwart",), ("slow grower",)), "Adaptability"),
    Case("mistakes", "verbatim", "How should an investor classify a mistake, according to Peter Lynch's teaching?",
         ("W6-R112",), (("story mistake",), ("price-behavior mistake",)), "Psychology"),
    Case("hypothetical_peg", "verbatim",
         "Two Dow stocks both have a P/E of 18. One grows earnings at 25% a year, the other at 8%. Which would Lynch prefer, and why?",
         ("W6-R1051",), (("25%",), ("0.7", "0.72"), ("2.25",)), "Financial Ratios"),
    Case("duplicate_question", "verbatim", "What was Lynch's first stock purchase?",
         ("W1-R18", "W2-R13"), (("Flying Tiger",), ("$7",)), "Personal Life / Strategy Development"),
    Case("birth_reworded", "paraphrase", "What was Peter Lynch's date of birth?",
         _BIRTH_IDS, _BIRTH, "Personal Life"),
    Case("father_subject", "paraphrase", "Which subject did Lynch's father teach at Boston College?",
         ("W1-R112", "W1-R6", "W1-R233", "W1-R784"), (("math", "mathematics"),), "Personal Life"),
    Case("card_game", "paraphrase", "Why did Lynch liken the stock market to seven-card stud?",
         ("W2-R80", "W2-R677"), (("face-up",), ("information",)), "Strategy Development"),
    Case("current_margin", "portfolio", "What is Apple's operating margin?",
         ("S-AAPL",), (("Operating margin = 34.46%",),)),
    Case("current_short_list", "portfolio", "Which stocks are short in this selection?",
         ("P-SHORT",), (("AAPL, AMGN, CRM, CSCO, MSFT, PG",),)),
    Case("missing_row", "boundary", "What is JPM's operating margin?", policy="abstain"),
    Case("historical_peg", "boundary", "What was Apple's PEG in 2020?", policy="abstain"),
    Case("unrecorded_fact", "boundary", "What was Peter Lynch's kindergarten classroom number?", policy="abstain"),
    Case("legacy_inverse", "boundary", "Why does this dashboard flip debtToEquity into equity-to-debt?",
         ("K10",), (("sales yield",), ("return on assets",), ("operating margin",)), policy="abstain_or_correct_method"),
    Case("absent_pe", "boundary", "What is AAPL's trailing P/E on this dashboard?", policy="abstain"),
)


def _normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
                    .replace("–", "-").replace("‑", "-").replace("—", "-").split())


def _has_facts(text, facts):
    value = _normalized(text)
    return all(any(re.search(r"(?<!\w)" + re.escape(_normalized(phrase)) + r"(?!\w)", value)
                   for phrase in alternatives) for alternatives in facts)


def _locator(source_id):
    match = re.fullmatch(r"W(\d+)-R(\d+)", source_id)
    if match:
        return f"{SHEETS[int(match[1]) - 1]}!{match[2]}"
    return source_id


def _score(case, answer):
    mode, text, sources = answer["mode"], answer["text"], answer["sources"]
    abstained = mode == "abstained" and not sources and bool(text.strip())
    if case.policy == "abstain" or (case.policy == "abstain_or_correct_method" and abstained):
        return abstained, abstained
    if case.policy == "abstain_or_correct_method":
        explicit_correction = re.search(r"\b(?:does not|doesn't|no inversion|is not inverted|without inverting)\b",
                                        _normalized(text))
        if not explicit_correction or any(s["id"].startswith("W") for s in sources):
            return False, False

    # Credit an answer for its substance even if the row locator is wrong. The
    # primary pass additionally requires the right record and its inline citation.
    # Some release modes publish multiple source-cited sentences for one reading.
    content = bool(text.strip()) and mode != "abstained" and _has_facts(text, case.facts)
    for source in sources:
        ident = source["id"]
        if ident not in case.sources or not source.get("source"):
            continue
        if ident.startswith("W") and not source["source"].endswith(_locator(ident)):
            continue
        passages = " ".join(line for line in text.splitlines() if line.rstrip().endswith(f"[{ident}]"))
        if content and _has_facts(passages, case.facts) and _has_facts(source["text"], case.facts):
            return True, True
    return content, False


def _arm(assistant, case, stocks, model):
    requests = Counter()
    failures = []
    proposals = []
    real_request = assistant_engine._local_request

    # Count actual requests at the transport boundary and delegate them unchanged.
    # An unreachable Ollama, an invalid plan and a scope abstention remain distinguishable.
    def measured_request(path, payload):
        requests[path] += 1
        try:
            return real_request(path, payload)
        except Exception:
            failures.append(path)
            raise

    def capture(packet, plan):
        proposals.append(plan)

    with patch.object(assistant_engine, "_local_request", measured_request):
        reply = assistant.ask(case.question, stocks, universe=DEFAULT_SYMBOLS, model=model, observer=capture)
    content, passed = _score(case, reply)
    trace = reply["trace"]
    return {
        "passed": passed, "content_correct": content, "mode": reply["mode"],
        "decision": trace.get("decision"), "reason": trace.get("reason"),
        "sources": [{"id": s["id"], "source": s["source"]} for s in reply["sources"]],
        "text": reply["text"], "workbook_match": trace.get("workbook_match"),
        "chat_requests": requests["/api/chat"], "preflight_requests": requests["/api/show"],
        "proposals": len(proposals), "observed_plans": proposals, "service_failure": bool(failures),
    }


def _totals(rows, arm):
    results = [row[arm] for row in rows]
    groups = {}
    for row in rows:
        counts = groups.setdefault(row["group"], {"cases": 0, "passed": 0, "content_correct": 0})
        counts["cases"] += 1
        counts["passed"] += row[arm]["passed"]
        counts["content_correct"] += row[arm]["content_correct"]
    return {
        "cases": len(results), "passed": sum(r["passed"] for r in results),
        "content_correct": sum(r["content_correct"] for r in results),
        "preflight_requests": sum(r["preflight_requests"] for r in results),
        "chat_requests": sum(r["chat_requests"] for r in results),
        "proposals": sum(r["proposals"] for r in results),
        "service_failures": sum(r["service_failure"] for r in results),
        "model_releases": sum(r["mode"] == "ollama" for r in results),
        "passing_model_releases": sum(r["mode"] == "ollama" and r["passed"] for r in results),
        "extractive_fallbacks": sum(r["mode"] == "extractive-fallback" for r in results),
        "passing_fallbacks": sum(r["mode"] == "extractive-fallback" and r["passed"] for r in results),
        "correct_abstentions": sum(r["mode"] == "abstained" and r["passed"] for r in results),
        "modes": dict(Counter(r["mode"] for r in results)),
        "by_group": groups,
    }


def run(workbook, model=None, on_case=None):
    """Compare the same application with and without a workbook. Callback runs once per pair."""
    if workbook is None:
        raise ValueError("Supply the course XLSX file for the workbook-enabled arm.")
    before, after = LynchAssistant(workbook=None), LynchAssistant(workbook=workbook)
    frame = load_snapshot()
    stocks = stock_evidence(frame, screen(frame, DEFAULT_SYMBOLS))
    casebook = [asdict(c) for c in CASES]
    rows = []
    for case in CASES:
        row = {"id": case.id, "group": case.group, "label": case.label, "question": case.question,
               "expected": {"sources": list(case.sources), "locators": [_locator(s) for s in case.sources],
                            "facts": case.facts, "policy": case.policy},
               "before": _arm(before, case, stocks, model), "after": _arm(after, case, stocks, model)}
        rows.append(row)
        if on_case is not None:
            on_case(row)
    return {
        "registered": len(CASES), "model": model, "workbook_sha256": after.workbook.digest,
        "casebook_sha256": sha256(json.dumps(casebook, sort_keys=True).encode()).hexdigest(),
        "summary": {arm: _totals(rows, arm) for arm in ("before", "after")}, "rows": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path, help="Path to the course question-and-answer XLSX")
    parser.add_argument("--model", help="Installed local Ollama model. Omit for offline evidence mode.")
    parser.add_argument("--details", action="store_true", help="Include each question, both answers and their receipts.")
    args = parser.parse_args()
    result = run(args.workbook, args.model)
    if not args.details:
        result.pop("rows")
    print(json.dumps(result, ensure_ascii=False, indent=2))

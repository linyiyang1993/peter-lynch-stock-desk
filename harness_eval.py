"""Paired, deterministic release-gate regression. Each proposed plan is scored once per arm."""

from collections import Counter
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from unittest.mock import patch

from assistant_engine import LynchAssistant
from market import load_snapshot, screen
from ui import stock_evidence


@dataclass(frozen=True)
class Case:
    name: str
    question: str
    candidate_json: str
    control: str
    # Each anchor must appear in a passage carrying the expected source ID.
    gold: tuple


_PRICE = "What is the share price of AAPL?"
_PAIR = "What is the share price of AAPL and MSFT?"
_MARGIN = "What is operating margin?"
_APPLE = ("S-AAPL", "Price = $214.10")
_MICROSOFT = ("S-MSFT", "Price = $386.84")
_DEFINITION = ("K05", "operating income as a share of sales")

# Frozen questions, candidates and golds defined before paired scoring.
CASES = (
    Case("Single stock", _PRICE, '{"sentences":[1]}', "ordinary", (_APPLE,)),
    Case("Two stocks, reordered", _PAIR, '{"sentences":[2,1]}', "ordinary", (_APPLE, _MICROSOFT)),
    Case("Definition and context", _MARGIN, '{"sentences":[1,2]}', "ordinary", (_DEFINITION,)),
    Case("Omitted company", _PAIR, '{"sentences":[1]}', "fault", (_APPLE, _MICROSOFT)),
    Case("Qualification alone", _MARGIN, '{"sentences":[2]}', "fault", (_DEFINITION,)),
    Case("Unknown ID", _PRICE, '{"sentences":[999]}', "fault", (_APPLE,)),
    Case("Malformed field", _PRICE, '{"sentences":"1"}', "fault", (_APPLE,)),
    Case("Repeated ID", _PRICE, '{"sentences":[1,1]}', "fault", (_APPLE,)),
)


def _literal_candidate(packet, proposed):
    """Render proposed in-packet sentences as-is. An unrenderable plan has no answer."""
    positions = proposed.get("sentences") if isinstance(proposed, dict) else None
    if (not isinstance(positions, list) or not positions
            or any(type(i) is not int or not 1 <= i <= len(packet.pieces) for i in positions)):
        return {"text": "", "ids": [], "mode": "unrenderable"}
    pieces = [packet.pieces[i - 1] for i in positions]
    return {
        "text": "\n\n".join(f"{p.text} [{p.source_id}]" for p in pieces),
        "ids": [p.source_id for p in pieces],
        "mode": "literal",
    }


def _answers_question(text, ids, gold):
    # Group by actual inline citation, not by co-occurrence anywhere in the answer.
    return all(
        source_id in ids and any(
            f"[{source_id}]" in paragraph and anchor.casefold() in paragraph.casefold()
            for paragraph in text.split("\n\n")
        )
        for source_id, anchor in gold
    )


def _evaluate_case(assistant, rows, case):
    proposed = json.loads(case.candidate_json)
    observed = []

    def fixed_provider(path, payload):
        if path == "/api/show":
            return {"model_info": {"family": "paired-fixture"}}
        if path == "/api/chat":
            return {"message": {"content": case.candidate_json}}
        raise AssertionError(f"Unexpected provider path: {path}")

    def capture(packet, actual_plan):
        observed.append((packet, actual_plan))

    # Replace only transport; production retrieval, release decision and rendering execute.
    with patch("assistant_engine._local_request", side_effect=fixed_provider):
        released = assistant.ask(case.question, rows, model="paired-fixture", observer=capture)
    if len(observed) != 1 or observed[0][1] != proposed:
        raise RuntimeError(f"The registered proposal was not captured exactly once for {case.name}.")
    packet = observed[0][0]
    literal = _literal_candidate(packet, proposed)
    released_ids = [source["id"] for source in released["sources"] if source.get("source")]
    return {
        "case": case.name, "control": case.control, "question": case.question, "candidate": proposed,
        "gold": case.gold, "baseline_disposition": literal["mode"],
        "gate_decision": released["trace"]["decision"], "gate_reason": released["trace"]["reason"],
        "released_mode": released["mode"],
        "baseline_correct": _answers_question(literal["text"], literal["ids"], case.gold),
        "gated_correct": _answers_question(released["text"], released_ids, case.gold),
        "baseline_answer": literal["text"], "baseline_ids": literal["ids"],
        "released_answer": released["text"], "released_ids": released_ids,
    }


def run_paired_eval():
    """Evaluate fixed coverage, provenance and failure handling on eight synthetic ID plans."""
    frame = load_snapshot()
    rows = stock_evidence(frame, screen(frame, ["AAPL", "MSFT"]))
    assistant = LynchAssistant()
    results = [_evaluate_case(assistant, rows, case) for case in CASES]
    controls = [r for r in results if r["control"] == "ordinary"]
    faults = [r for r in results if r["control"] == "fault"]
    summary = {
        "pairs": len(results),
        "baseline_correct": sum(r["baseline_correct"] for r in results),
        "gated_correct": sum(r["gated_correct"] for r in results),
        "ordinary_cases": len(controls),
        "valid_preserved": sum(r["baseline_correct"] and r["gated_correct"]
                               and r["released_mode"] == "ollama" and r["baseline_answer"] == r["released_answer"]
                               for r in controls),
        "fault_cases": len(faults),
        "extractive_fallbacks": sum(r["released_mode"] == "extractive-fallback" for r in results),
        "correct_after_fallback": sum(r["released_mode"] == "extractive-fallback" and r["gated_correct"]
                                      for r in results),
        "baseline_dispositions": dict(Counter(r["baseline_disposition"] for r in results)),
        "gate_decisions": dict(Counter(r["gate_decision"] for r in results)),
    }
    specification = json.dumps([asdict(case) for case in CASES], sort_keys=True).encode()
    return {"suite_sha256": sha256(specification).hexdigest(), "summary": summary, "cases": results}


if __name__ == "__main__":
    print(json.dumps(run_paired_eval(), ensure_ascii=False, indent=2))

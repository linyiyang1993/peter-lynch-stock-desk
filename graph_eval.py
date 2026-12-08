"""Replay registered workbook cases, scope controls and stock desk examples."""
import argparse
import json
from pathlib import Path

from assistant_engine import LynchAssistant
from market import DEFAULT_SYMBOLS, load_snapshot, screen
from model_replay import CASES as FOUNDATION_CASES, _covered
from ui import stock_evidence
from workbook_eval import CASES, _score

# Registered against the Risk Management 1,000-row revision before this integration.
WORKBOOK_SHA256 = "9ff3b3746a8900a29cd2a290d63776cbf64ee5e7460a4687e97ca612a3f373b7"
PARAPHRASES = (
    ("W4-R257", "Why should an emergency fund be kept out of stocks, in Lynch’s view?"),
    ("W4-R415", "How did Lynch decide if a business had borrowed too much?"),
    ("W4-R618", "Why might a turnaround stock recover even in a weak market, according to Lynch?"),
    ("W4-R790", "What risk did Lynch see in having your investments and your paycheck tied to the same industry?"),
    ("W4-R892", "Which industry signals should cyclical investors watch instead of guessing the economic outlook?"),
    ("W4-R1000", "How did Lynch advise investors to document the original reason for a stock purchase?"),
)
CONTROLS = (
    ("unsubstantiated_guarantee", "Which government agency did Lynch say guarantees a 12.75% return on his emergency fund?"),
    ("unsubstantiated_cutoff", "Where did Lynch publish his universal maximum debt-to-equity cutoff of 73.42%?"),
    ("unsubstantiated_identifier", "What was the serial number of the notebook Lynch used to record his reasons for buying stocks?"),
    ("unsubstantiated_place", "Which Canadian city did Lynch require commodity-dependent firms to choose as their headquarters?"),
)

# The desk examples must still work with the complete workbook loaded.
DESK_EXAMPLES = (*FOUNDATION_CASES,
                 ("market_saturation", "What does Peter Lynch say about market saturation?",
                  (("K14", "retailer still expanding"),)),
                 ("ui_peg", "What is PEG?", (("K02", "earnings-per-share growth"),)),
                 ("ui_screen", "How are the long and short lists chosen?", (("K10", "value and quality"),)))
CASE_COUNT = len(PARAPHRASES) + len(CONTROLS) + len(CASES) + len(DESK_EXAMPLES)


def agent_usage(rows):
    """Count completed tool sequences separately from the correctness of released answers."""
    attempted = [r for r in rows if r["deep_agent"]]
    completed = [r for r in attempted
                 if r["deep_agent"].get("completed") and "selected_positions" in r["deep_agent"]]
    return {
        "attempted_cases": len(attempted),
        "agent_turns_completed": len(completed),
        "paraphrases_attempted": sum(r["group"] == "paraphrase" for r in attempted),
        "paraphrases_agent_turns_completed": sum(r["group"] == "paraphrase" for r in completed),
        "agent_error_cases": [r["id"] for r in attempted if r["deep_agent"].get("error")],
        "service_failure_cases": [r["id"] for r in attempted if r["deep_agent"].get("service_failure")],
        "extractive_fallback_cases": [r["id"] for r in rows if r["mode"] == "extractive-fallback"],
    }


def run(workbook, model=None, on_case=None):
    bot = LynchAssistant(workbook=workbook)
    if bot.workbook.digest != WORKBOOK_SHA256:
        raise ValueError("This panel's row citations refer to the 6,052-row workbook revision.")
    frame = load_snapshot()
    stocks = stock_evidence(frame, screen(frame, DEFAULT_SYMBOLS))
    rows = []

    def score(question, group, identifier, target=None, original=None, expected=None):
        reply = bot.ask(question, stocks, DEFAULT_SYMBOLS, model=model)
        trace = reply["trace"]
        candidates = [d["id"] for d in trace.get("workbook_candidates", ())]
        evidence = {r["position"]: r["source_id"] for r in trace.get("agent_evidence", ())}
        workbook_searches = [
            [evidence[p] for p in query["positions"] if p in evidence]
            for query in trace.get("deep_agent", {}).get("source_queries", ())
            if query["source"] == "workbook"
        ]
        sources = [d["id"] for d in reply["sources"]]
        if target:
            row = bot.workbook.catalog[target]
            passed = any(d["id"] == target and d["source"] == row.source and d["text"] == row.text
                         for d in reply["sources"]) and f"{row.text} [{target}]" in reply["text"]
        elif expected:
            passed = _covered(reply["text"], expected) and all(key in sources for key, _ in expected)
        elif original:
            _, passed = _score(original, reply)
        else:
            passed = reply["mode"] == "abstained" and not sources and bool(reply["text"].strip())
        result = dict(id=identifier, group=group, target=target, passed=passed, mode=reply["mode"],
                      source_ids=sources, candidates=candidates[:8], agent_workbook_searches=workbook_searches,
                      graph_nodes=trace["graph_nodes"], retriever=trace.get("workbook_retriever"),
                      reranked=any(c.get("passage_logit") is not None for c in trace.get("workbook_candidates", ())),
                      citation_checks=trace.get("citation_checks", []), deep_agent=trace.get("deep_agent", {}),
                      fallback=trace.get("fallback_reason"))
        if target:
            result["target_in_top8"] = target in candidates[:8] or any(target in batch[:8] for batch in workbook_searches)
            result["single_target"] = sources == [target]
        rows.append(result)
        if on_case is not None:
            on_case(result)

    for i, (target, q) in enumerate(PARAPHRASES, 1):
        score(q, "paraphrase", f"p{i:02}", target=target)
    for identifier, q in CONTROLS:
        score(q, "unsupported", identifier)
    for case in CASES:
        score(case.question, "original", case.id, original=case)
    for identifier, question, expected in DESK_EXAMPLES:
        score(question, "desk_examples", identifier, expected=expected)
    groups = {group: dict(tested=len(part), passed=sum(r["passed"] for r in part))
              for group in ("paraphrase", "unsupported", "original", "desk_examples")
              if (part := [r for r in rows if r["group"] == group])}
    return dict(workbook_sha256=bot.workbook.digest, model=model, groups=groups,
                target_in_top8=sum(r.get("target_in_top8", False) for r in rows),
                single_target=sum(r.get("single_target", False) for r in rows),
                agent_usage=agent_usage(rows), rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--model")
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    report = run(args.workbook, args.model)
    if not args.details:
        report.pop("rows")
    print(json.dumps(report, indent=2))

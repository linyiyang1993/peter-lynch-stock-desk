"""Paired local-model check of final evidence publication on the teaching snapshot.

Both arms get the very same generated ID plan and packet. The comparison arm
renders only the model's selections. This diagnostic is never a UI entry point.
"""
from hashlib import sha256
import json
from assistant_engine import LynchAssistant
from market import DEFAULT_SYMBOLS, load_snapshot, screen
from ui import stock_evidence


# Expected display facts independently transcribed from the course output;
# each (source ID, phrase) must appear together in a cited sentence.
CASES = (
    ("margin", "What is Apple's operating margin?",
     (("S-AAPL", "Operating margin = 34.46%"),)),
    ("comparison", "Compare operating margins for Apple and Microsoft.",
     (("S-AAPL", "Operating margin = 34.46%"), ("S-MSFT", "Operating margin = 45.46%"))),
    ("negative", "What revenue growth did Nike report?",
     (("S-NKE", "Revenue growth = -7.70%"),)),
    ("two_metrics", "Give Apple's debt to equity and return on assets.",
     (("S-AAPL", "Debt / equity = 145.00%"), ("S-AAPL", "Return on assets = 22.52%"))),
    ("shorts", "Which stocks are short in this selection?",
     (("P-SHORT", "AAPL, AMGN, CRM, CSCO, MSFT, PG"),)),
    ("peg", "What does PEG compare?",
     (("K02", "price-to-earnings multiple"), ("K02", "earnings-per-share growth"))),
    ("sales_yield", "What is the definition of sales yield?",
     (("K04", "revenue per share by the share price"),)),
    ("profitability", "How is operating margin defined?",
     (("K05", "operating income as a share of sales"),)),
)


def _bare_text(pieces, plan):
    if not isinstance(plan, dict) or not isinstance(plan.get("sentences"), list):
        return ""
    lines = []
    for i in plan["sentences"]:
        if type(i) is int and 1 <= i <= len(pieces):
            source_id, sentence = pieces[i - 1]
            lines.append(f"{sentence} [{source_id}]")
    return "\n\n".join(lines)


def _covered(text, expected):
    lines = text.casefold().splitlines()
    return all(any(phrase.casefold() in line and f"[{source_id}]".casefold() in line
                   for line in lines) for source_id, phrase in expected)


def run(model="qwen2.5:0.5b", on_case=None):
    """Invoke the local agent for each case. Call on_case(row) after each result."""
    frame = load_snapshot()
    stocks = stock_evidence(frame, screen(frame, DEFAULT_SYMBOLS))
    bot = LynchAssistant()
    results = []
    for key, question, expected in CASES:
        captured = {}
        def capture(packet, plan):
            captured["plan"] = plan
            captured["pieces"] = list(packet.pieces)
        answer = bot.ask(question, stock_evidence=stocks, universe=DEFAULT_SYMBOLS,
                         model=model, observer=capture)
        paired = "plan" in captured
        bare = _bare_text(captured["pieces"], captured["plan"]) if paired else ""
        row = {"id": key, "question": question, "expected": expected, "paired": paired,
               "plan": captured.get("plan"), "pieces": captured.get("pieces"),
               "bare_text": bare, "answer": answer, "bare_correct": paired and _covered(bare, expected),
               "harness_correct": paired and _covered(answer["text"], expected)}
        results.append(row)
        if on_case:
            on_case(row)
    return {"model": model, "registered": len(CASES), "paired": sum(r["paired"] for r in results),
            "casebook_sha256": sha256(json.dumps(CASES).encode()).hexdigest(),
            "bare_correct": sum(r["bare_correct"] for r in results),
            "harness_correct": sum(r["harness_correct"] for r in results),
            "service_failures": [r["id"] for r in results if r["answer"]["trace"].get("deep_agent", {}).get("service_failure")],
            "results": results}

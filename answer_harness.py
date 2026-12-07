"""Single publication gate for portfolio-scoped, citation-bound answers."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
from hashlib import sha256
from http.client import HTTPException
import json
import re
from typing import NamedTuple

COMPANIES = {
    "AAPL": "Apple", "AMGN": "Amgen", "AMZN": "Amazon", "AXP": "American Express",
    "BA": "Boeing", "CAT": "Caterpillar", "CRM": "Salesforce", "CSCO": "Cisco",
    "CVX": "Chevron", "DIS": "Disney", "GS": "Goldman Sachs", "HD": "Home Depot",
    "HON": "Honeywell", "IBM": "International Business Machines", "JNJ": "Johnson & Johnson",
    "JPM": "JPMorgan", "KO": "Coca Cola", "MCD": "McDonald's", "MMM": "3M",
    "MRK": "Merck", "MSFT": "Microsoft", "NKE": "Nike", "NVDA": "Nvidia",
    "PG": "Procter & Gamble", "SHW": "Sherwin Williams", "TRV": "Travelers",
    "UNH": "UnitedHealth", "V": "Visa", "VZ": "Verizon", "WMT": "Walmart",
}
ACRONYMS = set("I CAN COULD WOULD SHOULD WHICH SHOW LIST WHO DOES WAS WERE TELL ABOUT MY ITS MYSELF HOW WHY WHAT WHEN DO I A AN AND ARE AS AT BY DO FOR HOW IN IS IT OF ON OR THE TO VS WHAT WHY WITH EPS P PE PEG PS D E S ROA ROE ROIC FCF GARP USD ETF EBITDA CEO SEC GDP US DJIA K FY Q YOY TTM EV EBIT DA AI API".split())
FIELDS = {
    "operating margin": ("operating margins",), "gross margin": ("gross margins",),
    "profit margin": ("net margin", "net profit margin", "profit margins"),
    "return on assets": ("roa",), "return on equity": ("roe",),
    "debt equity": ("debt to equity", "d e", "leverage"),
    "revenue growth": ("sales growth",), "earnings growth": ("profit growth",),
    "price": ("current price", "share price"), "free cash flow": ("free cashflow", "fcf"),
    "operating cash flow": ("operating cashflow",), "screen": ("signal", "candidate", "candidates", "cluster label", "long", "short", "neutral", "unrated", "rating", "excluded"),
    "reason": ("exclusion", "missing", "not scored"), "value score": ("value",), "quality score": ("quality",),
}

# Reserve common metrics even when the uploaded row does not supply them.
# This keeps a request for two measures from silently returning only one.
FIELDS.update({
    "peg": ("peg ratio", "price earnings to growth"),
    "p/e": ("p e", "pe ratio", "price to earnings"),
    "p/s": ("p s", "price to sales"), "p/b": ("p b", "price to book"),
    "eps": ("earnings per share",), "dividend yield": ("dividend yield",),
    "sales yield": (), "current ratio": (), "quick ratio": (), "revenue per share": (),
    "total revenue": (), "total cash": (), "total debt": (), "gross profit": (),
    "ebitda margin": (), "ebitda": (),
})



def normal(text):
    split = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(text))
    return " ".join(re.findall(r"[a-z0-9]+", split.lower()))


def contains(phrase, text):
    return f" {phrase} " in f" {text} "


# Strip the question's presentation language. Names, subject matter, numbers
# and transaction terms must still be covered by a source of the right kind.
QUESTION_WORDS = frozenset("""
    a an and are as at by can could did do does for from has have how i in into is it its me my of on or
    our that the their them these this to was were what which who why with would should s
    about according affect affects assess assesses assessment approach approaches apply applies calculate calculated
    called choose chosen compare compares comparison defined define definition describe did discuss
    evaluate evaluated explain explained get give interpret judge list lists mean means measure measured
    name named please present print report reported reports say says said see share show shows stated
    tell think thinks understand use used uses view views using with within work works
    business businesses companies company firm firms financial fundamentals method metric metrics
    portfolio profile question ratio ratios screen selected selection snapshot stock stocks summary
    summarize table ticker tickers value values
""".split())


def subject_terms(text):
    words = normal(text).replace("peter lynch", "lynch").split()
    return {word[:-1] if len(word) > 4 and word.endswith("s") else word
            for word in words if word not in QUESTION_WORDS}


def record(identifier, title, text, source):
    return {"id": identifier, "title": title, "text": text, "source": source}


def canonical(label):
    label = normal(label)
    for name, aliases in FIELDS.items():
        if label in (name, *aliases):
            return name
    return label


PERCENT_FIELDS = {"operating margin", "gross margin", "profit margin", "ebitda margin",
                  "return on assets", "return on equity", "debt equity", "revenue growth", "earnings growth"}
USD_FIELDS = {"price", "revenue per share", "free cash flow", "operating cash flow", "total debt",
              "total cash", "total revenue", "gross profit", "ebitda"}
NUMBER = r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"


def check_display_unit(key, value):
    # Display strings come from the same UI formatter as the visible dashboard.
    patterns = ((PERCENT_FIELDS, NUMBER + r"\s*%"),
                (USD_FIELDS, r"(?:\$\s*|USD\s+)" + NUMBER),
                ({"sales yield", "current ratio", "quick ratio"}, NUMBER + r"\s*[×x]"),
                ({"value score", "quality score", "cluster rank"}, NUMBER))
    for fields, pattern in patterns:
        if key in fields and not re.fullmatch(pattern, str(value).strip(), re.I):
            raise ValueError(f"Missing or incompatible unit for {key}.")


def stock_facts(symbol, row, question):
    by_name = {}
    for label, value in row.items():
        key = canonical(label)
        if key in by_name and by_name[key][1] != value:
            raise ValueError(f"Ambiguous values for {key} in the {symbol} snapshot.")
        by_name[key] = (label, value)
    source = str(by_name.pop("source", ("", "Selected portfolio table"))[1])
    date = str(by_name.pop("as of", ("", "date unavailable"))[1])
    labels = [(normal(alias), key) for key in (set(FIELDS) | set(by_name))
              for alias in (key, *FIELDS.get(key, ()))]
    # Match longer metric phrases first, e.g. "price to earnings" before "price".
    remainder = f" {question} "
    fields = []
    for alias, key in sorted(labels, key=lambda pair: (-len(pair[0]), pair)):
        token = f" {alias} "
        if token in remainder:
            fields.append(key)
            remainder = remainder.replace(token, " | ")
    missing = [key for key in fields if key not in by_name]
    if missing:
        raise ValueError("No reported " + ", ".join(missing) + f" for {symbol} in this snapshot.")
    if "screen" in fields and "reason" in by_name:
        fields.append("reason")
        if contains("why", question):
            fields.extend(key for key in ("cluster rank", "value score", "quality score") if key in by_name)
    if not fields and (question in (normal(symbol), normal(COMPANIES.get(symbol, "")))
                       or re.search(r"\b(overview|summary|summarize|fundamentals|profile)\b", question)):
        fields = [f for f in ("sales yield", "return on assets", "operating margin", "screen", "reason") if f in by_name]
    if not fields:
        return None
    parts = []
    for key in dict.fromkeys(fields):
        label, value = by_name[key]
        if value is None or not str(value).strip():
            if key == "reason":
                continue
            raise ValueError(f"Missing {label} for {symbol}.")
        check_display_unit(key, value)
        parts.append(f"{label} = {value}")
    return record(f"S-{symbol}", f"{symbol} · selected snapshot", f"{symbol} ({date}): " + ", ".join(parts) + ".", source)



def symbols_in(question, universe):
    """Match a full exchange symbol or company alias, including share classes."""
    q = normal(question)
    tokens = re.findall(r"(?<![\w/])\$?[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*(?![\w/])", question)
    symbols, unknown = set(), set()
    for raw in tokens:
        symbol = raw.lstrip("$").upper()
        if symbol in universe:
            # A user may have added an ordinary word as a ticker, e.g. ON.
            if raw.startswith("$") or raw.isupper() or symbol not in ACRONYMS:
                symbols.add(symbol)
        elif symbol not in ACRONYMS and re.fullmatch(r"[A-Z]{1,6}(?:[.-][A-Z0-9]{1,4})?", symbol):
            qualified = raw.startswith("$") or "." in raw or "-" in raw
            single = raw == question.strip()
            if qualified and (raw.isupper() or raw.startswith("$") or "." in raw):
                unknown.add(symbol)
            elif raw.isupper() and (single or not question.isupper()
                                    or re.search(r"(?<!\w)" + re.escape(raw) + r"['’]S\b", question)):
                unknown.add(symbol)
    symbols.update(s for s in universe if s in COMPANIES and contains(normal(COMPANIES[s]), q))
    return sorted(symbols), sorted(unknown)


def workbook_is_desk_question(question, symbols):
    """The active run owns dashboard claims, selected-company facts and live quotes."""
    if re.search(r"\b(dashboard|this desk|this screen|this selection|our portfolio|my portfolio|"
                 r"selected stocks|selected portfolio|current portfolio)\b", question):
        return True
    if re.search(r"\b(today|latest|live|right now)\b", question) and re.search(
            r"\b(price|quote|margin|return|ratio|field|value)\b", question):
        return True
    # Historical company illustrations may be explicitly anchored to an investor.
    if symbols and "lynch" not in question and re.search(
            r"\b(price|quote|margin|ratio|yield|revenue|roe|roa|screen|long|short)\b", question):
        return True
    return False


@dataclass(frozen=True)
class Evidence:
    id: str
    title: str
    text: str
    source: str

    @classmethod
    def from_record(cls, raw):
        fields = [raw[k] for k in ("id", "title", "text", "source")]
        if not all(isinstance(value, str) and value.strip() for value in fields):
            raise ValueError("An evidence record is missing its ID, title, text or source")
        return cls(*fields)


class Piece(NamedTuple):
    source_id: str
    text: str


@dataclass(frozen=True)
class EvidencePacket:
    records: tuple
    pieces: tuple
    required_positions: tuple

    @classmethod
    def from_records(cls, records, required_ids=()):
        """Freeze approved records into one-based model choices and answer obligations."""
        docs = tuple(row if isinstance(row, Evidence) else Evidence.from_record(row) for row in records)
        ids = {doc.id for doc in docs}
        requested = set(required_ids)
        if not docs or len(ids) != len(docs) or not requested <= ids:
            raise ValueError("Evidence IDs are empty, duplicate or missing")
        pieces, required = [], []
        first_concept = True
        for doc in docs:
            opening = len(pieces) + 1
            if doc.id.startswith("K"):
                sentences = re.split(r"(?<=[.!?])\s+", doc.text)
                if first_concept or doc.id in requested:
                    required.append(opening)
                first_concept = False
            else:
                sentences = [doc.text]
                required.append(opening)
            pieces.extend(Piece(doc.id, sentence) for sentence in sentences)
        return cls(docs, tuple(pieces), tuple(required))


class AnswerHarness:
    """Validate tool proposals against the selected snapshot, then authorize publication."""

    def __init__(self, index, workbook=None):
        self.index = index
        self.workbook = workbook
        self.catalog = index.catalog
        self.topics = {n["id"]: (tuple(normal(a) for a in n["aliases"]),
                                 frozenset(normal(" ".join([n["title"], *n["aliases"]])).split()))
                       for n in index.notes}

    def eligible_notes(self, question):
        docs = []
        for row in self.index.search(question)[:2]:
            proposal = Evidence.from_record(row)
            if self.catalog.get(proposal.id) != proposal:
                raise ValueError(f"Unregistered or altered passage {proposal.id}")
            aliases, terms = self.topics[proposal.id]
            q = normal(question)
            shared = set(q.split()) & terms - set("a an and at by for from in is of on the to what with".split())
            if not any(contains(alias, q) for alias in aliases) and len(shared) < 2:
                raise ValueError(f"Passage {proposal.id} is outside the requested topic")
            docs.append(proposal)
        return docs

    def covers_question(self, question, notes, facts, symbols):
        """Scope evidence to the question's subject, not just a matching keyword."""
        requested = subject_terms(question)
        note_terms = {
            doc.id: subject_terms(" ".join([doc.title, doc.text, *self.topics[doc.id][0]]))
            for doc in notes
        }
        if "lynch" in requested:
            # A claim about an investor needs a passage naming that investor AND
            # treating this subject. A table price cannot establish a trade price.
            return any("lynch" in subject_terms(doc.text) and requested <= note_terms[doc.id]
                       for doc in notes)

        available = set().union(*note_terms.values())
        for fact in facts:
            available.update(subject_terms(fact["text"]))
            for name, aliases in FIELDS.items():
                if contains(normal(name), normal(fact["text"])):
                    available.update(subject_terms(" ".join(aliases)))
        for symbol in symbols:
            available.update(subject_terms(symbol + " " + COMPANIES.get(symbol, "")))
        return requested <= available

    @staticmethod
    def validate_plan(packet, plan):
        if not isinstance(plan, dict) or set(plan) != {"sentences"}:
            raise ValueError("The plan must contain only a sentences array")
        chosen = plan["sentences"]
        if not isinstance(chosen, list) or not chosen:
            raise ValueError("Empty or malformed sentence plan")
        if any(type(i) is not int or not 1 <= i <= len(packet.pieces) for i in chosen):
            raise ValueError("Unknown or noninteger sentence ID")
        if len(set(chosen)) != len(chosen):
            raise ValueError("The plan repeats a sentence ID")
        if not set(packet.required_positions) <= set(chosen):
            raise ValueError("The plan omits a required stock fact or concept opening")
        return tuple(chosen)

    def publish(self, packet, plan, mode, trace):
        selected = self.validate_plan(packet, plan)
        pieces = [packet.pieces[i - 1] for i in selected]
        cited = {piece.source_id for piece in pieces}
        trace["published_positions"] = list(selected)
        trace["published_source_ids"] = list(dict.fromkeys(piece.source_id for piece in pieces))
        return {"mode": mode, "text": "\n\n".join(f"{piece.text} [{piece.source_id}]" for piece in pieces),
                "sources": [asdict(doc) for doc in packet.records if doc.id in cited], "trace": trace}

    def answer(self, question, stock_evidence, universe, model, propose, observer=None):
        # Snapshot the user's selection before any retriever, observer or model call.
        rows = {str(k).upper(): dict(v) for k, v in (stock_evidence or {}).items()}
        known = set(rows) | set(COMPANIES) | {str(s).upper() for s in universe}
        question = question.strip()
        q = normal(question)
        symbols, unknown = symbols_in(question, known)
        evidence_hash = sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        trace = {"retriever": "BM25 + phrase matches", "corpus_sha256": self.index.digest,
                 "portfolio_evidence_sha256": evidence_hash, "snapshot_sha256": evidence_hash,
                 "tickers": symbols, "selected_count": len(rows), "retrieved_ids": [], "model": model}

        def abstain(message):
            trace.update(decision="abstained", reason=message)
            return {"mode": "abstained", "text": message, "sources": [], "trace": trace}

        def release(documents):
            try:
                packet = EvidencePacket.from_records(documents)
            except (TypeError, ValueError) as exc:
                return abstain(f"Could not bind an evidence packet. {exc}")
            trace["retrieved_ids"] = [doc.id for doc in packet.records]
            trace["required_positions"] = list(packet.required_positions)
            trace["packet_sha256"] = sha256(json.dumps([asdict(doc) for doc in packet.records],
                                                     sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            offline = {"sentences": list(range(1, len(packet.pieces) + 1))}
            if model:
                try:
                    candidate = propose(model, question, packet)
                    if observer is not None:
                        observer(packet, deepcopy(candidate))
                    trace.update(decision="accepted", reason="Model plan covers the required evidence.")
                    return self.publish(packet, candidate, "ollama", trace)
                except (ValueError, KeyError, TypeError, OSError, HTTPException) as exc:
                    message = f"{type(exc).__name__}: {str(exc) or 'local generation unavailable'}"
                    trace.update(decision="fallback", reason=message, fallback_reason=message)
                    return self.publish(packet, offline, "extractive-fallback", trace)
            trace.update(decision="accepted", reason="Published eligible source evidence.")
            return self.publish(packet, offline, "extractive", trace)

        if self.workbook is not None:
            trace["workbook_sha256"] = self.workbook.digest
            trace["workbook_rows"] = []
            trace["workbook_match"] = "none"
            match = self.workbook.find(question)
            if match:
                trace["workbook_rows"] = [row.id for row in match.records]
                trace["workbook_match"] = match.kind
                if workbook_is_desk_question(q, symbols):
                    trace["workbook_match"] = "desk_scope"
                    # The course sometimes describes a different dashboard.
                    # Continue through the normal snapshot scope/date/metric checks.
                elif match.kind == "ambiguous":
                    trace["retriever"] = "Course workbook question index"
                    locations = ", ".join(row.source.rsplit(" · ", 1)[-1] for row in match.records[:5])
                    return abstain("The matching workbook rows give different answers. Compare " + locations + ".")
                else:
                    # Verify the retrieval result against this immutable workbook before
                    # presenting the answer. A workbook row is one complete cited unit.
                    trace["retriever"] = "Course workbook question index"
                    row = match.records[0]
                    if self.workbook.catalog.get(row.id) != row:
                        return abstain("The retrieved row does not match the loaded workbook.")
                    return release([row])

        if not question:
            return abstain("Enter a question about a selected company or a financial concept.")
        missing = [s for s in symbols if s not in rows] + unknown
        if missing:
            return abstain("The selected portfolio does not include " + ", ".join(missing) + ". Add the ticker and its snapshot to ask about its fundamentals.")
        # An observation date can establish an exact snapshot query. A fiscal
        # reporting period or a year-only request needs different evidence.
        dates = re.findall(r"\b(?:19|20)\d{2}-\d{2}-\d{2}\b", question)
        remaining_time = question
        if dates:
            scope = [rows[s] for s in symbols] if symbols else list(rows.values())
            if not scope or len(set(dates)) != 1 or any(r.get("As of") != dates[0] for r in scope):
                return abstain("The requested observation date does not match the selected snapshot.")
            remaining_time = remaining_time.replace(dates[0], "")
        if re.search(r"\b(today|latest|live|tomorrow|yesterday|next (?:year|quarter|month|week)|forecast|will|predict|backtest|historical returns?|fiscal|quarter|20\d{2}|19\d{2})\b", normal(remaining_time)):
            return abstain("This screen contains one fundamentals snapshot. It cannot establish the requested date, forecast or historical return.")
        facts = []
        if symbols and len({rows[s].get("As of") for s in symbols}) > 1:
            return abstain("The companies have different snapshot observation dates.")
        if symbols:
            for symbol in symbols:
                try:
                    fact = stock_facts(symbol, rows[symbol], q)
                except ValueError as exc:
                    status = rows[symbol].get("Reason", "")
                    return abstain(f"{exc} Snapshot status: {status}." if status else str(exc))
                if not fact:
                    return abstain(f"The selected snapshot has no matching field for this question about {symbol}. Ask for a displayed ratio or its screen label.")
                facts.append(fact)
        elif re.search(r"\b(long|short|neutral|unrated)\b", q) and re.search(r"\b(which|list|show|name|who)\b", q) and not re.search(r"\b(how|why|mean|chosen|formed)\b", q):
            if not rows:
                return abstain("Select stocks to see the current candidate lists.")
            for label in ("long", "short", "neutral", "unrated"):
                if contains(label, q):
                    members = [s for s, row in rows.items() if any(canonical(k) == "screen" and contains(label, normal(v)) for k, v in row.items())]
                    facts.append(record("P-" + label.upper(), label.title() + " group",
                                        f"{label.title()} in this selection: " + (", ".join(sorted(members)) or "none") + ".",
                                        "Current selection · market.screen output"))
        elif re.search(r"\b(highest|lowest|largest|smallest|best|worst|which company|which stock)\b", q):
            return abstain("Use the portfolio table to compare this metric, or name the tickers to see their reported values.")
        try:
            notes = self.eligible_notes(question)
        except (KeyError, TypeError, ValueError) as exc:
            return abstain(f"Retrieved evidence failed its source check. {exc}")
        if not facts and not notes:
            return abstain("I found no supporting passage. Ask about a displayed ratio, a selected ticker or Peter Lynch's approach.")
        if not self.covers_question(remaining_time, notes, facts, symbols):
            trace["scope_gap"] = "unsupported_subject_or_attribution"
            return abstain("The available passages and snapshot do not document that specific claim. "
                           "I need a source that covers the requested subject and attribution.")
        return release([*facts, *notes])

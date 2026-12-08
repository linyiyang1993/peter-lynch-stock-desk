"""Portfolio, reading and workbook evidence used by the stock desk tools."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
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
    words = normal(text).split()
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


def observation_date(row):
    values = {str(value).strip() for key, value in row.items() if canonical(key) == "as of"}
    return next(iter(values)) if len(values) == 1 else None


def stock_facts(symbol, row, question):
    by_name = {}
    for label, value in row.items():
        key = canonical(label)
        if key in by_name and by_name[key][1] != value:
            raise ValueError(f"Ambiguous values for {key} in the {symbol} snapshot.")
        by_name[key] = (label, value)
    source = str(by_name.pop("source", ("", "User-supplied portfolio row (source unspecified)"))[1])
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


def group_request(q):
    return (re.search(r"\b(long|short|neutral|unrated)\b", q)
            and re.search(r"\b(which|list|show|name|who)\b", q)
            and not re.search(r"\b(how|why|mean|chosen|formed)\b", q))


# Screen labels like "long" and "short" also occur in ordinary verb phrases.
_MARKET_METRICS = {re.escape(normal(label)) for key, aliases in FIELDS.items()
                   if key not in {"screen", "reason", "quality score", "value score"}
                   for label in (key, *aliases)}
_MARKET_NOUN = (r"(?:(?:stock|share|market|index|trading|financial) )*"
                r"(?:quotes?|prices?|pricing|data|feeds?|ticks?|rates?|yields?|volume|bids?|asks?|"
                + "|".join(sorted(_MARKET_METRICS)) + ")")


def requests_live_market_data(question, symbols):
    """Match real-time language attached to a market observation in the normalized question."""
    # "Current price" is also the snapshot's field label. Only infer a live feed
    # from "current" when the speaker explicitly asks for market data or a quote.
    timing = r"(?:live|real time|current(?= (?:market|quotes?)\b))"
    if not re.search(rf"\b{timing}\b", question):
        return False
    # Remove issuer qualifiers so e.g. "live XYZ share price" and "live share price"
    # have the same noun phrase. A verb elsewhere in a question is not a time qualifier.
    text = question
    for symbol in symbols:
        for issuer in (symbol, COMPANIES.get(symbol)):
            if issuer:
                text = re.sub(r"\b" + re.escape(normal(issuer)) + r"\b(?: s\b)?", " ", text)
    text = " ".join(text.split())
    if not re.search(rf"\b(?:{timing} {_MARKET_NOUN}|{_MARKET_NOUN} (?:(?:is|are|in) )?{timing})\b", text):
        return False
    # A lesson can explain a quotation or describe how someone used one in the past.
    now = re.search(r"\b(now|today|currently|latest)\b", text)
    discussion = (re.fullmatch(rf"what is an? {timing} {_MARKET_NOUN}", text)
                  or re.search(r"^(?:(?:what|how|why|when|where) did\b|define\b)"
                               r"|\b(?:mean|meant|historically)\b", text)
                  or (re.search(r"\b(?:was|were)\b", text)
                      and re.search(r"\b(?:(?:19|20)\d{2}|example|case study|lesson)\b", text)))
    return bool(now or not discussion)


def workbook_is_desk_question(question, symbols, rows):
    """Use current portfolio evidence for active metrics and candidate lists."""
    if re.search(r"\b(dashboard|this desk|this screen|this selection|our portfolio|my portfolio|"
                 r"selected stocks|selected portfolio|current portfolio)\b", question) or group_request(question):
        return True
    field_names = {normal(alias) for key, aliases in FIELDS.items() for alias in (key, *aliases)}
    for symbol in symbols:
        field_names.update(normal(label) for label in rows.get(symbol, ()))
    has_metric = any(contains(field, question) for field in field_names)
    relative_time = re.search(r"\b(today|latest|right now|tomorrow)\b", question)
    if relative_time and (has_metric or symbols or re.search(r"\b(quotes?|market data)\b", question)):
        return True
    if not symbols:
        return False
    # A workbook can document an investor's historical transaction. The stock
    # table can document a company's value in the currently loaded snapshot.
    attributed = contains("lynch", question)
    return not attributed and (has_metric or re.search(r"\b(overview|fundamentals|summary|profile)\b", question))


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
        """Number each passage and record the facts required for an answer."""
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
                if not doc.id.startswith("W") or doc.id in requested:
                    required.append(opening)
            pieces.extend(Piece(doc.id, sentence) for sentence in sentences)
        return cls(docs, tuple(pieces), tuple(required))


class DeskSources:
    """Look up records within the selected snapshot and the two local text corpora."""

    def __init__(self, index, workbook=None):
        self.index = index
        self.workbook = workbook
        self.catalog = index.catalog
        self.topics = {n["id"]: tuple(normal(a) for a in n.get("aliases", ())) for n in index.notes}
        named = {}
        for doc in self.catalog.values():
            for full in re.findall(r"\b[A-Z][a-z]+(?: [A-Z][a-z]+)+\b", doc.title + ". " + doc.text):
                full = normal(full)
                named.setdefault(full.split()[-1], set()).add(full)
        self.full_names = {next(iter(forms)): last for last, forms in named.items() if len(forms) == 1}

    def resolved_names(self, text):
        text = normal(text)
        for full, last in self.full_names.items():
            text = re.sub(r"\b" + re.escape(full) + r"\b", last, text)
        return text

    @staticmethod
    def without_symbols(question, symbols):
        q = normal(question)
        for ticker in symbols:
            for entity in (ticker, COMPANIES.get(ticker)):
                if entity:
                    q = re.sub(r"\b" + re.escape(normal(entity)) + r"\b", " ", q)
        return q

    @staticmethod
    def fact_fields(fact):
        if fact["id"].startswith("P-"):
            return {"screen"}
        labels = re.findall(r"(?:^|, )([^=,]+?) = ", fact["text"].partition(": ")[2])
        return {canonical(label) for label in labels}

    @staticmethod
    def supports_terms(requested, supplied):
        # Allow regular English verb inflections while keeping distinct names,
        # dates, quantities and negation markers as evidence obligations.
        def inflections(word):
            if len(word) < 4 or not word.isalpha():
                return {word}
            return {word, word + "ed", word + "d", word + "ing", word.removesuffix("e") + "ing"}
        available = set().union(*(inflections(w) for w in supplied))
        return all(available.intersection(inflections(w)) for w in requested)

    def eligible_notes(self, question, symbols=(), facts=()):
        """Select a verified passage that addresses the question on its own."""
        proposals = []
        for row in self.index.search(question):
            proposal = Evidence.from_record(row)
            if self.catalog.get(proposal.id) != proposal:
                raise ValueError(f"Unregistered or altered passage {proposal.id}")
            proposals.append(proposal)

        # Full names and surnames are interchangeable only when the corpus
        # identifies a unique full name. Names in metadata cannot establish
        # who made a particular claim.
        q = self.resolved_names(self.without_symbols(question, symbols))
        names = {last for last in self.full_names.values() if contains(last, q)}
        # Also preserve attribution to a person named only in the question,
        # e.g. a source tag cannot turn a glossary definition into their view.
        attribution = re.search(r"\baccording to (.+?)(?:,|\b(?:what|which|why|how|who|when|where)\b|$)",
                                question, re.I)
        if attribution:
            names.update(subject_terms(self.resolved_names(attribution.group(1))))
        requested = subject_terms(q)
        time_slot = re.match(r"(?:when|(?:in |on )?(?:what|which) (?:year|date))\b", q)
        place_slot = re.match(r"(?:where|(?:in |at )?(?:what|which) (?:city|country|place|location))\b", q)
        if time_slot or place_slot:
            requested -= subject_terms((time_slot or place_slot).group())
        if not requested:
            return []

        # An accompanying glossary passage must define a field the snapshot
        # actually supplies. A mention of share price inside a P/E formula,
        # for instance, is insufficient for a question about the quoted price.
        snapshot_fields = set().union(*(self.fact_fields(f) for f in facts))
        for proposal in proposals:
            aliases = self.topics[proposal.id]
            body = subject_terms(self.resolved_names(proposal.title + " " + proposal.text))
            if not names <= body:
                continue
            if facts and not snapshot_fields.intersection(canonical(label) for label in (proposal.title, *aliases)):
                continue
            supported = body | subject_terms(" ".join(aliases))
            if not self.supports_terms(requested, supported):
                continue

            # In passages about several named parties the attribution and
            # substantive terms must occur together. A person's name in one
            # sentence does not make them the source of another speaker's view.
            others = body.intersection(self.full_names.values()) - names
            if (names and others) or time_slot or place_slot:
                witnesses = re.split(r"(?<=[.!?])\s+", proposal.text)
                for sentence in witnesses:
                    witnessed = subject_terms(self.resolved_names(sentence))
                    if not self.supports_terms(requested, witnessed):
                        continue
                    if time_slot and not re.search(r"\b(?:[12]\d{3}|January|February|March|April|May|June|"
                                                   r"July|August|September|October|November|December)\b", sentence):
                        continue
                    if place_slot and not re.search(r"\b(?:in|at|near|from) [A-Z][a-z]", sentence):
                        continue
                    return [proposal]
                continue
            return [proposal]
        return []

    def covers_question(self, question, notes, facts, symbols):
        """A note stands alone; each requested company must supply its own fields."""
        if not facts:
            return bool(notes)
        requested = subject_terms(self.without_symbols(question, symbols))
        for fact in facts:
            available = subject_terms(fact["text"])
            for key in self.fact_fields(fact):
                available.update(subject_terms(" ".join((key, *FIELDS.get(key, ())))))
            if not requested <= available:
                return False
        return True


    def intake(self, question, stock_evidence, universe):
        # Capture the portfolio used for this question.
        rows = {str(k).upper(): dict(v) for k, v in (stock_evidence or {}).items()}
        known = set(rows) | set(COMPANIES) | {str(s).upper() for s in universe}
        question = question.strip()
        symbols, unknown = symbols_in(question, known)
        evidence_hash = sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        trace = {"retriever": "Notes BM25 + word and character TF-IDF", "corpus_sha256": self.index.digest,
                 "portfolio_evidence_sha256": evidence_hash, "snapshot_sha256": evidence_hash,
                 "tickers": symbols, "selected_count": len(rows), "retrieved_ids": []}

        return dict(question=question, rows=rows, symbols=symbols, unknown=unknown, trace=trace)

    def retrieve(self, request):
        question, rows = request["question"], request["rows"]
        symbols, unknown, trace = request["symbols"], request["unknown"], request["trace"]
        q = normal(question)
        live_market = requests_live_market_data(q, [*symbols, *unknown])
        if not question:
            return Lookup.insufficient("Enter a question about a selected company or a financial concept.")
        competing_notes = None
        if self.workbook is not None:
            trace.update(workbook_sha256=self.workbook.digest, workbook_rows=[], workbook_match="desk_scope")
            if not live_market and not workbook_is_desk_question(q, [*symbols, *unknown], rows):
                from workbook_evidence import assess, digits
                candidates = self.workbook.search(question)
                decision = assess(question, candidates, self.workbook.catalog)
                trace["workbook_retriever"] = self.workbook.retrieval_backend
                trace["workbook_candidates"] = [
                    {"id": c.evidence.id, "score": round(c.score, 4), "exact": c.exact,
                     "dense": c.dense_score, "passage_logit": c.passage_logit,
                     "question_logit": c.question_logit} for c in candidates]
                trace.update(workbook_match=decision.status, workbook_reason=decision.reason)
                if decision.status == "invalid":
                    return Lookup.insufficient(decision.reason)
                witnesses = decision.conflicting_rows or decision.fallback_rows
                if witnesses:
                    # A similar FAQ may match the speaker but omit the subject, or
                    # may assume a number the user never supplied. Compare such rows
                    # with a note that independently covers the whole question.
                    requested = subject_terms(self.resolved_names(question))
                    values = set(digits(question))
                    explicit = any(
                        set(digits(row.title)) <= values
                        and self.supports_terms(requested, subject_terms(self.resolved_names(row.title + " " + row.text)))
                        # Conflicting answers to narrower questions (for instance,
                        # applications of a ratio) need not conflict on its definition.
                        and (not decision.conflicting_rows or
                             self.supports_terms(subject_terms(self.resolved_names(row.title)), requested))
                        for row in witnesses
                    )
                    if not explicit and not symbols and not unknown:
                        try:
                            competing_notes = self.eligible_notes(question)
                        except (KeyError, TypeError, ValueError) as exc:
                            return Lookup.insufficient(f"Retrieved evidence failed its source check. {exc}")
                    if not competing_notes:
                        if decision.status == "ambiguous":
                            return Lookup.insufficient(decision.reason)
                        trace["retriever"] = self.workbook.retrieval_backend
                        trace["workbook_rows"] = [row.id for row in decision.rows]
                        return Lookup.from_records(decision.rows, workbook_fallback=decision.fallback_rows)
                    trace["source_selection"] = "A reading note covers the full topic and attribution."

        missing = [s for s in symbols if s not in rows] + unknown
        if missing:
            return Lookup.insufficient("The selected portfolio does not include " + ", ".join(missing) + ". Add the ticker and its snapshot to ask about its fundamentals.")
        # An observation date can establish an exact snapshot query. A fiscal
        # reporting period or a year-only request needs different evidence.
        dates = re.findall(r"\b(?:19|20)\d{2}-\d{2}-\d{2}\b", question)
        remaining_time = question
        if dates:
            scope = [rows[s] for s in symbols] if symbols else list(rows.values())
            if not scope or len(set(dates)) != 1 or any(observation_date(r) != dates[0] for r in scope):
                return Lookup.insufficient("The requested observation date does not match the selected snapshot.")
            remaining_time = remaining_time.replace(dates[0], "")
        if live_market or re.search(r"\b(today|latest|right now|tomorrow|yesterday|next (?:year|quarter|month|week)|forecast|will|predict|backtest|historical returns?|fiscal|quarter|20\d{2}|19\d{2})\b", normal(remaining_time)):
            return Lookup.insufficient("This screen contains one fundamentals snapshot. It cannot establish the requested date, forecast or historical return.")
        facts = []
        if symbols and len({observation_date(rows[s]) for s in symbols}) > 1:
            return Lookup.insufficient("The companies have different snapshot observation dates.")
        if symbols:
            for symbol in symbols:
                try:
                    fact = stock_facts(symbol, rows[symbol], q)
                except ValueError as exc:
                    status = rows[symbol].get("Reason", "")
                    return Lookup.insufficient(f"{exc} Snapshot status: {status}." if status else str(exc))
                if not fact:
                    return Lookup.insufficient(f"The selected snapshot has no matching field for this question about {symbol}. Ask for a displayed ratio or its screen label.")
                facts.append(fact)
        elif group_request(q):
            if not rows:
                return Lookup.insufficient("Select stocks to see the current candidate lists.")
            for label in ("long", "short", "neutral", "unrated"):
                if contains(label, q):
                    members = [s for s, row in rows.items() if any(canonical(k) == "screen" and contains(label, normal(v)) for k, v in row.items())]
                    facts.append(record("P-" + label.upper(), label.title() + " group",
                                        f"{label.title()} in this selection: " + (", ".join(sorted(members)) or "none") + ".",
                                        "Current selection · market.screen output"))
        elif re.search(r"\b(highest|lowest|largest|smallest|best|worst|which company|which stock)\b", q):
            return Lookup.insufficient("Use the portfolio table to compare this metric, or name the tickers to see their reported values.")
        try:
            notes = competing_notes if competing_notes is not None else self.eligible_notes(remaining_time, symbols, facts)
        except (KeyError, TypeError, ValueError) as exc:
            return Lookup.insufficient(f"Retrieved evidence failed its source check. {exc}")
        if not facts and not notes:
            return Lookup.insufficient("I found no supporting passage. Ask about a displayed ratio, a selected ticker or Peter Lynch's approach.")
        if not self.covers_question(remaining_time, notes, facts, symbols):
            trace["scope_gap"] = "unsupported_subject_or_attribution"
            return Lookup.insufficient("The available passages and snapshot do not document that specific claim. "
                           "I need a source that covers the requested subject and attribution.")
        return Lookup.from_records([*facts, *notes])



@dataclass(frozen=True)
class Lookup:
    packet: EvidencePacket | None
    offline_positions: tuple = ()
    reason: str = ""

    @classmethod
    def insufficient(cls, reason):
        return cls(None, reason=reason)

    @classmethod
    def from_records(cls, documents, workbook_fallback=None):
        try:
            packet = EvidencePacket.from_records(documents)
        except (TypeError, ValueError) as exc:
            return cls.insufficient(f"Could not bind an evidence packet. {exc}")
        allowed = None if workbook_fallback is None else {row.id for row in workbook_fallback}
        positions = tuple(i for i, piece in enumerate(packet.pieces, 1)
                          if allowed is None or piece.source_id in allowed)
        return cls(packet, positions)


def render_answer(packet, selected, trace):
    """Publish only selected excerpts that can be located in the retrieved records."""
    if (not selected or len(set(selected)) != len(selected)
            or any(type(i) is not int or not 1 <= i <= len(packet.pieces) for i in selected)
            or not set(packet.required_positions).issubset(selected)):
        raise ValueError("The selected passages do not cover the required evidence.")
    docs = {doc.id: doc for doc in packet.records}
    if len(docs) != len(packet.records):
        raise ValueError("Retrieved source identifiers must be unique.")
    pieces = [packet.pieces[i - 1] for i in selected]
    for fragment in pieces:
        doc = docs.get(fragment.source_id)
        if doc is None or not fragment.text or fragment.text not in doc.text:
            raise ValueError(f"Selected passage cannot be located in source {fragment.source_id}.")
    selected_ids = list(dict.fromkeys(piece.source_id for piece in pieces))
    cards = [asdict(docs[identifier]) for identifier in selected_ids]
    trace.update(decision="accepted", reason="Selected passages verified against the retrieved sources.",
                 citation_checks=selected_ids, published_positions=list(selected),
                 published_source_ids=selected_ids)
    return {"mode": "extractive", "text": "\n\n".join(f"{piece.text} [{piece.source_id}]" for piece in pieces),
            "sources": cards, "trace": trace}

"""Turn-local search and arithmetic tools for the stock desk's Deep Agent."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext
from numbers import Integral
import re

from desk_evidence import (
    COMPANIES, FIELDS, NUMBER, Evidence, EvidencePacket, Piece, canonical,
    check_display_unit, normal, observation_date, symbols_in,
)


@dataclass(frozen=True)
class Quantity:
    value: Decimal
    unit: str
    label: str
    date: str | None = None


def _decimal_string(value):
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _query(query):
    if not isinstance(query, str) or not query.strip() or len(query) > 2000:
        raise ValueError("Supply a nonempty search query of up to 2,000 characters.")
    return query.strip()


def _sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def _field_words(text):
    """Use the same whole-word forms for snapshot column labels, aliases and searches."""
    words = []
    for word in normal(text).split():
        if len(word) > 4 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif word.endswith(("ches", "shes", "sses", "xes", "zzes")):
            word = word[:-2]
        elif len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
            word = word[:-1]
        words.append(word)
    return " ".join(words)


def _display_quantity(display, label, date):
    match = re.fullmatch(rf"(\$|USD\s+)?({NUMBER})\s*(%|×|x)?", display.strip(), re.I)
    if not match or len(display) > 80:
        return None
    currency, amount, suffix = match.groups()
    unit = "USD" if currency else {"%": "percent", "×": "multiple", "x": "multiple"}.get(
        (suffix or "").lower(), "number"
    )
    return Quantity(Decimal(amount.replace(",", "")), unit, label, date)


# Retain the exact literal, including its unit, so the agent may compute with a
# stated assumption without converting arbitrary model-generated numbers to data.
_USER_NUMBER = re.compile(
    rf"(?<![\w.])(?P<currency>\$|USD\s+)?(?P<n>{NUMBER})"
    r"(?:\s*(?P<unit>percentage\s+points?\b|percent\b|times\b|×|x\b|%))?(?!\w|\.\d)",
    re.I,
)


class AgentSources:
    """Own stable, one-based answer choices and their provenance for one question."""

    def __init__(self, index, workbook, rows, question=""):
        self.index = index
        self.workbook = workbook
        self.rows = {str(symbol).upper(): dict(row) for symbol, row in (rows or {}).items()}
        self.question = question
        self._docs = {}
        self._pieces = []
        self._positions = {}
        self._quantities = {}
        self._inputs = {}
        self._calculations = {}
        self.snapshot_hint = ""
        self.snapshot_fields = []

    def _offer(self, doc, excerpt, quantity=None):
        if doc.id in self._docs and self._docs[doc.id] != doc:
            raise ValueError("A source identifier points to conflicting records.")
        if not excerpt or excerpt not in doc.text:
            raise ValueError("Excerpt missing from the supplied source record.")
        self._docs[doc.id] = doc
        piece = Piece(doc.id, excerpt)
        if piece not in self._positions:
            self._pieces.append(piece)
            self._positions[piece] = len(self._pieces)
        pos = self._positions[piece]
        if quantity is not None:
            self._quantities[pos] = quantity
        result = {"position": pos, "source_id": doc.id, "title": doc.title, "text": excerpt}
        if pos in self._quantities:
            number = self._quantities[pos]
            result.update(number=_decimal_string(number.value), unit=number.unit)
        return result

    def search_notes(self, query):
        """Return the best reading passages for a model-authored search query."""
        offers = []
        for hit in self.index.search(_query(query), top_k=3):
            doc = Evidence.from_record(hit)
            if self.index.catalog.get(doc.id) != doc:
                raise ValueError("The note index returned an unrecognized record.")
            offers.extend(self._offer(doc, s) for s in _sentences(doc.text))
        return offers

    def search_workbook(self, query):
        """Return raw ranked course rows with physical IDs, including competing answers."""
        query = _query(query)
        if self.workbook is None:
            return []
        candidates = self.workbook.search(query, top_k=4)
        variants = {}
        for c in candidates:
            row = c.evidence
            variants.setdefault(normal(row.title), set()).add(row.text)
        offers = []
        for c in candidates:
            doc = c.evidence
            if self.workbook.catalog.get(doc.id) != doc:
                raise ValueError("The workbook index returned an unrecognized row.")
            offer = self._offer(doc, doc.text)
            if len(variants[normal(doc.title)]) > 1:
                offer["conflict"] = "Other retrieved rows answer this same question differently."
            offers.append(offer)
        return offers

    def search_snapshot(self, query):
        """Read matching fields in the selected snapshot; titles include the observation date."""
        query = _query(query)
        self.snapshot_hint = ""
        self.snapshot_fields = []
        universe = set(COMPANIES) | set(self.rows)
        symbols, unknown = symbols_in(query, universe)
        if not symbols and not unknown:
            symbols, unknown = symbols_in(self.question, universe)
        selected = [s for s in symbols if s in self.rows]
        if (symbols or unknown) and not selected:
            self.snapshot_hint = "Choose a ticker in the active selection: " + ", ".join(self.rows)
            return []
        scope = selected or self.rows
        available = {label for symbol in scope for label in self.rows[symbol]
                     if canonical(label) not in {"source", "as of"}}
        # Reserve a longer named metric even if this snapshot only contains a
        # shorter one (e.g. "price to earnings" must not release "price").
        names = {(_field_words(alias), field)
                 for field in set(FIELDS) | {canonical(label) for label in available}
                 for alias in (field, *FIELDS.get(field, ()))}
        names.update((_field_words(label), canonical(label)) for label in available)
        aliases = sorted(names, key=lambda pair: (-len(pair[0]), pair))

        def fields_in(text):
            # A plural shared noun may modify two fields: "current and quick ratios".
            text = re.sub(r"\b(\w+) and (\w+) (ratio|margin)\b",
                          r"\1 \3 and \2 \3", _field_words(text))
            remaining = f" {text} "
            matched = set()
            for alias, field in aliases:
                phrase = f" {alias} "
                if phrase in remaining:
                    matched.add(field)
                    remaining = remaining.replace(phrase, " | ")
            return matched

        requested = fields_in(query) or fields_in(self.question)
        offers = []
        for symbol in scope:
            row = self.rows[symbol]
            date = observation_date(row) or "date unavailable"
            title = f"{symbol} · single snapshot · {date}"
            facts = []
            for label, value in row.items():
                field = canonical(label)
                if field in {"source", "as of"} or value is None or str(value).strip() in {"", "—"}:
                    continue
                display = str(value).strip()
                line = f"{symbol} ({date}): {label} = {display}."
                facts.append((field, line, label, display))
            if not facts:
                continue
            doc = Evidence(f"S-{symbol}", title, "\n".join(f[1] for f in facts),
                           str(row.get("Source") or "User-supplied portfolio snapshot"))
            for field, line, label, display in facts:
                if field in requested:
                    check_display_unit(field, display)
                    number = _display_quantity(display, f"{symbol} {label}", date)
                    offers.append(self._offer(doc, line, number))
        if not offers:
            self.snapshot_fields = sorted(available)
            self.snapshot_hint = ("Single snapshot per company; date series unavailable. "
                                  "Search again with a ticker and an available field: " +
                                  ", ".join(self.snapshot_fields))
        return offers

    def question_values(self):
        """Return quantities explicitly supplied by the user, separately from financial sources."""
        facts = []
        for match in _USER_NUMBER.finditer(self.question):
            raw = match.group("n")
            if len(raw) > 60:
                continue
            amount = Decimal(raw.replace(",", ""))
            suffix = (match.group("unit") or "").lower()
            if match.group("currency"):
                unit = "USD"
            elif suffix.startswith("percentage point"):
                unit = "percentage points"
            elif suffix in {"%", "percent"}:
                unit = "percent"
            elif suffix in {"times", "×", "x"}:
                unit = "multiple"
            else:
                unit = "number"
            literal = match.group().strip()
            facts.append((f"The question specifies {literal}.", Quantity(amount, unit, literal)))
        if not facts:
            return []
        doc = Evidence("Q-INPUT", "Quantities stated in this question",
                       "\n".join(line for line, _ in facts), "User's question")
        return [self._offer(doc, line, quantity) for line, quantity in facts]

    def _operand(self, position):
        if isinstance(position, bool) or not isinstance(position, Integral) or position not in self._quantities:
            raise ValueError("Use the position of an offered fact carrying a number and unit.")
        return self._quantities[position]

    def calculate(self, operation, left, right=None):
        """Compute from offered numeric positions and register a reproducible derived citation."""
        a = self._operand(left)
        op = str(operation).strip().lower()
        if op == "as_percent":
            if right is not None or a.unit not in {"multiple", "number"}:
                raise ValueError("as_percent requires one dimensionless value or multiple.")
            value, unit = a.value * 100, "percent"
            expression = f"{a.label} ({_decimal_string(a.value)} {a.unit}) × 100"
            deps = (left,)
        else:
            if op not in {"sum", "difference", "ratio", "compare"}:
                raise ValueError("Choose sum, difference, ratio, compare or as_percent.")
            b = self._operand(right)
            if a.date and b.date and a.date != b.date:
                raise ValueError("The source observations have different dates.")
            if a.unit != b.unit and {a.unit, b.unit} != {"number", "multiple"}:
                raise ValueError("The operands have incompatible units.")
            x, y = a.value, b.value
            with localcontext() as context:
                context.prec = 16
                if op == "ratio":
                    if y == 0:
                        raise ValueError("Division by zero is undefined.")
                    value, unit, operator = x / y, "multiple", "÷"
                elif op == "sum":
                    value, unit, operator = x + y, a.unit, "+"
                elif op == "difference":
                    value = x - y
                    unit = "percentage points" if a.unit == "percent" else a.unit
                    operator = "−"
                else:
                    value, unit = None, None
                    operator = ">" if x > y else "<" if x < y else "="
            expression = (f"{a.label} ({_decimal_string(x)} {a.unit}) {operator} "
                          f"{b.label} ({_decimal_string(y)} {b.unit})")
            deps = (left, right)
        signature = (op, *deps)
        if signature not in self._calculations:
            self._calculations[signature] = f"D-{len(self._calculations) + 1}"
        record_id = self._calculations[signature]
        result = expression if value is None else f"{expression} = {_decimal_string(value)} {unit}"
        docs = ", ".join(dict.fromkeys(self._pieces[pos - 1].source_id for pos in deps))
        line = result + "."
        doc = Evidence(record_id, f"Calculated {op}", line, f"Stock desk calculator · inputs {docs}")
        date = a.date or (b.date if right is not None else None)
        number = None if value is None else Quantity(value, unit, record_id, date)
        offered = self._offer(doc, line, number)
        self._inputs[offered["position"]] = deps
        offered["inputs"] = list(deps)
        return offered

    def packet(self):
        """Return all observed records and snippets; the model chooses the relevant subset."""
        if not self._pieces:
            return None
        return EvidencePacket(tuple(self._docs.values()), tuple(self._pieces), ())

    def selection(self, positions):
        """Validate selected handles and include operands for every published derivation."""
        if not isinstance(positions, (tuple, list)) or len(positions) != len(set(positions)):
            raise ValueError("Select unique evidence positions.")
        selected = []
        for p in positions:
            if isinstance(p, bool) or not isinstance(p, Integral) or not 1 <= p <= len(self._pieces):
                raise ValueError("Selected evidence position was not offered.")
            selected.append(p)
        for p in selected:
            for operand in self._inputs.get(p, ()):
                if operand not in selected:
                    selected.append(operand)
        if any(self._pieces[p-1].source_id == "Q-INPUT" and not any(
                p in self._inputs.get(other, ()) for other in selected) for p in selected):
            raise ValueError("User-supplied numbers may only support a calculation.")
        return {"sentences": selected}

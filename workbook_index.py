"""Read a course Q&A workbook into an in-memory index of source-addressable rows."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
from io import BytesIO
from os import PathLike
from pathlib import Path
import re
from types import MappingProxyType
import unicodedata
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from answer_harness import Evidence


def _exact(text):
    text = unicodedata.normalize("NFKC", text).translate(str.maketrans("‘’“”", "''\"\""))
    return " ".join(text.casefold().split()).strip(" ?!.")


# Normalize equivalent question forms, preserving the topic, named subjects,
# argument order, negatives, dates, signs and quantities. No answer-text matching.
def _question_key(text):
    q = _exact(text)
    q = re.sub(r"^(?:(?:can|could|would) you (?:please )?(?:tell me |explain )?|please (?:tell me )?|tell me )", "", q)
    q = re.sub(r"\bpeter lynch\b", "lynch", q)
    q = re.sub(r"\b(?:date of birth|birthdate)\b", "birth date", q)
    q = re.sub(r"\b(?:place of birth|birthplace|birth city)\b", "birth place", q)
    q = re.sub(r"^(?:on )?(?:what|which) date (?:was|is) (.+?) born$", r"when was \1 born", q)
    q = re.sub(r"^(?:in )?(?:which|what) (?:city|town) was (.+?) born$", r"where was \1 born", q)
    effect = re.fullmatch(r"(?:what (?:is|was) )?(.+?)'s birth (date|place)", q)
    if effect:
        q = ("when" if effect[2] == "date" else "where") + " was " + effect[1] + " born"
    q = re.sub(r"^(?:what (?:is|was) )?(?:the )?birth (date|place) of (.+)$",
               lambda m: ("when" if m[1] == "date" else "where") + " was " + m[2] + " born", q)
    q = re.sub(r"^(?:in what way|in which way)\b", "how", q)
    q = re.sub(r"^(?:for what reason|for which reason|what was the reason that)\b", "why", q)
    q = re.sub(r"^what (?:led|prompted|motivated) (lynch) to ", r"why did \1 ", q)
    q = re.sub(r"\b(?:decide[ds]?|choose|chose) to (retire|buy|sell)\b", r"\1", q)
    q = re.sub(r"^what (?:was|is) meant by ", "what is ", q)
    q = re.sub(r"\b(?:investment|investing) decisions?\b", "investment", q)
    q = re.sub(r"\b(?:according to|as described by) (lynch)[, ]+", r"\1 ", q)
    q = re.sub(r"\b(lynch)'s\b", r"\1", q)
    # Preserve the investor as a named subject when possession is rephrased.
    q = re.sub(r"^((?:what|which|name|list)\b.*?)(?: according to| (?:used|defined|identified) by) lynch$",
               lambda m: re.sub(r"^(what|which|name|list)(?: are| were)? ", r"\1 lynch ", m[1]), q)
    q = re.sub(r"\b(?:types|categories|groups|classes) of stocks?\b", "stock categories", q)
    q = re.sub(r"\bstock (?:types|groups|classes)\b", "stock categories", q)
    q = re.sub(r"^(?:name|list) (?:the )?", "what ", q)
    q = re.sub(r"\b(?:can't|cannot)\b", "can not", q)
    q = re.sub(r"\b(?:doesn't|didn't|don't)\b", "do not", q)
    tokens = re.findall(r"[+-]?\d+(?:[.,]\d+)*|[a-z]+|[^\w\s,?'\":.]", q)
    interchangeable = {"which":"what", "six":"6", "companies":"company", "categories":"category",
                       "stocks":"stock", "equities":"stock", "firms":"company", "firm":"company",
                       "approaches":"approach", "strategies":"strategy", "methods":"method",
                       "investing":"investment", "investments":"investment", "shares":"share",
                       "purchase":"buy", "purchases":"buys", "purchased":"bought", "purchasing":"buying",
                       "warn":"caution", "warns":"cautions", "warned":"cautioned",
                       "effect":"impact", "affect":"influence", "influenced":"affected",
                       "technique":"method", "techniques":"method"}
    grammar = {"a", "an", "the", "is", "are", "was", "were", "does", "did", "s", "please"}
    cleaned = tuple(interchangeable.get(w, w) for w in tokens if w not in grammar)
    # Tense is material for open-ended market facts. Historical and current
    # variants cannot silently substitute for one another.
    if cleaned and cleaned[0] not in ("when", "where") and any(w in tokens for w in ("was", "were", "did")):
        return (*cleaned, "@past")
    return cleaned


def _answer_text(cell):
    """Preserve literal answers, including Excel numeric years, ages and formatted percentages."""
    value = cell.value
    if isinstance(value, str) and cell.data_type != "e":
        return value.strip()
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if type(value) not in (float, int):
        return ""
    fmt = cell.number_format or "General"
    conventional = re.fullmatch(r"(\$)?(#,##)?0(?:\.(0+))?(%)?", fmt)
    if conventional:
        currency, grouping, digits, percent = conventional.groups()
        if percent:
            value *= 100
        return (currency or "") + format(value, ("," if grouping else "") + f".{len(digits or '')}f") + (percent or "")
    return str(value)


def _equivalent_short_answer(question, text):
    """Canonicalize only a clearly stated answer to the same single-slot birth question."""
    key = _question_key(question)
    if len(key) < 3 or key[-1] != "born" or key[0] not in ("when", "where"):
        return None
    answer = _exact(text)
    named = re.match(r"^([a-z ]+?) was born\b", answer)
    if named:
        person = named[1].replace("peter lynch", "lynch")
        if person not in {"he", "she", " ".join(key[1:-1])}:
            return None
    if key[0] == "when":
        # Disallow trailing qualifiers, negation, alternatives or unrelated dates.
        match = re.fullmatch(r"(?:(?:[a-z ]+?) was born (?:on )?)?"
                             r"([a-z]+ \d{1,2},? \d{4}|\d{1,2} [a-z]+ \d{4}|\d{4}-\d{2}-\d{2})", answer)
        if match:
            literal = match[1].replace(",", "")
            for fmt in ("%B %d %Y", "%d %B %Y", "%Y-%m-%d"):
                try:
                    return datetime.strptime(literal, fmt).date().isoformat()
                except ValueError:
                    pass
    else:
        match = re.fullmatch(r"(?:(?:[a-z ]+?) was born in )?([a-z -]+, [a-z -]+?)"
                             r"(?:, (?:a|an) (?:suburb|town|city|village) (?:of|in) [a-z -]+)?", answer)
        if match:
            return match[1]
    return None


@dataclass(frozen=True)
class WorkbookMatch:
    kind: str
    records: tuple


class WorkbookIndex:
    """Index verbatim and conservatively normalized questions, retaining all duplicates."""

    def __init__(self, workbook):
        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException

        if isinstance(workbook, (str, PathLike)):
            path = Path(workbook)
            name = path.name
            try:
                data = path.read_bytes()
            except OSError as exc:
                raise ValueError("Could not read the selected workbook.") from exc
        elif isinstance(workbook, (bytes, bytearray, memoryview)):
            data, name = bytes(workbook), "Course Q&A workbook.xlsx"
        elif isinstance(workbook, BytesIO):
            data, name = workbook.getvalue(), getattr(workbook, "name", "Course Q&A workbook.xlsx")
        else:
            raise ValueError("Choose an Excel .xlsx file, its bytes or a BytesIO stream.")
        self.name = re.split(r"[/\\]", str(name))[-1] or "Course Q&A workbook.xlsx"
        self.digest = sha256(data).hexdigest()
        questions, paraphrases, counts, records = defaultdict(list), defaultdict(list), {}, {}
        try:
            book = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
            try:
                for sheet_no, sheet in enumerate(book.worksheets, 1):
                    positions = None
                    counts[sheet.title] = 0
                    for row_no, cells in enumerate(sheet.iter_rows(), 1):
                        values = [cell.value for cell in cells]
                        if not any(v is not None for v in values):
                            continue
                        if positions is None:
                            header = [str(v).strip().casefold() for v in values]
                            question_cols = [i for i, h in enumerate(header) if h in {"question", "questions", "q"}]
                            answer_cols = [i for i, h in enumerate(header) if h in {"answer", "answers", "a"}]
                            if len(question_cols) != 1 or len(answer_cols) != 1:
                                break
                            positions = question_cols[0], answer_cols[0]
                            continue
                        if max(positions) >= len(cells):
                            continue
                        question, answer = values[positions[0]], _answer_text(cells[positions[1]])
                        if not isinstance(question, str) or not question.strip() or not answer:
                            continue
                        question = question.strip()
                        key = _exact(question)
                        if not key:
                            continue
                        identifier = f"W{sheet_no}-R{row_no}"
                        source = f"Course workbook · {self.name} · {sheet.title}!{row_no}"
                        records[identifier] = Evidence(identifier, question, answer, source)
                        questions[key].append(identifier)
                        signature = _question_key(question)
                        if signature:
                            paraphrases[signature].append(identifier)
                        counts[sheet.title] += 1
            finally:
                book.close()
        except (BadZipFile, InvalidFileException, ParseError, KeyError, OSError, ValueError,
                IndexError, TypeError, RuntimeError, EOFError) as exc:
            raise ValueError("Could not parse this Excel .xlsx workbook.") from exc
        if not records:
            raise ValueError("No nonempty Questions/Answers pairs were found in this workbook.")
        self.count = len(records)
        self.catalog = MappingProxyType(records)
        self.sheet_counts = MappingProxyType(counts)
        self._exact = questions
        self._paraphrases = paraphrases

    def find(self, question):
        ids = self._exact.get(_exact(question))
        method = "exact"
        if not ids:
            ids = self._paraphrases.get(_question_key(question), ())
            method = "paraphrase"
        if not ids:
            return None
        rows = tuple(self.catalog[i] for i in ids)
        if len({" ".join(row.text.split()) for row in rows}) > 1:
            meanings = {_equivalent_short_answer(row.title, row.text) for row in rows}
            if None in meanings or len(meanings) != 1:
                return WorkbookMatch("ambiguous", rows)
        return WorkbookMatch(method, rows)

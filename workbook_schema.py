"""Bind spreadsheet question/answer columns to physical positions before indexing."""
from http.client import HTTPException
from itertools import chain

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError


QUESTION_HEADERS = {"q", "question", "questions"}
ANSWER_HEADERS = {"a", "answer", "answers"}
MAX_HEADERS = 24
SAMPLE_ROWS = 3


def _text(value):
    return "" if value is None else str(value).strip()


def _schema(positions, question, answer):
    offered = {"type": "integer", "enum": positions}
    return {
        "type": "object", "additionalProperties": False, "required": ["columns"],
        "properties": {"columns": {
            "type": "array", "maxItems": 2, "uniqueItems": True,
            "oneOf": [{"maxItems": 0}, {"minItems": 2}],
            "prefixItems": [offered if index is None else {"type": "integer", "const": index}
                            for index in (question, answer)],
            "items": False,
        }},
    }


def sample_question_column(positions, samples):
    """Positive evidence only: multiple distinct examples all visibly ask a question."""
    observed = []
    for ordinal, position in enumerate(positions):
        entries = {row["values"][ordinal].strip() for row in samples} - {""}
        if len(entries) >= 2 and all(value.endswith(("?", "？")) for value in entries):
            observed.append(position)
    return observed[0] if len(observed) == 1 else None


def sample_answer_column(positions, samples, question):
    """Find row-specific responses when all other candidates are constant labels."""
    if question is None or len(samples) < 2 or len(positions) < 3:
        return None
    columns = {p: [r["values"][i].strip().casefold() for r in samples]
               for i, p in enumerate(positions)}
    prompts = columns.pop(question)
    varying = [p for p, values in columns.items() if len(set(values)) > 1]
    if len(varying) != 1 or len(set(prompts)) != len(samples):
        return None
    candidate = varying[0]
    replies = columns[candidate]
    if not all(prompts + replies) or len(set(replies)) != len(samples):
        return None
    # Require every question to retrieve its own response ahead of the other
    # sample rows. A column's variability alone says nothing about its role.
    from sklearn.feature_extraction.text import TfidfVectorizer
    matrix = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5)).fit_transform(prompts + replies)
    scores = (matrix[:len(prompts)] @ matrix[len(prompts):].T).toarray()
    for i, similarities in enumerate(scores):
        if similarities[i] <= max(value for j, value in enumerate(similarities) if j != i):
            return None
    return candidate


def bind_sheet(sheet, mapper=None):
    """Return mapping, diagnostic and data iterator carrying original Excel row numbers."""
    rows = enumerate(sheet.iter_rows(), 1)
    for row_no, cells in rows:
        headers = {i: _text(cell.value) for i, cell in enumerate(cells, 1) if _text(cell.value)}
        if headers:
            break
    else:
        return None, "The sheet is empty.", ()

    questions = [i for i, label in headers.items() if label.casefold() in QUESTION_HEADERS]
    answers = [i for i, label in headers.items() if label.casefold() in ANSWER_HEADERS]
    if len(questions) > 1 or len(answers) > 1:
        return None, "The sheet has duplicate recognized question or answer headers.", ()
    question, answer = next(iter(questions), None), next(iter(answers), None)
    method = "known_headers"
    if question is None or answer is None:
        if mapper is None:
            return None, "Unrecognized question or answer header; no local column mapper was selected.", ()
        if not 2 <= len(headers) <= MAX_HEADERS:
            return None, f"Column mapping requires 2–{MAX_HEADERS} nonempty headers.", ()
        positions = list(headers)
        buffered, samples = [], []
        for physical_row, cells in rows:
            values = [_text(cells[i - 1].value)[:96] if i <= len(cells) else "" for i in positions]
            if any(values):
                buffered.append((physical_row, cells))
                samples.append({"row": physical_row, "values": values})
                if len(samples) == SAMPLE_ROWS:
                    break
        if not samples:
            return None, "The sheet has no data under its headers.", ()
        rows = chain(buffered, rows)
        payload = {"sheet": sheet.title, "header_row": row_no,
                   "headers": [{"column": i, "label": headers[i][:80]} for i in positions],
                   "known": {"question": question, "answer": answer}, "samples": samples}
        sampled_question = sample_question_column(positions, samples)
        if sampled_question == answer:
            sampled_question = None
        question_constraint = question if question is not None else sampled_question
        payload["sample_question_column"] = question_constraint
        answer_constraint = answer or sample_answer_column(positions, samples, question_constraint)
        payload["sample_answer_column"] = answer_constraint
        schema = _schema(positions, question_constraint, answer_constraint)
        try:
            # Keep the validating authority independent of the callback's schema object.
            validator = Draft202012Validator(_schema(positions.copy(), question_constraint, answer_constraint))
            proposal = mapper(payload, schema)
            validator.validate(proposal)
            selected = proposal["columns"]
            if any(type(i) is not int for i in selected):
                raise ValueError("Expected one-based integer positions.")
        except (ValidationError, ValueError, TypeError, KeyError):
            return None, "The proposed column mapping was invalid.", ()
        except (OSError, RuntimeError, HTTPException) as exc:
            return None, f"The local column mapper failed ({type(exc).__name__}).", ()
        if not selected:
            return None, "The local column mapper found no question/answer pair.", ()
        question, answer = selected
        method = "local_mapper"

    mapping = {"question_column": question, "answer_column": answer,
               "question_header": headers[question], "answer_header": headers[answer],
               "header_row": row_no, "method": method}
    return mapping, "", rows

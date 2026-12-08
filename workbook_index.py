"""Read a course Q&A workbook into an in-memory index of source-addressable rows."""
from __future__ import annotations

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

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer
from sklearn.preprocessing import normalize
from threadpoolctl import threadpool_limits

from desk_evidence import Evidence
from workbook_schema import bind_sheet
from workbook_semantic import local_models


def _normalize_text(text):
    text = unicodedata.normalize("NFKC", text).translate(str.maketrans("‘’“”", "''\"\""))
    return " ".join(text.casefold().split()).strip(" ?!.")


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


@dataclass(frozen=True)
class WorkbookCandidate:
    """A retrieval proposal and its similarity scores, independent of any verdict."""
    evidence: Evidence
    score: float
    word_score: float
    char_score: float
    bm25_score: float
    semantic_score: float
    exact: bool
    dense_score: float | None = None
    passage_logit: float | None = None
    question_logit: float | None = None
    lexical_score: float | None = None


class WorkbookIndex:
    """Fit a row-level word, character and optional latent-semantic retrieval index."""

    def __init__(self, workbook, *, use_lsa=True, column_mapper=None):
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
        counts, records, mappings, skipped = {}, {}, {}, {}
        try:
            book = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
            try:
                for sheet_no, sheet in enumerate(book.worksheets, 1):
                    counts[sheet.title] = 0
                    mapping, reason, rows = bind_sheet(sheet, column_mapper)
                    if mapping is None:
                        skipped[sheet.title] = reason
                        continue
                    mappings[sheet.title] = mapping
                    q_col, a_col = mapping["question_column"] - 1, mapping["answer_column"] - 1
                    for row_no, cells in rows:
                        if max(q_col, a_col) >= len(cells):
                            continue
                        question, answer = cells[q_col].value, _answer_text(cells[a_col])
                        if not isinstance(question, str) or not question.strip() or not answer:
                            continue
                        question = question.strip()
                        if not _normalize_text(question):
                            continue
                        identifier = f"W{sheet_no}-R{row_no}"
                        source = f"Course workbook · {self.name} · {sheet.title}!{row_no}"
                        records[identifier] = Evidence(identifier, question, answer, source)
                        counts[sheet.title] += 1
                    if not counts[sheet.title]:
                        skipped[sheet.title] = "The bound columns contain no usable question/answer pairs."
            finally:
                book.close()
        except (BadZipFile, InvalidFileException, ParseError, KeyError, OSError, ValueError,
                IndexError, TypeError, RuntimeError, EOFError) as exc:
            raise ValueError("Could not parse this Excel .xlsx workbook.") from exc
        if not records:
            reasons = " ".join(f"{sheet}: {reason}" for sheet, reason in skipped.items())
            raise ValueError("No nonempty Questions/Answers pairs were found in this workbook. " + reasons)
        self.column_mappings = MappingProxyType(mappings)
        self.skipped_sheets = MappingProxyType(skipped)
        self.count = len(records)
        self.catalog = MappingProxyType(records)
        self.sheet_counts = MappingProxyType(counts)
        self._rows = tuple(records.values())
        self._models = local_models()
        self.retrieval_backend = ("BM25/TF-IDF/LSA + E5-small-v2 + MS MARCO MiniLM-L6"
                                  if self._models else "BM25/TF-IDF/LSA")
        self._dense_rows = None
        questions = tuple(_normalize_text(row.title) for row in self._rows)
        answers = tuple(_normalize_text(row.text) for row in self._rows)
        self._question_text = np.array(questions, dtype=object)
        # Retain single-letter symbols, direction, numerical signs and word order.
        # IDF downweights common terms without discarding negatives or question words.
        self._words = TfidfVectorizer(
            ngram_range=(1, 2), sublinear_tf=True, dtype=np.float32,
            token_pattern=r"(?u)[+-]?\d+(?:[,.]\d+)*|[^\W\d_]+|[^\w\s]",
        )
        features = self._words.fit_transform((*questions, *answers))
        self._question_words = features[:self.count]
        self._answer_words = features[self.count:]
        # BM25 emphasizes rare query terms even when a short question and its
        # candidate have quite different lengths. Use the same word/bigram space.
        counts = CountVectorizer(ngram_range=(1, 2), token_pattern=self._words.token_pattern,
                                 vocabulary=self._words.vocabulary_, dtype=np.float32).transform(questions)
        df = counts.getnnz(axis=0)
        self._bm25_idf = np.log1p((self.count - df + 0.5) / (df + 0.5)).astype(np.float32)
        lengths = np.asarray(counts.sum(axis=1)).ravel()
        length_penalty = 1.2 * (0.25 + 0.75 * lengths / max(lengths.mean(), 1.0))
        penalty = np.repeat(length_penalty, np.diff(counts.indptr))
        # tf / (tf + length_penalty) is the bounded form of standard BM25,
        # omitting the constant k1+1 which cancels during query normalization.
        counts.data = counts.data / (counts.data + penalty)
        self._bm25_rows = counts
        self._chars = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5),
                                      sublinear_tf=True, dtype=np.float32)
        self._question_chars = self._chars.fit_transform(questions)

        self._lsa = None
        # LSA learns co-occurrence from the local Q&A pairs. A tiny sheet cannot
        # support a useful lower-dimensional topic model, so use the lexical channels.
        if use_lsa and min(self.count, features.shape[1]) >= 32:
            dimensions = min(64, self.count // 4, features.shape[1] - 1)
            self._lsa = TruncatedSVD(n_components=dimensions, n_iter=5, random_state=42)
            joint = normalize(self._question_words + 0.4 * self._answer_words)
            with threadpool_limits(limits=1):
                self._latent_rows = normalize(self._lsa.fit_transform(joint))

    def _semantic_ranking(self, question, scores, top_k):
        """Retrieve independently on lexical and E5 similarity, then read each candidate's answer."""
        if self._dense_rows is None:
            self._dense_rows = self._models.corpus(self._rows, self.digest)
        query_vector = self._models.encode([question], "query: ")[0]
        with threadpool_limits(limits=1):
            dense = self._dense_rows @ query_vector
        width = max(40, top_k)
        pool = list(dict.fromkeys([*np.argsort(-dense, kind="stable")[:width],
                                   *np.argsort(-scores, kind="stable")[:width]]))
        rows = [self._rows[i] for i in pool]
        passage = self._models.relevance(question, [r.title + "\n" + r.text for r in rows])
        question_match = self._models.relevance(question, [r.title for r in rows])
        # FAQ answers often start with a pronoun or a bare date. Read the answer
        # with its original question, then independently test question similarity.
        combined = (passage + question_match) / 2
        relevance = 1 / (1 + np.exp(-np.clip(combined / 3, -30, 30)))
        reranked = 0.75 * relevance + 0.20 * dense[pool] + 0.05 * scores[pool]
        result = {i: (float(dense[i]), float(passage[j]), float(question_match[j]), float(scores[i])) for j, i in enumerate(pool)}
        order = [pool[j] for j in np.argsort(-reranked, kind="stable")[:top_k]]
        scores[pool] = reranked
        return order, result

    def search(self, question, top_k=8):
        """Rank rows by similarity, retaining all exact question ties even beyond top_k."""
        if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k must be a positive integer.")
        query = _normalize_text(question)
        if not query:
            return ()
        word_query = self._words.transform([query])
        char_query = self._chars.transform([query])
        question_scores = (self._question_words @ word_query.T).toarray().ravel()
        answer_scores = (self._answer_words @ word_query.T).toarray().ravel()
        word = np.clip(0.8 * question_scores + 0.2 * answer_scores, 0, 1)
        char = np.clip((self._question_chars @ char_query.T).toarray().ravel(), 0, 1)
        terms = word_query.indices
        bm25 = np.zeros_like(word)
        if len(terms):
            weights = self._bm25_idf[terms]
            bm25 = self._bm25_rows[:, terms] @ weights / weights.sum()
        lexical = 0.45 * word + 0.25 * char + 0.30 * bm25
        semantic = np.zeros_like(word)
        scores = lexical
        if self._lsa is not None:
            with threadpool_limits(limits=1):
                latent = normalize(self._lsa.transform(word_query))[0]
                semantic = np.clip(self._latent_rows @ latent, 0, 1)
            scores = 0.8 * lexical + 0.2 * semantic
        exact = self._question_text == query
        scores[exact] = 1.0
        # Stable sorting preserves workbook order for equal scores. In particular,
        # equally worded questions retain separate evidence IDs and source rows.
        exact_rows = np.flatnonzero(exact)
        signals = {}
        if self._models is not None and not len(exact_rows):
            order, signals = self._semantic_ranking(question, scores, top_k)
        elif len(exact_rows) >= top_k:
            order = exact_rows
        else:
            order = np.argsort(-scores, kind="stable")[:top_k]
        return tuple(WorkbookCandidate(self._rows[i], float(scores[i]), float(word[i]),
                                       float(char[i]), float(bm25[i]), float(semantic[i]), bool(exact[i]),
                                       *signals.get(i, (None, None, None, None)))
                     for i in order if scores[i] > 0)

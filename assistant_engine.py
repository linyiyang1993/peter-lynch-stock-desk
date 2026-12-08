"""Offline retrieval and source-cited answers for the Peter Lynch stock desk."""
from __future__ import annotations

from collections import Counter
from copy import copy
from dataclasses import asdict
from hashlib import sha256
import json
import math
from pathlib import Path
from types import MappingProxyType

from desk_evidence import DeskSources, Evidence, normal, record, render_answer


NOTES = Path(__file__).with_name("data") / "lynch_notes.jsonl"
STOP = set("a an and are as at be by can do does for from how i in is it me of on or the to what which with you stock stocks".split())


def terms(text):
    return [word for word in normal(text).split() if word not in STOP]


class NoteIndex:
    """Rank local readings using their titles, aliases and passage text."""

    def __init__(self, path=NOTES):
        import numpy as np
        from sklearn.feature_extraction.text import TfidfVectorizer

        raw = Path(path).read_bytes()
        self.digest = sha256(raw).hexdigest()
        self.notes = [json.loads(line) for line in raw.splitlines() if line.strip()]
        catalog = {n["id"]: Evidence.from_record(n) for n in self.notes}
        if len(catalog) != len(self.notes) or not self.notes:
            raise ValueError("The corpus must have nonempty, unique source IDs")
        self.catalog = MappingProxyType(catalog)
        topics = [" ".join([n["title"], *n.get("aliases", ())]) for n in self.notes]
        bodies = [n["text"] for n in self.notes]
        self.counts = [Counter(terms(topic + " " + body)) for topic, body in zip(topics, bodies)]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.average = max(sum(self.lengths) / len(self.lengths), 1)
        df = Counter(w for counts in self.counts for w in counts)
        self.idf = {w: math.log1p((len(self.notes) - n + .5) / (n + .5)) for w, n in df.items()}

        self.words = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True,
                                     token_pattern=r"(?u)\b\w+\b", dtype=np.float32)
        self.chars = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), dtype=np.float32)
        self.words.fit(topics + bodies)
        self.chars.fit(topics + bodies)
        self.word_topics, self.word_bodies = self.words.transform(topics), self.words.transform(bodies)
        self.char_topics, self.char_bodies = self.chars.transform(topics), self.chars.transform(bodies)

    def search(self, query, top_k=4):
        """Offer positive-similarity candidates, even when the query only matches the body."""
        import numpy as np

        if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k must be a positive integer.")
        text = " ".join(terms(query))
        if not text:
            return []
        word, char = self.words.transform([text]), self.chars.transform([text])
        word_scores = (0.55 * self.word_topics + 0.45 * self.word_bodies) @ word.T
        char_scores = (0.55 * self.char_topics + 0.45 * self.char_bodies) @ char.T
        scores = 0.55 * word_scores.toarray().ravel() + 0.15 * char_scores.toarray().ravel()
        weights = {w: self.idf[w] for w in set(text.split()) if w in self.idf}
        if weights:
            for i, (counts, length) in enumerate(zip(self.counts, self.lengths)):
                penalty = 1.5 * (.25 + .75 * length / self.average)
                bm25 = sum(weight * counts[w] / (counts[w] + penalty) for w, weight in weights.items())
                scores[i] += 0.30 * bm25 / sum(weights.values())
        order = np.argsort(-scores, kind="stable")[:top_k]
        ranked = [self.notes[i] for i in order if scores[i] > 0]
        return [record(n["id"], n["title"], n["text"], n["source"]) for n in ranked]


class LynchAssistant:
    """Answer using the selected portfolio, bundled notes and optional workbook."""

    def __init__(self, notes_path=NOTES, workbook=None):
        self.index = NoteIndex(notes_path)
        self.workbook = self._load_workbook(workbook)
        self.sources = DeskSources(self.index, self.workbook)

    @staticmethod
    def _load_workbook(workbook):
        if workbook is None:
            return None
        from workbook_index import WorkbookIndex
        return workbook if isinstance(workbook, WorkbookIndex) else WorkbookIndex(workbook)

    def with_workbook(self, workbook):
        """Replace the workbook for a session while reusing the fitted reading index."""
        replacement = copy(self)
        replacement.workbook = self._load_workbook(workbook)
        replacement.sources = DeskSources(self.index, replacement.workbook)
        return replacement

    def ask(self, question, stock_evidence=None, universe=()):
        request = self.sources.intake(question, stock_evidence, universe)
        trace = request["trace"]
        result = self.sources.retrieve(request)
        if result.packet is None:
            trace.update(decision="abstained", reason=result.reason)
            return {"mode": "abstained", "text": result.reason, "sources": [], "trace": trace}

        packet = result.packet
        trace.update(retrieved_ids=[doc.id for doc in packet.records],
                     required_positions=list(packet.required_positions),
                     packet_sha256=sha256(json.dumps([asdict(doc) for doc in packet.records],
                                           sort_keys=True, ensure_ascii=False).encode()).hexdigest())
        return render_answer(packet, result.offline_positions, trace)

"""Portfolio-scoped RAG with a fitted BM25 index and a local generation harness."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
from http.client import HTTPConnection
import json
import math
import os
from pathlib import Path
import re
from types import MappingProxyType

from answer_harness import AnswerHarness, Evidence, contains, normal, record


NOTES = Path(__file__).with_name("data") / "lynch_notes.jsonl"
STOP = set("a an and are as at be by can do does for from how i in is it me of on or the to what which with you stock stocks".split())


def terms(text):
    return [word for word in normal(text).split() if word not in STOP]


class NoteIndex:
    """Fit corpus frequencies and document lengths from the prepared source notes."""

    def __init__(self, path=NOTES):
        raw = Path(path).read_bytes()
        self.digest = sha256(raw).hexdigest()
        self.notes = [json.loads(line) for line in raw.splitlines() if line.strip()]
        catalog = {n["id"]: Evidence.from_record(n) for n in self.notes}
        if len(catalog) != len(self.notes) or not self.notes:
            raise ValueError("The corpus must have nonempty, unique source IDs")
        self.catalog = MappingProxyType(catalog)
        self.counts = [Counter(terms(" ".join([n["title"], *n["aliases"], n["text"]]))) for n in self.notes]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.average = sum(self.lengths) / len(self.lengths)
        df = Counter(w for counts in self.counts for w in counts)
        self.idf = {w: math.log1p((len(self.notes) - n + .5) / (n + .5)) for w, n in df.items()}

    def search(self, query):
        q = normal(query)
        words = set(terms(query))
        if re.search(r"\b(born|birthday|biography|age|spouse|net worth|graduated|retired)\b", q):
            return []
        ranked = []
        for note, counts, length in zip(self.notes, self.counts, self.lengths):
            aliases = [normal(a) for a in note["aliases"]]
            matches = [a for a in aliases if contains(a, q)]
            overlap = words & set(terms(" ".join([note["title"], *aliases])))
            if not matches and len(overlap) < 2:
                continue
            length_penalty = 1.5 * (.25 + .75 * length / self.average)
            score = sum(self.idf[w] * counts[w] * 2.5 / (counts[w] + length_penalty)
                        for w in words if w in counts)
            specificity = 0
            if matches:
                # An issuer-independent concept should outrank the investor's name
                # in queries such as "How does Peter Lynch evaluate cyclicals?"
                specificity = 1 if set(matches) <= {"peter lynch", "lynch approach"} else 2
            ranked.append((specificity, score, note))
        ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [record(n["id"], n["title"], n["text"], n["source"])
                for exact, score, n in ranked[:3]
                if exact == ranked[0][0] and score >= .45 * ranked[0][1]]


def _local_request(path, payload):
    port_text = os.environ.get("LYNCH_OLLAMA_PORT", "11434")
    if not re.fullmatch(r"[0-9]{1,5}", port_text) or not 1 <= int(port_text) <= 65535:
        raise ValueError("LYNCH_OLLAMA_PORT must be a port number from 1 to 65535")
    connection = HTTPConnection("127.0.0.1", int(port_text), timeout=40)
    try:
        connection.request("POST", path, json.dumps(payload), {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"Ollama returned HTTP {response.status}")
        body = response.read(2_000_001)
        if len(body) > 2_000_000:
            raise ValueError("Ollama response exceeded the size limit")
        return json.loads(body)
    finally:
        connection.close()


def local_generation(model, question, packet):
    """The model composes a brief by selecting whole, cited evidence sentences."""
    if (not re.fullmatch(r"[A-Za-z0-9._:/-]{1,120}", model) or "cloud" in model.lower()):
        raise ValueError("Choose an installed local Ollama model")
    info = _local_request("/api/show", {"model": model})
    if not isinstance(info, dict) or info.get("remote_host") or info.get("remote_model") or not info.get("model_info"):
        raise ValueError("Ollama did not identify a locally installed model")
    ids = list(range(1, len(packet.pieces) + 1))
    schema = {
        "type": "object", "additionalProperties": False, "required": ["sentences"],
        "properties": {"sentences": {
            "type": "array", "minItems": 1, "maxItems": min(max(4, len(packet.required_positions)), len(ids)),
            "items": {"type": "integer", "enum": ids},
        }},
    }
    prompt = {"question": question, "required_sentence_ids": packet.required_positions, "evidence": [
        {"sentence": i, "text": sentence} for i, (_, sentence) in zip(ids, packet.pieces)]}
    options = {"temperature": 0, "num_predict": 80}
    allocated = os.environ.get("SLURM_CPUS_PER_TASK", "")
    if re.fullmatch(r"[1-9][0-9]{0,4}", allocated):
        options["num_thread"] = int(allocated)
    response = _local_request("/api/chat", {
        "model": model, "stream": False, "format": schema,
        "options": options,
        "messages": [
            {"role": "system", "content": 'Answer the question by selecting the most relevant evidence sentences. Return JSON {"sentences":[1,2]} using available integer IDs in order of relevance. Include EVERY required_sentence_id. Add the most relevant supporting evidence if space permits.'},
            {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
        ],
    })
    return json.loads(response["message"]["content"])


class LynchAssistant:
    """Connect the fitted retriever and optional generator to the answer harness."""

    def __init__(self, notes_path=NOTES, workbook=None):
        self.index = NoteIndex(notes_path)
        if workbook is not None:
            from workbook_index import WorkbookIndex
            workbook = workbook if isinstance(workbook, WorkbookIndex) else WorkbookIndex(workbook)
        self.workbook = workbook
        self.harness = AnswerHarness(self.index, workbook)

    def ask(self, question, stock_evidence=None, universe=(), model=None, observer=None):
        return self.harness.answer(question, stock_evidence, universe, model, local_generation, observer)

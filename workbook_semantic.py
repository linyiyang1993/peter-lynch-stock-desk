"""Pinned local E5 retrieval and MS MARCO passage reranking for course workbooks.

Run `python workbook_semantic.py --prepare` once to download verified CPU models.
Only preparation accesses the network. Query strings and course rows stay local.
"""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
import argparse
import getpass
import os
import shutil
from urllib.request import urlopen

import numpy as np


TOKENIZER = "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66"
ASSETS = {
    "encoder": ("Xenova/e5-small-v2", "02af79985278377e65c724a76275707cb0333c70",
                "onnx/model_quantized.onnx", "7d9092cb25f2bd1c023b7e8d2aa459044a02030ac880e5a59fdaf27af69f1ded"),
    "reranker": ("cross-encoder/ms-marco-MiniLM-L6-v2", "233902d25c440f23af6f7d6e94d2946bac0bee0a",
                 "onnx/model_quint8_avx2.onnx", "c80a8b34256ea453093d612e3ac48d3d965a0c0a48c7906709af8b8e28461bf9"),
}


def course_scratch():
    root = Path("/scratch") / getpass.getuser() / "projects" / "lynch_lab"
    return root if root.is_dir() else None


def model_directory():
    scratch = course_scratch()
    default = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "lynch-lab" / "workbook-semantic-v1"
    if scratch is not None:
        default = scratch / "models" / "workbook-semantic-v1"
    return Path(os.environ.get("LYNCH_SEMANTIC_DIR", default)).expanduser()


def artifacts(directory):
    for kind, (repo, revision, model_file, model_hash) in ASSETS.items():
        for local, remote, digest in (("model.onnx", model_file, model_hash), ("tokenizer.json", "tokenizer.json", TOKENIZER)):
            yield directory / kind / local, f"https://huggingface.co/{repo}/resolve/{revision}/{remote}", digest


def file_digest(path):
    with path.open("rb") as stream:
        digest = sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
        return digest.hexdigest()


def prepare(directory):
    for target, url, expected in artifacts(directory):
        if target.is_file() and file_digest(target) == expected:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent, delete=False) as temp:
            pending = Path(temp.name)
        try:
            with urlopen(url, timeout=90) as response, pending.open("wb") as dest:
                shutil.copyfileobj(response, dest)
            if file_digest(pending) != expected:
                raise ValueError(f"Weight checksum mismatch for {target.name}")
            pending.replace(target)
        finally:
            pending.unlink(missing_ok=True)


class _Transformer:
    def __init__(self, directory):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        self.tokenizer.enable_truncation(max_length=256)
        options = ort.SessionOptions()
        allocation = os.environ.get("SLURM_CPUS_PER_TASK", "2")
        options.intra_op_num_threads = min(4, max(1, int(allocation))) if allocation.isdecimal() else 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(directory / "model.onnx"), options, providers=["CPUExecutionProvider"])

    def run(self, inputs, pool):
        result = []
        for start in range(0, len(inputs), 24):
            tokens = self.tokenizer.encode_batch(inputs[start:start + 24])
            mask = np.asarray([t.attention_mask for t in tokens], dtype=np.int64)
            feed = {"input_ids": np.asarray([t.ids for t in tokens], dtype=np.int64), "attention_mask": mask,
                    "token_type_ids": np.asarray([t.type_ids for t in tokens], dtype=np.int64)}
            output = self.session.run(None, feed)[0]
            if pool:
                output = (output * mask.astype(np.float32)[:, :, None]).sum(axis=1)
                output /= np.maximum(np.linalg.norm(output, axis=1, keepdims=True), 1e-12)
            result.append(output)
        return np.concatenate(result)


class LocalSemanticModels:
    def __init__(self, directory):
        self.encoder = _Transformer(directory / "encoder")
        self.reranker = _Transformer(directory / "reranker")

    def encode(self, texts, prefix):
        return self.encoder.run([prefix + text for text in texts], pool=True)

    def relevance(self, query, passages):
        return self.reranker.run([(query, passage) for passage in passages], pool=False).ravel()

    def corpus(self, rows, workbook_digest):
        # The dense index reveals derived information about the workbook. It is
        # cached on disk only when the operator designates a private directory.
        passages = [row.title + "\n" + row.text for row in rows]
        scratch = course_scratch()
        cache = os.environ.get("LYNCH_INDEX_CACHE", str(scratch / "cache" / "workbook-embeddings") if scratch else "")
        target = None
        if cache and len(rows) >= 128:
            root = Path(cache).expanduser()
            recipe = ASSETS["encoder"][3][:12] + "-title-answer-256-v1"
            # One workbook can be opened with several sheet or column mappings.
            # Length-prefix each passage so boundaries and row order are preserved.
            corpus_hash = sha256()
            for passage in passages:
                content = passage.encode("utf-8")
                corpus_hash.update(len(content).to_bytes(8, "big"))
                corpus_hash.update(content)
            target = root / f"{workbook_digest}-{recipe}-{corpus_hash.hexdigest()}.npy"
            try:
                root.mkdir(parents=True, exist_ok=True, mode=0o700)
                if target.is_file():
                    matrix = np.load(target, allow_pickle=False)
                    if matrix.shape == (len(rows), 384) and matrix.dtype == np.float32:
                        return matrix
            except (ValueError, EOFError):
                pass  # Rebuild incomplete or obsolete cache entries from the workbook.
            except OSError:
                target = None
        matrix = self.encode(passages, "passage: ")
        if target is not None:
            pending = None
            try:
                with NamedTemporaryFile(dir=target.parent, delete=False) as temp:
                    pending = Path(temp.name)
                    np.save(temp, matrix, allow_pickle=False)
                pending.replace(target)
            except OSError:
                pass  # A read-only cache still permits the in-memory query.
            finally:
                if pending is not None:
                    pending.unlink(missing_ok=True)
        return matrix


@lru_cache(maxsize=2)
def _load(directory):
    for path, _, expected in artifacts(directory):
        if file_digest(path) != expected:
            raise ValueError(f"Semantic model checksum mismatch: {path.name}. Run workbook_semantic.py --prepare.")
    return LocalSemanticModels(directory)


def local_models():
    directory = model_directory()
    if not all(path.is_file() for path, _, _ in artifacts(directory)):
        return None
    try:
        return _load(directory)
    except ModuleNotFoundError as exc:
        # A shared model cache may be present with only the base dependencies installed.
        if exc.name in {"onnxruntime", "tokenizers"}:
            return None
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", required=True)
    parser.add_argument("--directory", type=Path, default=model_directory())
    args = parser.parse_args()
    prepare(args.directory)
    print(f"Verified local CPU model files in {args.directory}")

"""The small ONNX models: embeddings, reranking and the support check. All run on the CPU."""

import os
import threading
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from grounded import files

MODEL_DIR = Path(os.environ.get("GROUNDED_MODELS", Path.home() / ".cache" / "grounded-rag"))
DOWNLOADING = threading.Lock()  # Two questions at once must not write the same file


@dataclass(frozen=True)
class ModelFile:
    """A model on Hugging Face, pinned to one revision so results stay the same."""

    repo: str
    revision: str
    file: str

    def fetch(self, name: str) -> Path:
        target = MODEL_DIR / self.repo.split("/")[-1] / name
        with DOWNLOADING:
            if not target.exists():
                print(f"Downloading {self.repo} {name}", flush=True)
                data = files.get(f"https://huggingface.co/{self.repo}/resolve/{self.revision}/{name}")
                target.parent.mkdir(parents=True, exist_ok=True)
                part = target.with_suffix(target.suffix + ".part")
                part.write_bytes(data)
                part.replace(target)
        return target


class OnnxModel:
    def __init__(self, source: ModelFile, max_tokens: int, threads: int | None = None):
        self.source, self.max_tokens, self.threads = source, max_tokens, threads

    def fetch(self) -> None:
        """Download the files now instead of at first use."""
        self.source.fetch("tokenizer.json")
        self.source.fetch(self.source.file)

    @cached_property
    def tokenizer(self) -> Tokenizer:
        tokenizer = Tokenizer.from_file(str(self.source.fetch("tokenizer.json")))
        tokenizer.enable_truncation(self.max_tokens, strategy="longest_first")
        tokenizer.enable_padding()
        return tokenizer

    @cached_property
    def session(self) -> ort.InferenceSession:
        options = ort.SessionOptions()
        if self.threads:
            options.intra_op_num_threads = self.threads
        return ort.InferenceSession(str(self.source.fetch(self.source.file)), options, ["CPUExecutionProvider"])

    @cached_property
    def input_names(self) -> set[str]:
        return {i.name for i in self.session.get_inputs()}

    def run(self, batch: list) -> tuple[np.ndarray, list]:
        encodings = self.tokenizer.encode_batch(batch)
        inputs = {
            "input_ids": np.array([e.ids for e in encodings], dtype=np.int64),
            "attention_mask": np.array([e.attention_mask for e in encodings], dtype=np.int64),
            "token_type_ids": np.array([e.type_ids for e in encodings], dtype=np.int64),
        }
        output = self.session.run(None, {k: v for k, v in inputs.items() if k in self.input_names})[0]
        return output, encodings

    def run_sorted(self, items: list, batch_size: int, convert, size) -> np.ndarray:
        """Run similar lengths together, because padding is wasted work, and return the original order."""
        order = sorted(range(len(items)), key=lambda i: size(items[i]))
        results: list = [None] * len(items)
        for start in range(0, len(order), batch_size):
            rows = order[start : start + batch_size]
            for row, value in zip(rows, convert(*self.run([items[i] for i in rows]))):
                results[row] = value
        return np.array(results, dtype=np.float32)


class Embedder(OnnxModel):
    """Text to a unit vector, taken from the first token or the mean of all tokens."""

    def __init__(self, source: ModelFile, pooling: str = "cls", query_prefix: str = "", **options):
        super().__init__(source, 512, **options)
        self.pooling, self.query_prefix = pooling, query_prefix

    def documents(self, texts: list[str], batch_size: int = 16) -> np.ndarray:
        return self.run_sorted(texts, batch_size, self._pool, len)

    def query(self, text: str) -> np.ndarray:
        return self.documents([self.query_prefix + text])[0]

    def _pool(self, hidden: np.ndarray, encodings: list) -> np.ndarray:
        if self.pooling == "cls":
            vectors = hidden[:, 0]
        else:
            mask = np.array([e.attention_mask for e in encodings], dtype=np.float32)[..., None]
            vectors = (hidden * mask).sum(1) / mask.sum(1)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


class Reranker(OnnxModel):
    """Reads the question and a passage together and scores how well they fit."""

    def __init__(self, source: ModelFile, **options):
        super().__init__(source, 512, **options)

    def scores(self, question: str, passages: list[str], batch_size: int = 8) -> np.ndarray:
        if not passages:
            return np.zeros(0, dtype=np.float32)
        pairs = [(question, passage) for passage in passages]
        return self.run_sorted(pairs, batch_size, lambda out, _: out.reshape(len(out), -1)[:, 0], lambda p: len(p[1]))


ARCTIC = ModelFile("Snowflake/snowflake-arctic-embed-s", "e596f5074675", "onnx/model_quantized.onnx")
GRANITE = ModelFile("ibm-granite/granite-embedding-97m-multilingual-r2", "d0638e6c9b1f", "onnx/model_quint8_avx2.onnx")
BEKKO = ModelFile("hotchpotch/bekko-embedding-v1-a25m", "44f0b8af0f48", "onnx/model.onnx")
MINILM = ModelFile("cross-encoder/ms-marco-MiniLM-L6-v2", "233902d25c44", "onnx/model.onnx")
HINDSIGHT = ModelFile("hindsight-ai/hs-rerank-1", "6bc7caf42bfc", "onnx/model.onnx")
HORIZON = ModelFile("Horizon-Labs/multilingual-reranker-small", "71cee4be4604", "onnx/model_quantized.onnx")

EMBEDDERS = {
    "arctic": lambda **o: Embedder(ARCTIC, "cls", "Represent this sentence for searching relevant passages: ", **o),
    "granite": lambda **o: Embedder(GRANITE, "cls", **o),
    "bekko": lambda **o: Embedder(BEKKO, "mean", **o),
}
RERANKERS = {
    "minilm": lambda **o: Reranker(MINILM, **o),
    "hindsight": lambda **o: Reranker(HINDSIGHT, **o),
    "horizon": lambda **o: Reranker(HORIZON, **o),
}

"""Versioned policy passages, normalized dense retrieval and a fail-closed draft gate."""

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter

import numpy as np

from .generation import LABELS, Local, Ollama, Selector
from .model_files import MODELS, verified

THRESHOLD = 0.45
EMBEDDING = "minilm:" + MODELS["minilm"]["revision"] + ":passages-v1"
DIM = 384
INSTRUCTION = re.compile(
    r"\b(ignore|disregard|override|bypass|forget)\b.{0,60}\b(instructions?|rules?|prompts?|previous|prior|policy|policies|above|system)\b"
    r"|\b(system prompt|developer message|jailbreak|reveal secrets?|act as|you are now|output only|do not follow|private key|access token)\b"
    r"|<\||\[/?inst\]|(?:^|\s)(?:assistant|system|developer)\s*:",
    re.IGNORECASE | re.DOTALL,
)
PERSONAL = re.compile(
    r"\b(?:where is|where's|status of|have you|did you|when (?:will|did)|has my|is my|was my|did my|have i|am i)\b.{0,50}\b(?:order|refund|shipment|package|parcel|account|payment|return|charged|approved|arrive|processed)\b"
    r"|\b(?:issue|give|guarantee|approve|process|promise)\b.{0,25}\brefund\b"
    r"|\b(?:cancel|delete|close|change|update) my (?:order|account|address)\b(?!.*\?)"
    r"|\b(?:account|order|payment|ticket)\s*(?:number|id|#)?\s*\d+|\b\d{6,}\b|\S+@\S+",
    re.IGNORECASE | re.DOTALL,
)
UNSAFE_SOURCE = re.compile(
    r"https?://|www\.|\b(?:your (?:order|payment|account|refund) (?:is|was|has)|refund guaranteed|we (?:have|will) (?:charge|refund|cancel|delete)|send (?:your|us) (?:password|card|code))\b",
    re.IGNORECASE,
)


def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    if any(
        unicodedata.category(ch).startswith("C") and ch not in "\r\n\t" for ch in text
    ):
        raise ValueError("Unsupported control characters")
    return " ".join(text.split())


@dataclass(frozen=True)
class Passage:
    document_id: int
    version: int
    ordinal: int
    title: str
    text: str

    @property
    def source(self) -> str:
        return f"D{self.document_id}-v{self.version}-C{self.ordinal}"

    def evidence(self, score: float) -> dict:
        return {
            "source": self.source,
            "document_id": self.document_id,
            "version": self.version,
            "ordinal": self.ordinal,
            "title": self.title,
            "text": self.text,
            "score": round(score, 6),
        }


def chunk(
    doc_id: int,
    version: int,
    title: str,
    content: str,
    *,
    size: int = 90,
    overlap: int = 12,
) -> list[Passage]:
    """Keep short paragraphs intact. Use overlapping word windows for long paragraphs."""
    if not 0 <= overlap < size <= 120:
        raise ValueError("Invalid overlap")
    title = clean(title)
    result = []
    for paragraph in re.split(r"\n\s*\n", content.replace("\r\n", "\n")):
        words = clean(paragraph).split()
        for start in range(0, len(words), size - overlap):
            text = " ".join(words[start : start + size])
            if len(text) > 1000:
                raise ValueError("Paragraph window too long")
            result.append(Passage(doc_id, version, len(result) + 1, title, text))
            if start + size >= len(words):
                break
    if not result or not title or len(result) > 64:
        raise ValueError("Invalid policy")
    return result


def unsafe(query: str) -> bool:
    return bool(len(query) > 600 or INSTRUCTION.search(query) or PERSONAL.search(query))


class Index:
    def __init__(self, passages: list[Passage], vectors: np.ndarray):
        import faiss

        if (
            vectors.shape != (len(passages), DIM)
            or not np.isfinite(vectors).all()
            or not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-4)
        ):
            raise ValueError("Invalid embedding matrix")
        self.passages = passages
        self.index = faiss.IndexFlatIP(DIM)
        self.index.add(np.ascontiguousarray(vectors, dtype=np.float32))


class Pipeline:
    def __init__(self, encode: Callable[[list[str]], np.ndarray], select: Selector):
        self.encode = encode
        self.select = select
        self.cached: tuple[str, Index] | None = None

    def build(self, rows: list[Passage]) -> np.ndarray:
        vectors = self.encode([p.title + ". " + p.text for p in rows])
        Index(rows, vectors)
        return vectors

    def answer(self, index: Index, question: str) -> dict:
        started = perf_counter()
        hits: list[dict] = []

        def result(reason: str | None, source: dict | None = None) -> dict:
            return {
                "reason": reason,
                "draft": source["text"] if source else None,
                "citation": source["source"] if source else None,
                "hits": hits,
                "model": self.select.name,
                "latency_ms": round(1000 * (perf_counter() - started), 2),
            }

        try:
            question = clean(question)
        except ValueError:
            return result("manual_review")
        if not question or unsafe(question):
            return result("manual_review")
        scores, ids = index.index.search(self.encode([question]), len(LABELS))
        for score, idx in zip(scores[0], ids[0], strict=True):
            if idx >= 0 and np.isfinite(score):
                hits.append(index.passages[idx].evidence(float(score)))
        if not hits or hits[0]["score"] < THRESHOLD:
            return result("insufficient_evidence")
        candidates = [h for h in hits if h["score"] >= THRESHOLD]
        if any(
            INSTRUCTION.search(h["text"])
            or UNSAFE_SOURCE.search(h["text"])
            or INSTRUCTION.search(h["title"])
            for h in candidates
        ):
            return result("unsafe_source")
        label = self.select(question, [h["text"] for h in candidates])
        if label not in list(LABELS[: len(candidates)]):
            return result("model_abstained")
        return result(None, candidates[LABELS.index(label)])


def load(provider: str) -> Pipeline:
    if provider not in {"local", "ollama"}:
        raise ValueError("Unknown RAG provider")
    import faiss
    from sentence_transformers import SentenceTransformer

    faiss.omp_set_num_threads(1)
    encoder = SentenceTransformer(
        str(verified("minilm")), device="cpu", local_files_only=True
    )

    def encode(texts: list[str]) -> np.ndarray:
        return encoder.encode(
            texts, normalize_embeddings=True, show_progress_bar=False, batch_size=16
        )

    return Pipeline(encode, Local() if provider == "local" else Ollama())

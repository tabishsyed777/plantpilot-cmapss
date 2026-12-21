"""Hybrid retrieval: BM25 + dense embeddings fused with reciprocal rank fusion."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .chunk import Chunk
from .embed import Embedder

_TOKEN = re.compile(r"[a-z0-9]+")
_RRF_K = 60


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def _indexed_text(chunk: Chunk) -> str:
    """Text used for retrieval: include title and section for context."""
    return f"{chunk.title} {chunk.section} {chunk.text}"


class BM25:
    """Okapi BM25 over a small in-memory corpus."""

    def __init__(self, tokenized_docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.doc_freqs = [Counter(doc) for doc in tokenized_docs]
        self.doc_len = np.array([len(doc) for doc in tokenized_docs], dtype=float)
        self.avgdl = float(self.doc_len.mean()) if len(tokenized_docs) else 0.0
        df: Counter = Counter()
        for freqs in self.doc_freqs:
            df.update(freqs.keys())
        n = len(tokenized_docs)
        self.idf = {
            term: math.log(1.0 + (n - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def scores(self, query_tokens: list[str]) -> np.ndarray:
        scores = np.zeros(len(self.doc_freqs), dtype=float)
        for term in query_tokens:
            idf = self.idf.get(term)
            if idf is None:
                continue
            for i, freqs in enumerate(self.doc_freqs):
                tf = freqs.get(term, 0)
                if not tf:
                    continue
                denom = tf + self.k1 * (
                    1 - self.b + self.b * self.doc_len[i] / max(self.avgdl, 1e-9)
                )
                scores[i] += idf * tf * (self.k1 + 1) / denom
        return scores


@dataclass
class RetrievedChunk:
    chunk_id: str
    doc_id: str
    title: str
    section: str
    text: str
    citation: str
    score: float
    tags: list[str]
    source_type: str
    source: str
    dense_rank: int | None = None
    bm25_rank: int | None = None
    dense_score: float = 0.0
    bm25_score: float = 0.0

    def as_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "title": self.title,
            "section": self.section,
            "citation": self.citation,
            "score": round(self.score, 5),
            "dense_rank": self.dense_rank,
            "bm25_rank": self.bm25_rank,
            "source_type": self.source_type,
            "tags": self.tags,
        }


class HybridIndex:
    """FAISS (or numpy) dense index + BM25, combined with RRF."""

    def __init__(self, chunks: list[Chunk], embedder: Embedder,
                 dense_vectors: np.ndarray, bm25: BM25):
        self.chunks = chunks
        self.embedder = embedder
        self.dense_vectors = np.asarray(dense_vectors, dtype=np.float32)
        self.bm25 = bm25
        self._faiss = None
        self._build_faiss()

    def _build_faiss(self) -> None:
        try:
            import faiss

            index = faiss.IndexFlatIP(self.dense_vectors.shape[1])
            index.add(self.dense_vectors)
            self._faiss = index
        except Exception:
            self._faiss = None

    @property
    def backend(self) -> str:
        return "faiss" if self._faiss is not None else "numpy"

    @classmethod
    def build(cls, chunks: list[Chunk]) -> HybridIndex:
        texts = [_indexed_text(c) for c in chunks]
        embedder = Embedder()
        dense = embedder.fit_transform(texts)
        bm25 = BM25([tokenize(t) for t in texts])
        return cls(chunks, embedder, dense, bm25)

    def _dense_scores(self, query: str) -> np.ndarray:
        vector = self.embedder.transform([query]).astype(np.float32)
        if self._faiss is not None:
            scores, labels = self._faiss.search(vector, len(self.chunks))
            # FAISS returns results sorted by similarity, not by index.
            out = np.zeros(len(self.chunks), dtype=float)
            out[labels[0]] = scores[0]
            return out
        return (self.dense_vectors @ vector[0]).astype(float)

    def search(self, query: str, k: int = 5, alpha: float = 0.5) -> list[RetrievedChunk]:
        """Hybrid search. ``alpha=1`` is dense-only, ``alpha=0`` BM25-only."""
        k = min(k, len(self.chunks))
        dense_scores = self._dense_scores(query)
        bm25_scores = self.bm25.scores(tokenize(query))

        dense_order = np.argsort(-dense_scores)
        dense_rank = {int(i): r + 1 for r, i in enumerate(dense_order)}

        bm25_order = [int(i) for i in np.argsort(-bm25_scores) if bm25_scores[i] > 0]
        bm25_rank = {i: r + 1 for r, i in enumerate(bm25_order)}

        fused: list[tuple[float, int]] = []
        for i in range(len(self.chunks)):
            dr = dense_rank.get(i)
            br = bm25_rank.get(i)
            score = 0.0
            if dr is not None:
                score += alpha / (_RRF_K + dr)
            if br is not None:
                score += (1 - alpha) / (_RRF_K + br)
            if score > 0:
                fused.append((score, i))
        fused.sort(reverse=True)

        results: list[RetrievedChunk] = []
        for score, i in fused[:k]:
            chunk = self.chunks[i]
            results.append(
                RetrievedChunk(
                    chunk_id=chunk.chunk_id,
                    doc_id=chunk.doc_id,
                    title=chunk.title,
                    section=chunk.section,
                    text=chunk.text,
                    citation=chunk.citation,
                    score=float(score),
                    tags=chunk.tags,
                    source_type=chunk.source_type,
                    source=chunk.source,
                    dense_rank=dense_rank.get(i),
                    bm25_rank=bm25_rank.get(i),
                    dense_score=float(dense_scores[i]),
                    bm25_score=float(bm25_scores[i]),
                )
            )
        return results

    # -- persistence -------------------------------------------------------
    def save(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "chunks.json").write_text(
            json.dumps([c.as_dict() for c in self.chunks], indent=2)
        )
        np.save(directory / "dense.npy", self.dense_vectors)
        self.embedder.save(directory / "embedder.joblib")
        (directory / "meta.json").write_text(
            json.dumps({"backend": self.backend, "n_chunks": len(self.chunks)}, indent=2)
        )

    @classmethod
    def load(cls, directory: Path) -> HybridIndex:
        chunks = [Chunk.from_dict(p) for p in json.loads((directory / "chunks.json").read_text())]
        dense = np.load(directory / "dense.npy")
        embedder = Embedder.load(directory / "embedder.joblib")
        bm25 = BM25([tokenize(_indexed_text(c)) for c in chunks])
        return cls(chunks, embedder, dense, bm25)

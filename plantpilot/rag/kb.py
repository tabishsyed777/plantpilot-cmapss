"""High-level knowledge base facade used by the diagnosis agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .. import config
from .chunk import Chunk, chunk_document
from .corpus import Document, load_documents
from .index import HybridIndex, RetrievedChunk


@dataclass
class CitationCheck:
    cited: list[str]
    valid: list[str] = field(default_factory=list)
    invalid: list[str] = field(default_factory=list)   # cite a chunk not retrieved
    unknown: list[str] = field(default_factory=list)   # not in the corpus at all

    @property
    def ok(self) -> bool:
        return not self.invalid and not self.unknown


class KnowledgeBase:
    def __init__(self, index: HybridIndex, documents: list[Document] | None = None):
        self.index = index
        self.documents = documents or []
        self._by_id = {c.chunk_id: c for c in index.chunks}

    # -- construction ------------------------------------------------------
    @classmethod
    def build(cls, kb_dir: Path | None = None, out_dir: Path | None = None) -> KnowledgeBase:
        documents = load_documents(kb_dir)
        if not documents:
            raise FileNotFoundError(f"no knowledge-base documents in {kb_dir or config.KB_DIR}")
        chunks: list[Chunk] = []
        for doc in documents:
            chunks.extend(chunk_document(doc))
        index = HybridIndex.build(chunks)
        kb = cls(index, documents)
        kb.save(out_dir)
        return kb

    @classmethod
    def load(cls, directory: Path | None = None) -> KnowledgeBase:
        directory = directory or config.RAG_DIR
        index = HybridIndex.load(directory)
        kb = cls(index)
        # documents are re-read so citations can show provenance
        try:
            kb.documents = load_documents()
        except Exception:
            kb.documents = []
        return kb

    @classmethod
    def load_or_build(cls, directory: Path | None = None) -> KnowledgeBase:
        directory = directory or config.RAG_DIR
        if (directory / "chunks.json").exists():
            return cls.load(directory)
        return cls.build(out_dir=directory)

    def save(self, directory: Path | None = None) -> None:
        self.index.save(directory or config.RAG_DIR)

    # -- queries -----------------------------------------------------------
    def search(self, query: str, k: int = 5, alpha: float = 0.5) -> list[RetrievedChunk]:
        return self.index.search(query, k=k, alpha=alpha)

    def get(self, chunk_id: str) -> Chunk | None:
        return self._by_id.get(chunk_id)

    def validate_citations(self, cited_ids: list[str],
                           retrieved: list[RetrievedChunk]) -> CitationCheck:
        """A citation is valid only if the chunk was actually retrieved."""
        retrieved_ids = {r.chunk_id for r in retrieved}
        check = CitationCheck(cited=list(cited_ids))
        for cid in cited_ids:
            if cid not in self._by_id:
                check.unknown.append(cid)
            elif cid in retrieved_ids:
                check.valid.append(cid)
            else:
                check.invalid.append(cid)
        return check

    def stats(self) -> dict:
        return {
            "documents": len(self.documents) or len({c.doc_id for c in self.index.chunks}),
            "chunks": len(self.index.chunks),
            "backend": self.index.backend,
            "source_types": sorted({c.source_type for c in self.index.chunks}),
        }

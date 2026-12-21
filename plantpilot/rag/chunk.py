"""Heading-aware chunking with sentence-level splitting and overlap."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .corpus import Document

_MAX_CHARS = 800
_OVERLAP = 120
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    section: str
    text: str
    tags: list[str]
    source_type: str
    source: str

    @property
    def citation(self) -> str:
        return f"{self.doc_id} §{self.section}"

    def as_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "title": self.title,
            "section": self.section,
            "text": self.text,
            "tags": self.tags,
            "source_type": self.source_type,
            "source": self.source,
            "citation": self.citation,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> Chunk:
        payload = dict(payload)
        payload.pop("citation", None)
        return cls(**payload)


def _split_long(text: str, max_chars: int, overlap: int) -> list[str]:
    """Split a long paragraph into sentence groups with a small overlap."""
    sentences = _SENTENCE.split(text)
    pieces: list[str] = []
    current = ""
    for sentence in sentences:
        if current and len(current) + 1 + len(sentence) > max_chars:
            pieces.append(current.strip())
            tail = current[-overlap:] if overlap else ""
            current = (tail + " " + sentence).strip()
        else:
            current = f"{current} {sentence}".strip()
    if current:
        pieces.append(current.strip())
    return pieces


def chunk_document(doc: Document, max_chars: int = _MAX_CHARS,
                   overlap: int = _OVERLAP) -> list[Chunk]:
    """Split by markdown headings, then by size, preserving the section path."""
    sections: list[tuple[str, list[str]]] = []
    heading = "Overview"
    buffer: list[str] = []
    for line in doc.text.splitlines():
        if line.startswith("#"):
            if buffer and "\n".join(buffer).strip():
                sections.append((heading, buffer))
            heading = line.lstrip("#").strip()
            buffer = []
        else:
            buffer.append(line)
    if buffer and "\n".join(buffer).strip():
        sections.append((heading, buffer))

    chunks: list[Chunk] = []
    index = 0
    for section, lines in sections:
        paragraph = "\n".join(lines).strip()
        if not paragraph:
            continue
        for piece in _split_long(paragraph, max_chars, overlap):
            chunks.append(
                Chunk(
                    chunk_id=f"{doc.doc_id}#{index}",
                    doc_id=doc.doc_id,
                    title=doc.title,
                    section=section,
                    text=piece,
                    tags=list(doc.tags),
                    source_type=doc.source_type,
                    source=doc.source,
                )
            )
            index += 1
    return chunks

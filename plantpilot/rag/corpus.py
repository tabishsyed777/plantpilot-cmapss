"""Markdown corpus loading with a tiny front-matter parser."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .. import config


@dataclass
class Document:
    doc_id: str
    title: str
    text: str
    source_type: str = "synthetic"   # synthetic | public_reference
    source: str = ""
    tags: list[str] = field(default_factory=list)
    path: str = ""


def parse_front_matter(raw: str) -> tuple[dict, str]:
    """Parse a leading ``---`` block of ``key: value`` lines (no YAML dep)."""
    if not raw.startswith("---"):
        return {}, raw
    lines = raw.splitlines()
    meta: dict[str, str] = {}
    end = None
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            end = i
            break
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    if end is None:
        return {}, raw
    body = "\n".join(lines[end + 1:]).lstrip("\n")
    return meta, body


def load_documents(kb_dir: Path | None = None) -> list[Document]:
    kb_dir = kb_dir or config.KB_DIR
    docs: list[Document] = []
    for path in sorted(kb_dir.glob("*.md")):
        meta, body = parse_front_matter(path.read_text(encoding="utf-8"))
        doc_id = meta.get("doc_id", path.stem)
        tags = [t.strip() for t in meta.get("tags", "").split(",") if t.strip()]
        docs.append(
            Document(
                doc_id=doc_id,
                title=meta.get("title", path.stem.replace("-", " ").title()),
                text=body,
                source_type=meta.get("source_type", "synthetic"),
                source=meta.get("source", ""),
                tags=tags,
                path=str(path),
            )
        )
    return docs

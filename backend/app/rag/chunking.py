from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TextChunk:
    chunk_id: str
    index: int
    text: str
    sha256: str


def chunk_approved_text(
    sop_id: str,
    revision: str,
    text: str,
    *,
    max_chars: int = 2_000,
    overlap_chars: int = 200,
) -> tuple[TextChunk, ...]:
    """Create deterministic paragraph-aware chunks for an approved SOP revision."""
    if not 200 <= max_chars <= 10_000:
        raise ValueError("max_chars must be between 200 and 10000")
    if not 0 <= overlap_chars < max_chars:
        raise ValueError("overlap_chars must be smaller than max_chars")
    normalized = re.sub(r"[ \t]+", " ", text.replace("\r\n", "\n").strip())
    if not normalized:
        raise ValueError("SOP text must not be empty")
    paragraphs = [item.strip() for item in re.split(r"\n\s*\n", normalized) if item.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        remaining = paragraph
        while remaining:
            available = max_chars - len(current) - (2 if current else 0)
            if available <= 0:
                chunks.append(current)
                current = current[-overlap_chars:] if overlap_chars else ""
                continue
            piece = remaining[:available]
            current = f"{current}\n\n{piece}" if current else piece
            remaining = remaining[len(piece):]
            if len(current) >= max_chars:
                chunks.append(current)
                current = current[-overlap_chars:] if overlap_chars else ""
    if current and (not chunks or current != chunks[-1]):
        chunks.append(current)
    result = []
    for index, chunk in enumerate(chunks):
        digest = hashlib.sha256(chunk.encode("utf-8")).hexdigest()
        result.append(
            TextChunk(
                chunk_id=f"{sop_id}@{revision}#chunk-{index:04d}",
                index=index,
                text=chunk,
                sha256=digest,
            )
        )
    return tuple(result)

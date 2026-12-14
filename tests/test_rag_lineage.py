from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from backend.app.rag.chunking import chunk_approved_text
from backend.app.rag.qdrant_store import QdrantEvidenceStore


def test_chunking_is_deterministic_and_revision_bound() -> None:
    text = ("First approved paragraph. " * 30) + "\n\n" + (
        "Second approved paragraph. " * 30
    )
    first = chunk_approved_text("SOP-1", "rev-1", text, max_chars=300, overlap_chars=30)
    second = chunk_approved_text("SOP-1", "rev-1", text, max_chars=300, overlap_chars=30)
    assert first == second
    assert len(first) > 1
    assert first[0].chunk_id == "SOP-1@rev-1#chunk-0000"
    assert all(len(chunk.text) <= 300 for chunk in first)


def test_qdrant_writes_index_and_corpus_lineage(tmp_path: Path) -> None:
    store = QdrantEvidenceStore(
        tmp_path / "qdrant",
        embedding_model="test-embedder",
        text_embedder=lambda _: [1.0, 0.0],
    )
    store.upsert_sop(
        "SOP-1",
        "Inspect the gauge.",
        "basin-a",
        "city-a",
        "rev-1",
        datetime(2025, 1, 1, tzinfo=timezone.utc),
        None,
        "policy://sop-1/rev-1",
        "policy-owner",
        "a" * 64,
        ["Inspect the gauge."],
        [1.0, 0.0],
        point_external_id="SOP-1@rev-1#chunk-0000",
        chunk_index=0,
        chunk_sha256="b" * 64,
    )
    status = store.index_status()
    store.close()
    assert status["embedding_model"] == "test-embedder"
    assert status["collections"]["domain_sops"]["vector_dimension"] == 2
    corpus = json.loads(
        (tmp_path / "qdrant" / "corpus_manifest.json").read_text(encoding="utf-8")
    )
    assert corpus["entries"][0]["content_sha256"] == "a" * 64

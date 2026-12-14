from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from backend.app.rag import presentation
from backend.app.rag.chunking import chunk_approved_text
from backend.app.rag.presentation import (
    PresentationCache,
    PresentationSpec,
    PresentationText,
    present_scoped_evidence,
)
from backend.app.rag.qdrant_store import QdrantEvidenceStore
from backend.app.release import ReleaseRuntime
from backend.app.schemas import EvidenceSearchRequest
from hydroshield.release_bundle import ReleaseValidation


@pytest.fixture
def corpus(tmp_path: Path):
    store = QdrantEvidenceStore(":memory:", text_embedder=lambda _: [1.0, 0.0])
    effective_from = datetime(2028, 1, 1, tzinfo=UTC)
    effective_to = datetime(2028, 12, 31, tzinfo=UTC)
    policy_text = "Synthetic review record. Rainfall: 1.25 mm. Coverage: one cell."
    chunk, = chunk_approved_text("SOP-1", "rev-a", policy_text)
    policy = {
        "policy_id": "SOP-1",
        "revision": "rev-a",
        "basin_id": "test-basin",
        "jurisdiction": "test-city",
        "source_uri": "policy://sop-1/rev-a",
        "approved_by": "fixture-steward",
        "allowed_actions": ["Review water evidence."],
        "content_sha256": hashlib.sha256(policy_text.encode()).hexdigest(),
        "effective_from_utc": effective_from.isoformat(),
        "effective_to_utc": effective_to.isoformat(),
    }

    def insert(basin: str, revision: str) -> None:
        store.upsert_sop(
            "SOP-1", chunk.text, basin, "test-city", revision,
            effective_from, effective_to, policy["source_uri"], policy["approved_by"],
            policy["content_sha256"], policy["allowed_actions"],
            point_external_id=chunk.chunk_id, chunk_index=chunk.index, chunk_sha256=chunk.sha256,
        )

    insert("test-basin", "rev-a")
    insert("other-basin", "rev-a")
    release = ReleaseRuntime(
        validation=ReleaseValidation(
            ready=True, release_id="fixture-release", blockers=(),
            bundle={
                "feature_flags": {"rag": True},
                "approved_scopes": [
                    {"basin_id": "test-basin", "jurisdiction": "test-city"},
                ],
            },
        ),
        bundle_path=tmp_path / "synthetic-release.json",
        policies=(policy,),
    )
    request = EvidenceSearchRequest(
        query_text="Synthetic rainfall review",
        basin_id="test-basin", jurisdiction="test-city",
        case_time_utc=datetime(2028, 6, 1, tzinfo=UTC),
    )
    spec = PresentationSpec(
        task="summary", language="en", provider="fixture", model="fixture-v1",
        prompt_revision="prompt-a", index_revision="index-a",
    )
    yield request, spec, release, store, insert
    store.close()


def test_cache_binds_presentation_and_rechecks_retrieved_policy(corpus, tmp_path):
    request, spec, release, store, insert = corpus
    cache_path = tmp_path / "cache" / "presentations.sqlite"
    calls = []

    def formatter(spec, evidence):
        assert [item.chunk_id for item in evidence] == ["SOP-1@rev-a#chunk-0000"]
        assert "1.25 mm" in evidence[0].text
        calls.append((spec.task, spec.language))
        return PresentationText(
            task=spec.task, language=spec.language, text="1.25 mm; one cell.",
            cited_chunk_ids=(evidence[0].chunk_id,),
        )

    def present(request, spec, digest="a" * 64):
        return present_scoped_evidence(
            request, spec, release=release, store=store, evidence_receipt_sha256=digest,
            formatter=formatter, cache=PresentationCache(cache_path),
        )

    assert present(request, spec).status == "formatted"
    assert present(request, spec).status == "cache_hit"
    translation = spec.model_copy(update={"task": "translation", "language": "pt"})
    assert present(request, translation).status == "formatted"
    assert present(request, translation).status == "cache_hit"
    assert present(request, spec.model_copy(update={"prompt_revision": "prompt-b"})).status == "formatted"
    assert present(request, spec.model_copy(update={"index_revision": "index-b"})).status == "formatted"
    assert present(request, spec, digest="b" * 64).status == "formatted"
    assert len(calls) == 5

    for excluded in (
        request.model_copy(update={"basin_id": "other-basin"}),
        request.model_copy(update={"applicable_policy_ids": ["unapproved-id"]}),
        request.model_copy(update={"case_time_utc": datetime(2029, 1, 1, tzinfo=UTC)}),
    ):
        assert present(excluded, spec).evidence == ()
    insert("test-basin", "stale-revision")
    assert present(request, spec).status == "evidence_only"
    assert present(request, spec).evidence == ()
    assert len(calls) == 5


def test_invalid_or_unavailable_formatting_returns_evidence_without_caching(corpus, tmp_path):
    request, spec, release, store, _ = corpus
    cache_path = tmp_path / "presentations.sqlite"

    def invalid_citation(spec, evidence):
        return PresentationText(
            task=spec.task, language=spec.language, text="Unsupported result.",
            cited_chunk_ids=("unknown-chunk",),
        )

    def unavailable(spec, evidence):
        raise TimeoutError("fixture timeout")

    for formatter in (invalid_citation, unavailable):
        result = present_scoped_evidence(
            request, spec, release=release, store=store, evidence_receipt_sha256="a" * 64,
            formatter=formatter, cache=PresentationCache(cache_path),
        )
        assert result.status == "evidence_only"
        assert result.text is None
        assert "Coverage: one cell." in result.evidence[0].text
    assert not cache_path.exists()


def test_cache_expires_and_evicts_old_entries(tmp_path, monkeypatch):
    clock = iter((10.0, 11.0, 12.0, 12.0, 17.0))
    monkeypatch.setattr(presentation, "time", lambda: next(clock))
    cache = PresentationCache(tmp_path / "presentations.sqlite", ttl_seconds=5, max_entries=1)
    output = PresentationText(task="summary", language="en", text="Fixture", cited_chunk_ids=("one",))

    cache.store("first", output)
    cache.store("second", output)
    assert cache.read("first") is None
    assert cache.read("second") == output
    assert cache.read("second") is None

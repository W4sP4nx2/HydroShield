"""Deterministic in-process regression. Live local weights are tested separately."""
from __future__ import annotations

import pytest

from backend.app.rag.presentation import PresentationText
from run_signed_local_handoff import POLICY, digest, run


@pytest.mark.parametrize("mode", ("ok", "unknown_citation", "added_claim", "timeout"))
def test_local_review_requires_verified_excerpt(tmp_path, mode):
    calls = []

    def formatter(packet, spec, evidence, stats):
        calls.append(packet["case"]["trigger_record_ids"])
        if mode == "timeout":
            raise TimeoutError
        return PresentationText(
            task=spec.task, language=spec.language,
            text=POLICY + (" Unsupported claim." if mode == "added_claim" else ""),
            cited_chunk_ids=["wrong" if mode == "unknown_citation" else evidence[0].chunk_id],
        )

    result = run(tmp_path / "fixture", lambda _: [1.0, 0.0], "test", formatter)
    assert calls == [["iot-a", "iot-b"]]
    assert result["normal_control"]["formatter_calls"] == 0
    retrieval = result["retrieval"]
    assert retrieval["status"] == ("formatted" if mode == "ok" else "evidence_only")
    assert retrieval["wrong_basin_http"] == 403 and retrieval["pre_effective_hits"] == 0
    assert bool(retrieval["formatter_output"]) == (mode == "ok")
    packet = result["packet"]
    assert packet["satellite"]["joined_to_case"] is False
    assert packet["case"]["trigger_source_kinds"] == ["iot"]
    assert packet["camera"]["decision_status"] == "NEEDS_HUMAN_REVIEW"
    assert packet["case"]["vision_context_status"] == "NEEDS_HUMAN_REVIEW"
    review = result["review"]
    assert review["approval"] is None and review["record"] is None
    proposal = review["proposed_record"]
    assert digest(proposal) == review["proposal_sha256"]
    assert proposal["status"] == "NEEDS_HUMAN_REVIEW"
    assert proposal["note"] == f"{POLICY} [sop-1@1#chunk-0000] Packet SHA-256 {digest(packet)}"
    assert result["readback_as_viewer"] and result["idempotent_retry"]

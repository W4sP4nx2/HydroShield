from __future__ import annotations

from dataclasses import dataclass
import json
import math

import pytest

from hydroshield.agentic_review import (
    GeminiReviewConfig,
    build_advisory_packet,
    gemini_environment_status,
    review_with_gemini,
)
from hydroshield.evaluation.thesis_contract import (
    build_pretraining_equation_receipt,
)
from hydroshield.pretraining_review import (
    PretrainingDecision,
    PretrainingStatus,
)


REVISION = "d" * 40


@dataclass
class _Response:
    text: str


class _Models:
    def __init__(self, response: dict) -> None:
        self.response = response
        self.calls: list[dict] = []

    def generate_content(self, **kwargs: object) -> _Response:
        self.calls.append(kwargs)
        return _Response(json.dumps(self.response))


class _Client:
    def __init__(self, response: dict) -> None:
        self.models = _Models(response)


def _equation_receipt() -> dict:
    return build_pretraining_equation_receipt(
        candidate_revision=REVISION,
        source_name="iot",
        present=[True, True],
        contract_valid=[True, True],
        group_ids=["station-a", "station-b"],
        splits=["train", "test"],
        shift_reference=[0.0, 1.0],
        shift_comparison=[0.0, 1.0],
        shift_bin_edges=[-math.inf, math.inf],
        minimum_completeness=1.0,
        minimum_contract_validity=1.0,
    )


def _decision_and_packet() -> tuple[PretrainingDecision, dict]:
    decision = PretrainingDecision(
        status=PretrainingStatus.FIXTURE_PASS,
        candidate_revision=REVISION,
        evidence_class="notebook_fixture",
        training_permitted=False,
        permitted_next_action="REPLACE_FIXTURE_WITH_PRODUCTION_EVIDENCE",
        blockers=(),
        findings=(),
    )
    receipt = _equation_receipt()
    return decision, build_advisory_packet(decision, receipt)


def test_environment_status_never_returns_secret_value() -> None:
    status = gemini_environment_status({"GEMINI_API_KEY": "secret-value"})
    assert status == {"gemini_api_key_present": True}
    assert "secret-value" not in repr(status)


def test_advisory_review_is_structured_tool_free_and_cannot_authorize() -> None:
    _, packet = _decision_and_packet()
    client = _Client(
        {
            "decision": "NO_NEW_BLOCKER",
            "risk_codes": [],
            "evidence_citations": ["deterministic_gate", "equation_leakage"],
            "limitations": ["Aggregate receipt only"],
            "summary": "No contradiction found in the supplied aggregate evidence.",
        }
    )
    review = review_with_gemini(
        packet,
        config=GeminiReviewConfig(model="configured-test-model"),
        client=client,
    )
    assert review.advisory_only is True
    assert review.training_permitted is False
    assert client.models.calls[0]["model"] == "configured-test-model"
    config = client.models.calls[0]["config"]
    assert isinstance(config, dict)
    assert "tools" not in config
    assert config["response_mime_type"] == "application/json"


def test_advisory_packet_rejects_raw_data_fields() -> None:
    _, packet = _decision_and_packet()
    packet["raw_records"] = [{"station_id": "secret"}]
    with pytest.raises(ValueError, match="safe schema"):
        review_with_gemini(
            packet,
            config=GeminiReviewConfig(model="configured-test-model"),
            client=_Client({}),
        )


def test_advisory_review_rejects_unknown_citation_and_approval_language() -> None:
    _, packet = _decision_and_packet()
    client = _Client(
        {
            "decision": "APPROVE",
            "risk_codes": [],
            "evidence_citations": ["invented"],
            "limitations": [],
            "summary": "Approve training.",
        }
    )
    with pytest.raises(ValueError, match="decision is not allowed"):
        review_with_gemini(
            packet,
            config=GeminiReviewConfig(model="configured-test-model"),
            client=client,
        )


def test_live_review_requires_environment_key_before_provider_import() -> None:
    _, packet = _decision_and_packet()
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        review_with_gemini(
            packet,
            config=GeminiReviewConfig(model="configured-test-model"),
            environment={},
        )

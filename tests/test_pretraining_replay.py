from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from hydroshield.cli import replay_pretraining
from hydroshield.pretraining_replay import SyntheticReplayInput, replay_synthetic_input
from hydroshield.pretraining_review import REVIEWER_ORDER
from hydroshield.research_runs import ResearchRunRegistry


FIXTURE = Path(__file__).parents[1] / "configs" / "pretraining_replay.synthetic.json"
pytestmark = pytest.mark.filterwarnings("error::RuntimeWarning")


def _run(raw):
    pytest.importorskip("langgraph")
    return replay_synthetic_input(SyntheticReplayInput.model_validate_json(json.dumps(raw)))


def test_fixture_reaches_all_six_reviewers_as_aggregate_evidence():
    raw = json.loads(FIXTURE.read_bytes())
    result = _run(raw)
    assert result.status == "FIXTURE_PASS"
    assert result.blockers == ()
    assert result.reviewer_decisions == tuple((role, "PASS") for role in REVIEWER_ORDER)
    assert result.training_permitted is False
    assert result.evidence.expected_count == result.evidence.contract_valid_count == 6
    assert result.evidence.psi == 0
    assert raw["observations"][0]["observation_id"] not in result.model_dump_json()


@pytest.mark.parametrize(
    ("case", "blockers", "observed", "valid", "rejected", "overlap"),
    [
        ("missing", ("PRETRAINING_EQUATION_GATE_FAILED",), 5, 5, 0, 0),
        ("wrong_unit", ("SOURCE_CONTRACT_ERRORS:iot", "PRETRAINING_EQUATION_GATE_FAILED"), 6, 5, 1, 0),
        ("wrong_time", ("SOURCE_CONTRACT_ERRORS:iot", "PRETRAINING_EQUATION_GATE_FAILED"), 6, 5, 1, 0),
        ("duplicate", ("SOURCE_CONTRACT_ERRORS:iot", "PRETRAINING_EQUATION_GATE_FAILED"), 6, 5, 2, 0),
        ("unknown", ("SOURCE_CONTRACT_ERRORS:iot",), 6, 6, 1, 0),
        ("cross_split", ("PRETRAINING_EQUATION_GATE_FAILED", "SPLIT_GROUP_LEAKAGE"), 6, 6, 0, 1),
        ("empty_calibration", ("EQUATION_RECEIPT_MISSING",), 4, 4, 0, 0),
    ],
)
def test_review_logic_from_raw_fixture_variants(case, blockers, observed, valid, rejected, overlap):
    raw = json.loads(FIXTURE.read_bytes())
    rows = raw["observations"]
    if case == "missing":
        rows.pop()
    elif case == "wrong_unit":
        rows[-1]["unit"] = "mg/L"
    elif case == "wrong_time":
        rows[-1]["timestamp_utc"] = "2026-01-01T06:01:00Z"
    elif case == "duplicate":
        rows.append(dict(rows[-1]))
    elif case == "unknown":
        rows.append({**rows[-1], "observation_id": "fixture-unexpected"})
    elif case == "cross_split":
        raw["expected"][-1]["group_id"] = raw["expected"][0]["group_id"]
    elif case == "empty_calibration":
        del rows[2:4]

    result = _run(raw)
    assert (result.status, result.blockers, result.training_permitted) == ("HOLD", blockers, False)
    assert result.evidence.expected_count == 6
    assert result.evidence.observed_count == observed
    assert result.evidence.contract_valid_count == valid
    assert result.evidence.rejected_reading_count == rejected
    assert result.evidence.group_overlap_count == overlap
    if case == "empty_calibration":
        assert result.evidence.psi is None


def test_drift_is_diagnostic_and_receipt_is_bound_to_input():
    raw = json.loads(FIXTURE.read_bytes())
    original = _run(raw)
    raw["observations"][2]["value"] = 0.9
    changed = _run(raw)
    assert changed.evidence.psi > original.evidence.psi
    assert changed.evidence_manifest_sha256 != original.evidence_manifest_sha256
    assert changed.equation_receipt_sha256 != original.equation_receipt_sha256
    assert changed.split_audit_sha256 != original.split_audit_sha256
    assert changed.status == "FIXTURE_PASS"
    assert changed.training_permitted is False


@pytest.mark.parametrize(
    "override",
    [
        {"evidence_class": "production_evidence"},
        {"human_approval": {"status": "approved"}},
        {"capability_matrix": {"release_manager": ["start_training"]}},
    ],
)
def test_intake_rejects_caller_supplied_authority(override):
    raw = {**json.loads(FIXTURE.read_bytes()), **override}
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        SyntheticReplayInput.model_validate_json(json.dumps(raw))


def test_intake_rejects_type_coercion():
    raw = json.loads(FIXTURE.read_bytes())
    raw["observations"][0]["value"] = "0.2"
    with pytest.raises(ValidationError, match="valid number"):
        SyntheticReplayInput.model_validate_json(json.dumps(raw))


def test_cli_writes_verifiable_pass_and_hold_receipts(tmp_path, monkeypatch):
    pytest.importorskip("langgraph")
    raw = json.loads(FIXTURE.read_bytes())
    path = tmp_path / "synthetic.json"
    registry = tmp_path / "receipts"
    monkeypatch.setattr(sys, "argv", ["replay", "--input", str(path), "--registry", str(registry)])
    path.write_text(json.dumps(raw))
    assert replay_pretraining.main() == 0
    raw["observations"].pop()
    path.write_text(json.dumps(raw))
    assert replay_pretraining.main() == 1

    receipts = ResearchRunRegistry(registry).list()
    assert {item.status for item in receipts} == {"FIXTURE_PASS", "HOLD"}
    assert len({item.evidence_manifest_sha256 for item in receipts}) == 2
    assert all(item.decision["training_permitted"] is False for item in receipts)

    raw["human_approval"] = {"status": "approved"}
    path.write_text(json.dumps(raw))
    with pytest.raises(SystemExit) as rejected:
        replay_pretraining.main()
    assert rejected.value.code == 2
    assert ResearchRunRegistry(registry).list() == receipts

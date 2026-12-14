from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
import os
import re
from pathlib import Path

import yaml

from hydroshield.evaluation.thesis_contract import (
    build_pretraining_equation_receipt,
    validate_pretraining_equation_receipt,
)


REVISION = "d" * 40
ROOT = Path(__file__).resolve().parents[1]


def _receipt() -> dict:
    return build_pretraining_equation_receipt(
        candidate_revision=REVISION,
        source_name="iot",
        present=[True, True, True, True],
        contract_valid=[True, True, True, True],
        group_ids=["station-a", "station-a", "station-b", "station-b"],
        splits=["train", "train", "test", "test"],
        shift_reference=[0.0, 1.0, 2.0, 3.0],
        shift_comparison=[0.5, 1.5, 2.5, 3.5],
        shift_bin_edges=[-math.inf, 1.5, math.inf],
        minimum_completeness=1.0,
        minimum_contract_validity=1.0,
    )


def test_equation_receipt_binds_counts_thresholds_leakage_and_revision() -> None:
    receipt = _receipt()
    blockers, evidence = validate_pretraining_equation_receipt(
        receipt, candidate_revision=REVISION
    )
    assert blockers == ()
    assert evidence["expected_count"] == 4
    assert evidence["leakage_count"] == 0
    assert evidence["psi_role"] == "diagnostic_only"
    assert receipt["pretraining_math_gate_passes"] is True


def test_equation_receipt_detects_tampering() -> None:
    receipt = _receipt()
    receipt["data_quality"]["completeness_rate"] = 0.5
    blockers, _ = validate_pretraining_equation_receipt(
        receipt, candidate_revision=REVISION
    )
    assert "EQUATION_RECEIPT_HASH_INVALID" in blockers
    assert "EQUATION_QUALITY_RATES_INCONSISTENT" in blockers


def test_equation_receipt_cannot_hide_group_leakage() -> None:
    receipt = build_pretraining_equation_receipt(
        candidate_revision=REVISION,
        source_name="iot",
        present=[True, True],
        contract_valid=[True, True],
        group_ids=["station-a", "station-a"],
        splits=["train", "test"],
        shift_reference=[0.0, 1.0],
        shift_comparison=[0.0, 1.0],
        shift_bin_edges=[-math.inf, math.inf],
        minimum_completeness=1.0,
        minimum_contract_validity=1.0,
    )
    blockers, _ = validate_pretraining_equation_receipt(
        receipt, candidate_revision=REVISION
    )
    assert "PRETRAINING_EQUATION_GATE_FAILED" in blockers
    assert receipt["split_leakage"]["leaking_groups"] == ["station-a"]


def test_equation_receipt_is_invalid_after_revision_change() -> None:
    receipt = deepcopy(_receipt())
    blockers, _ = validate_pretraining_equation_receipt(
        receipt, candidate_revision="e" * 40
    )
    assert "EQUATION_RECEIPT_REVISION_MISMATCH" in blockers


def test_thesis_evidence_vocabulary_preserves_claim_ceilings() -> None:
    config = yaml.safe_load(
        (ROOT / "configs" / "thesis_evidence.yaml").read_text(encoding="utf-8")
    )
    assert set(config["evidence_vocabulary"]) == {
        "implemented_fixture_tested",
        "exploratory_proxy_result",
        "target_site_validated",
        "field_effect_measured",
    }
    for level in config["evidence_vocabulary"].values():
        assert level["meaning"]
        assert level["forbidden_inference"]

    claims = {claim["id"]: claim for claim in config["evidence_claims"]}
    assert claims["local_contracts"]["current_level"] == "implemented_fixture_tested"
    assert claims["public_proxy"]["current_level"] == "exploratory_proxy_result"
    assert claims["target_model"]["state"] == "missing"
    assert claims["field_outcomes"]["state"] == "missing"
    assert "No private or permissioned utility training data" in claims["target_data"][
        "current_evidence"
    ]

    external_path = os.environ.get("HYDROSHIELD_EVIDENCE_ROOT")
    external_root = Path(external_path) if external_path else ROOT.parent / "HydroShield-data"
    if external_path:
        assert external_root.is_dir()
    for claim in claims.values():
        if claim["state"] != "evidenced":
            continue
        for source_field in ("value_source", "metric_source"):
            if source_field not in claim:
                continue
            relative = Path(claim[source_field])
            assert not relative.is_absolute() and ".." not in relative.parts
            if claim.get("source_workspace") == "external_data":
                digest = claim[f"{source_field}_sha256"]
                assert re.fullmatch(r"[0-9a-f]{64}", digest)
                if external_root.is_dir():
                    assert hashlib.sha256((external_root / relative).read_bytes()).hexdigest() == digest
            else:
                assert (ROOT / relative).is_file()

    receipt_path = ROOT / claims["local_contracts"]["value_source"]
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["tests_collected"] > 0
    assert receipt["tests_failed"] == 0
    assert receipt["tests_errors"] == 0
    assert (
        receipt["tests_passed"]
        + receipt["tests_skipped"]
        + receipt["tests_failed"]
        + receipt["tests_errors"]
        == receipt["tests_collected"]
    )
    assert receipt["tests_failed"] == 0

    assert all(
        gate["state"] in {"evidenced", "partial", "missing"}
        and gate["release_decision"]
        for gate in config["release_gates"]
    )


def test_satellite_context_is_core_but_not_claimed_as_validated() -> None:
    config = yaml.safe_load(
        (ROOT / "configs" / "satellite_context.yaml").read_text(encoding="utf-8")
    )
    assert config["status"] == "bounded_real_sentinel_receipt_available_product_value_pending"
    assert set(config["public_sources"]) == {
        "gpm_imerg",
        "sentinel_1_grd",
        "sentinel_2_l2a",
        "stac",
    }
    assert config["research_role"]["primary_product_outcomes"] == [
        "acknowledgement_delay",
        "false_reviews_per_eligible_station_day",
    ]
    real_run = config["current_evidence"]["bounded_real_public_run"]
    assert real_run["aoi_id"] == "itajai_blumenau_research_aoi_v1"
    assert real_run["sentinel_2_item"].startswith("S2B_")
    assert "pixel accumulation not executed" in real_run["gpm_status"]
    assert "target_event_ground_truth" in config["current_evidence"]["missing"]
    assert "contaminant" in config["claim_ceiling"].lower()

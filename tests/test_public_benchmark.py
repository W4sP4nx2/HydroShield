from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from hydroshield.public_benchmark import (
    PublicBenchmarkSource,
    assess_public_benchmark_readiness,
    load_public_benchmark_program,
    write_public_benchmark_receipt,
)


CONFIG = Path("configs/public_benchmark_rehearsal.yaml")


def test_repository_public_benchmark_contract_is_complete_and_claim_bounded() -> None:
    program = load_public_benchmark_program(CONFIG)
    assert program.study_class == "PUBLIC_DATA_REHEARSAL"
    assert {source.source_id for source in program.sources} == {
        "MENDELEY_WWY39N8P7Z_V1",
        "ANA_RNQA_EXPORT_TBD",
    }
    assert len(program.contracts) == 6
    assert {outcome.study_class for outcome in program.reserved_outcomes} == {
        "FUTURE_UTILITY_STUDY"
    }
    assert "climate impact" in program.claim_ceiling


def test_readiness_holds_without_data_root_and_unselected_ana_export() -> None:
    receipt = assess_public_benchmark_readiness(CONFIG)
    by_source = {source.source_id: source for source in receipt.sources}
    assert receipt.status == "HOLD"
    assert receipt.all_sources_ready is False
    assert receipt.training_permitted is False
    assert receipt.operator_outcome_claim_permitted is False
    assert receipt.climate_impact_claim_permitted is False
    assert by_source["MENDELEY_WWY39N8P7Z_V1"].blockers == (
        "DATA_ROOT_REQUIRED_TO_VERIFY_STAGED_ARCHIVE",
    )
    ana = by_source["ANA_RNQA_EXPORT_TBD"]
    assert "EXACT_EXPORT_NOT_SELECTED" in ana.blockers
    assert "SOURCE_REVISION_NOT_PINNED" in ana.blockers
    assert "PERSISTENT_EXPORT_ID_NOT_RECORDED" in ana.blockers
    assert "SOURCE_EXPORT_TERMS_NOT_PINNED" in ana.blockers


def test_mendeley_readiness_verifies_archive_bytes(tmp_path) -> None:
    program = yaml.safe_load(CONFIG.read_text())
    entry = next(
        source for source in program["sources"]
        if source["source_id"] == "MENDELEY_WWY39N8P7Z_V1"
    )
    archive = tmp_path / entry["staged_relative_path"]
    archive.parent.mkdir(parents=True)
    archive.write_bytes(b"fixture")
    entry["staged_sha256"] = sha256(b"fixture").hexdigest()
    config = tmp_path / "sources.yaml"
    config.write_text(yaml.safe_dump(program))

    receipt = assess_public_benchmark_readiness(config, tmp_path)
    source = next(item for item in receipt.sources if item.source_id == entry["source_id"])
    assert source.ready_for_execution
    assert receipt.status == "HOLD"
    archive.write_bytes(b"changed")
    receipt = assess_public_benchmark_readiness(config, tmp_path)
    source = next(item for item in receipt.sources if item.source_id == entry["source_id"])
    assert source.blockers == ("STAGED_ARCHIVE_MISSING_OR_HASH_MISMATCH",)


def test_staged_exact_export_requires_revision_identity_and_hash() -> None:
    base = {
        "source_id": "ANA_RNQA_EXPORT_TBD",
        "provider": "ANA",
        "title": "Bounded export",
        "landing_url": "https://dadosabertos.ana.gov.br/",
        "persistent_id": None,
        "revision": None,
        "license_id": "terms",
        "source_state": "STAGED_HASH_VERIFIED",
        "exact_export_required": True,
        "exact_export_id": None,
        "staged_sha256": "a" * 64,
        "expected_contents": ["station_id"],
        "grouping_keys": ["station_id"],
        "allowed_rehearsals": ["grouped split"],
        "prohibited_claims": ["potability"],
    }
    with pytest.raises(ValidationError, match="export ID, revision and persistent ID"):
        PublicBenchmarkSource.model_validate(base)


def test_readiness_receipt_is_non_overwriting_and_json_round_trips(tmp_path) -> None:
    receipt = assess_public_benchmark_readiness(CONFIG)
    output = tmp_path / "readiness.json"
    write_public_benchmark_receipt(receipt, output)
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["status"] == "HOLD"
    assert payload["external_state_changed"] is False
    with pytest.raises(FileExistsError):
        write_public_benchmark_receipt(receipt, output)

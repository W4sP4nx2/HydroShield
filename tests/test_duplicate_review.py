from __future__ import annotations

import base64
import json
import re
import sys
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError

from hydroshield.cli.duplicate_review import main as duplicate_review_main

from hydroshield.duplicate_review import (
    build_accessible_review_index,
    build_duplicate_review_recommendation_draft,
    build_duplicate_review_template,
    finalize_duplicate_review,
    validate_duplicate_review_decision,
    write_duplicate_review_receipt,
)
from hydroshield.duplicate_review_worksheet import (
    build_accessible_decision_worksheet,
)


def _review_fixture(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "review"
    sheets = root / "contact_sheets"
    sheets.mkdir(parents=True)
    review_csv = root / "DUPLICATE_REVIEW.csv"
    review_csv.write_text(
        "group_id,sample_id,file_path,mask_path,dhash64,review_status,reviewer,reviewed_at_utc,notes\n"
        "dhash-001,0001,images/0001.jpg,masks/0001m.png,aaa,pending,,,,\n"
        "dhash-001,0002,images/0002.jpg,masks/0002m.png,aaa,pending,,,,\n"
        "dhash-002,0003,images/0003.jpg,masks/0003m.png,bbb,pending,,,,\n",
        encoding="utf-8",
    )
    for group_id in ("dhash-001", "dhash-002"):
        Image.new("RGB", (4, 4), color="white").save(sheets / f"{group_id}.png")
    summary = root / "DUPLICATE_REVIEW_SUMMARY.json"
    summary.write_text(
        json.dumps(
            {
                "dataset": "mastr1325",
                "review_status": "pending",
                "group_count": 2,
                "sample_count": 3,
                "contact_sheets": [
                    "contact_sheets/dhash-001.png",
                    "contact_sheets/dhash-002.png",
                ],
            }
        ),
        encoding="utf-8",
    )
    return review_csv, summary


def _completed_decision(tmp_path: Path) -> tuple[Path, Path, Path]:
    review_csv, summary = _review_fixture(tmp_path)
    payload = build_duplicate_review_template(
        review_csv=review_csv, summary_path=summary
    )
    payload["reviewer_id"] = "human.reviewer@example.org"
    payload["reviewed_at_utc"] = "2026-12-03T02:00:00Z"
    payload["attestations"] = {
        "reviewed_every_contact_sheet": True,
        "decisions_are_human_not_ai": True,
        "understands_dhash_does_not_prove_capture_identity": True,
        "accepts_exploratory_no_generalization_claim_ceiling": True,
    }
    for item in payload["decisions"]:
        item["action"] = "ACCEPT_CONSERVATIVE_GROUP"
        item["reason"] = (
            "Human visual review accepted one conservative dependency group."
        )
    decision = tmp_path / "decision.json"
    decision.write_text(json.dumps(payload), encoding="utf-8")
    return review_csv, summary, decision


def _recommendation_fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    review_csv, summary = _review_fixture(tmp_path)
    recommendation = tmp_path / "recommendation.json"
    recommendation.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "dataset": "mastr1325",
                "review_status": ("ai_visual_recommendation_pending_human_acceptance"),
                "reviewed_group_count": 2,
                "reviewed_sample_count": 3,
                "exact_duplicate_groups": [],
                "recommendations": {
                    "near_duplicate_sequence_groups": ["dhash-001"],
                    "mixed_hash_collision_groups": ["dhash-002"],
                },
            }
        ),
        encoding="utf-8",
    )
    return review_csv, summary, recommendation


def test_template_binds_every_group_and_contact_sheet(tmp_path: Path) -> None:
    review_csv, summary = _review_fixture(tmp_path)
    payload = build_duplicate_review_template(
        review_csv=review_csv, summary_path=summary
    )
    assert len(payload["decisions"]) == 2
    assert len(payload["contact_sheets"]) == 2
    assert all(len(item["sha256"]) == 64 for item in payload["contact_sheets"])
    assert payload["attestations"]["decisions_are_human_not_ai"] is False


def test_accessible_index_is_semantic_complete_and_non_authoritative(
    tmp_path: Path,
) -> None:
    review_csv, summary = _review_fixture(tmp_path)
    output = summary.parent / "review_index.html"
    receipt = build_accessible_review_index(
        review_csv=review_csv,
        summary_path=summary,
        output_path=output,
    )
    content = output.read_text(encoding="utf-8")
    assert '<html lang="en">' in content
    assert '<main id="main">' in content
    assert 'aria-labelledby="group-list"' in content
    assert 'id="dhash-001"' in content
    assert 'id="dhash-002"' in content
    assert "0001, 0002" in content
    assert "Record decisions only in the bound JSON template" in content
    assert "<script" not in content.lower()
    assert receipt.group_count == 2
    assert receipt.sample_count == 3
    assert receipt.javascript_present is False
    assert receipt.authoritative_decision_surface is False
    assert receipt.receipt_issued is False
    assert receipt.training_permitted is False
    with pytest.raises(FileExistsError):
        build_accessible_review_index(
            review_csv=review_csv,
            summary_path=summary,
            output_path=output,
        )


def test_accessible_worksheet_exports_bound_schema_without_authority(
    tmp_path: Path,
) -> None:
    review_csv, summary = _review_fixture(tmp_path)
    output = summary.parent / "review_worksheet.html"
    receipt = build_accessible_decision_worksheet(
        review_csv=review_csv,
        summary_path=summary,
        output_path=output,
    )
    content = output.read_text(encoding="utf-8")
    assert '<html lang="en">' in content
    assert '<form id="review-form">' in content
    assert content.count('class="review-group"') == 2
    assert content.count('class="group-reviewed"') == 2
    assert content.count('value="ACCEPT_CONSERVATIVE_GROUP"') == 2
    assert content.count('value="EXCLUDE_EXACT_DUPLICATES"') == 2
    assert content.count('value="EXCLUDE_ALL"') == 2
    assert content.count("data-exclude-sample") == 4  # three controls plus JS selector
    assert "cannot issue a receipt or authorize training" in content
    assert 'id="save-draft"' in content
    assert 'id="review-draft"' in content
    assert '"MASTR1325_REVIEW_PROGRESS.json"' in content
    assert "input.checked = false" in content
    assert "fetch(" not in content
    assert "XMLHttpRequest" not in content
    assert "http://" not in content
    assert "https://" not in content

    encoded = re.search(r'JSON\.parse\(atob\("([A-Za-z0-9+/=]+)"\)\)', content)
    assert encoded is not None
    bootstrap = json.loads(base64.b64decode(encoded.group(1)))
    assert bootstrap["source_review_csv_sha256"] == receipt.source_review_csv_sha256
    assert bootstrap["source_summary_sha256"] == receipt.source_summary_sha256
    assert [item["group_id"] for item in bootstrap["groups"]] == [
        "dhash-001",
        "dhash-002",
    ]
    assert len(bootstrap["contact_sheets"]) == 2

    assert receipt.local_only is True
    assert receipt.external_requests_present is False
    assert receipt.authoritative_decision_surface is False
    assert receipt.receipt_issued is False
    assert receipt.training_permitted is False
    with pytest.raises(FileExistsError):
        build_accessible_decision_worksheet(
            review_csv=review_csv,
            summary_path=summary,
            output_path=output,
        )


def test_contact_sheet_path_traversal_is_rejected(tmp_path: Path) -> None:
    review_csv, summary = _review_fixture(tmp_path)
    payload = json.loads(summary.read_text(encoding="utf-8"))
    payload["contact_sheets"][0] = "../outside.png"
    summary.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="unsafe contact-sheet path"):
        build_duplicate_review_template(
            review_csv=review_csv,
            summary_path=summary,
        )


def test_ai_recommendation_draft_is_conservative_and_fails_closed(
    tmp_path: Path,
) -> None:
    review_csv, summary, recommendation = _recommendation_fixture(tmp_path)
    draft = build_duplicate_review_recommendation_draft(
        review_csv=review_csv,
        summary_path=summary,
        recommendation_path=recommendation,
    )
    assert {item["action"] for item in draft["decisions"]} == {
        "ACCEPT_CONSERVATIVE_GROUP"
    }
    assert all(not item["excluded_sample_ids"] for item in draft["decisions"])
    assert all("AI_DRAFT" in item["reason"] for item in draft["decisions"])
    assert draft["attestations"]["decisions_are_human_not_ai"] is False
    assert (
        draft["recommendation_provenance"]["authority"] == "NON_AUTHORITATIVE_AI_DRAFT"
    )

    decision = tmp_path / "draft.json"
    decision.write_text(json.dumps(draft), encoding="utf-8")
    with pytest.raises(ValidationError, match="accountable human reviewer's rationale"):
        finalize_duplicate_review(
            review_csv=review_csv,
            summary_path=summary,
            decision_path=decision,
        )


def test_human_must_replace_ai_rationales_before_draft_can_validate(
    tmp_path: Path,
) -> None:
    review_csv, summary, recommendation = _recommendation_fixture(tmp_path)
    draft = build_duplicate_review_recommendation_draft(
        review_csv=review_csv,
        summary_path=summary,
        recommendation_path=recommendation,
    )
    draft["reviewer_id"] = "accountable.human@example.org"
    draft["reviewed_at_utc"] = "2026-12-03T03:00:00Z"
    draft["attestations"] = {
        "reviewed_every_contact_sheet": True,
        "decisions_are_human_not_ai": True,
        "understands_dhash_does_not_prove_capture_identity": True,
        "accepts_exploratory_no_generalization_claim_ceiling": True,
    }
    for item in draft["decisions"]:
        item["reason"] = (
            "Human inspection confirmed all members should stay in one "
            "conservative dependency group."
        )
    decision = tmp_path / "human-completed.json"
    decision.write_text(json.dumps(draft), encoding="utf-8")
    receipt = finalize_duplicate_review(
        review_csv=review_csv,
        summary_path=summary,
        decision_path=decision,
    )
    assert receipt.review_complete is True
    assert receipt.training_permitted is False
    assert receipt.excluded_sample_count == 0


def test_ai_recommendation_draft_rejects_incomplete_group_coverage(
    tmp_path: Path,
) -> None:
    review_csv, summary, recommendation = _recommendation_fixture(tmp_path)
    payload = json.loads(recommendation.read_text(encoding="utf-8"))
    payload["recommendations"]["mixed_hash_collision_groups"] = []
    recommendation.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="recommendation groups mismatch"):
        build_duplicate_review_recommendation_draft(
            review_csv=review_csv,
            summary_path=summary,
            recommendation_path=recommendation,
        )


def test_completed_human_decision_produces_hold_receipt(tmp_path: Path) -> None:
    review_csv, summary, decision = _completed_decision(tmp_path)
    receipt = finalize_duplicate_review(
        review_csv=review_csv,
        summary_path=summary,
        decision_path=decision,
        finalized_at_utc=datetime(2026, 12, 3, 2, 1, tzinfo=timezone.utc),
    )
    assert receipt.review_complete is True
    assert receipt.group_count == 2
    assert receipt.sample_count == 3
    assert receipt.kept_sample_count == 3
    assert receipt.excluded_sample_count == 0
    assert receipt.dataset_manifest_refreeze_required is False
    assert receipt.evidence_bundle_refreeze_required is True
    assert receipt.training_permitted is False
    assert len(receipt.receipt_sha256) == 64


def test_dry_run_validation_does_not_issue_receipt_or_authorize_training(
    tmp_path: Path,
) -> None:
    review_csv, summary, decision = _completed_decision(tmp_path)
    result = validate_duplicate_review_decision(
        review_csv=review_csv,
        summary_path=summary,
        decision_path=decision,
    )
    assert result.valid is True
    assert result.group_count == 2
    assert result.sample_count == 3
    assert result.receipt_issued is False
    assert result.training_permitted is False
    assert not (tmp_path / "receipt.json").exists()


@pytest.mark.parametrize("reason", [" \t\n" * 4, "x" + " " * 9])
def test_dry_run_rejects_a_rationale_padded_with_whitespace(
    tmp_path: Path, reason: str
) -> None:
    review_csv, summary, decision = _completed_decision(tmp_path)
    payload = json.loads(decision.read_text(encoding="utf-8"))
    payload["decisions"][0]["reason"] = reason
    decision.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValidationError, match="String should have at least 10 characters") as error:
        validate_duplicate_review_decision(
            review_csv=review_csv,
            summary_path=summary,
            decision_path=decision,
        )
    assert error.value.errors()[0]["loc"] == ("decisions", 0, "reason")


def test_validate_cli_returns_structured_failure_without_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    review_csv, summary = _review_fixture(tmp_path)
    decision = tmp_path / "incomplete.json"
    decision.write_text(
        json.dumps(
            build_duplicate_review_template(review_csv=review_csv, summary_path=summary)
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "hydroshield-duplicate-review",
            "validate",
            "--review-csv",
            str(review_csv),
            "--summary",
            str(summary),
            "--decision",
            str(decision),
        ],
    )
    with pytest.raises(SystemExit) as exc:
        duplicate_review_main()
    assert exc.value.code == 2
    failure = json.loads(capsys.readouterr().err)
    assert failure["valid"] is False
    assert failure["receipt_issued"] is False
    assert failure["training_permitted"] is False
    assert failure["error_count"] > 0
    assert any(error["field"] == "reviewed_at_utc" for error in failure["errors"])
    assert all("input" not in error for error in failure["errors"])


def test_missing_group_or_stale_source_is_rejected(tmp_path: Path) -> None:
    review_csv, summary, decision = _completed_decision(tmp_path)
    payload = json.loads(decision.read_text(encoding="utf-8"))
    payload["decisions"] = payload["decisions"][:1]
    decision.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="decision groups mismatch"):
        finalize_duplicate_review(
            review_csv=review_csv,
            summary_path=summary,
            decision_path=decision,
        )

    _, _, decision = _completed_decision(tmp_path / "stale")
    stale_csv = tmp_path / "stale/review/DUPLICATE_REVIEW.csv"
    stale_summary = tmp_path / "stale/review/DUPLICATE_REVIEW_SUMMARY.json"
    stale_csv.write_text(stale_csv.read_text() + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="review CSV SHA-256 changed"):
        finalize_duplicate_review(
            review_csv=stale_csv,
            summary_path=stale_summary,
            decision_path=decision,
        )


def test_exact_duplicate_action_requires_complete_partition(tmp_path: Path) -> None:
    review_csv, summary, decision = _completed_decision(tmp_path)
    payload = json.loads(decision.read_text(encoding="utf-8"))
    first = payload["decisions"][0]
    first["action"] = "EXCLUDE_EXACT_DUPLICATES"
    first["excluded_sample_ids"] = ["0002"]
    first["kept_sample_ids"] = ["0001"]
    first["reason"] = "Human inspection found sample 0002 to be an exact duplicate."
    decision.write_text(json.dumps(payload), encoding="utf-8")
    receipt = finalize_duplicate_review(
        review_csv=review_csv,
        summary_path=summary,
        decision_path=decision,
    )
    assert receipt.excluded_sample_count == 1
    assert receipt.dataset_manifest_refreeze_required is True


def test_placeholder_reviewer_and_overwrite_are_rejected(tmp_path: Path) -> None:
    review_csv, summary, decision = _completed_decision(tmp_path)
    payload = json.loads(decision.read_text(encoding="utf-8"))
    payload["reviewer_id"] = "unknown"
    decision.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValidationError, match="accountable human reviewer"):
        finalize_duplicate_review(
            review_csv=review_csv,
            summary_path=summary,
            decision_path=decision,
        )

    review_csv, summary, decision = _completed_decision(tmp_path / "valid")
    receipt = finalize_duplicate_review(
        review_csv=review_csv,
        summary_path=summary,
        decision_path=decision,
    )
    output = tmp_path / "receipt.json"
    write_duplicate_review_receipt(receipt, output)
    with pytest.raises(FileExistsError):
        write_duplicate_review_receipt(receipt, output)


@pytest.mark.parametrize(
    ("changed_input", "receipt_field"),
    [
        (0, "source_review_csv_sha256"),
        (1, "source_summary_sha256"),
        (2, "decision_file_sha256"),
    ],
)
def test_review_receipt_binds_bytes_parsed_before_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, changed_input: int, receipt_field: str,
) -> None:
    from hydroshield import duplicate_review

    paths = _completed_decision(tmp_path)
    review_csv, summary, decision = paths
    modified = paths[changed_input]
    parsed_bytes = modified.read_bytes()
    validate_summary = duplicate_review._validate_summary

    def validate_then_replace(groups, payload):
        validate_summary(groups, payload)
        modified.write_bytes(parsed_bytes + b"\n")

    monkeypatch.setattr(duplicate_review, "_validate_summary", validate_then_replace)
    receipt = finalize_duplicate_review(
        review_csv=review_csv, summary_path=summary, decision_path=decision,
    )

    assert modified.read_bytes() != parsed_bytes
    assert getattr(receipt, receipt_field) == sha256(parsed_bytes).hexdigest()

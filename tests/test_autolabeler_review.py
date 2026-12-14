from __future__ import annotations

import pandas as pd
import pytest

from hydroshield.autolabeler_review import (
    AutoLabelerPolicy,
    review_autolabeler_results,
    write_review_artifacts,
)


def _row(*, reason: str = "vote(min_votes=3)", score: float = 0.91) -> dict[str, object]:
    return {
        "image_path": "query/frame-001.jpg",
        "a_pred": "water",
        "a_score": 0.92,
        "b_pred": "water",
        "b_score": 0.89,
        "c_pred": "water",
        "c_score": 0.90,
        "d_pred": "non_water",
        "d_score": 0.55,
        "e_pred": "water",
        "e_score": 0.88,
        "final_pred": "water",
        "final_score": score,
        "final_reason": reason,
    }


def test_vote_output_becomes_triage_suggestion_without_mask() -> None:
    output, report = review_autolabeler_results(pd.DataFrame([_row()]))
    assert output.loc[0, "review_status"] == "TRIAGE_SUGGESTION"
    assert output.loc[0, "mask_path"] == ""
    assert output.loc[0, "label_provenance"] == "unverified_autolabeler_suggestion"
    assert output.loc[0, "quality_status"] == "quarantined"
    assert output.loc[0, "split"] == "excluded"
    assert not bool(output.loc[0, "training_eligible"])
    assert report.accepted_suggestions == 1
    assert report.claim_ceiling == "WHOLE_IMAGE_TRIAGE_ONLY_NOT_SEGMENTATION_GROUND_TRUTH"


def test_fallback_is_never_accepted_for_triage() -> None:
    output, report = review_autolabeler_results(
        pd.DataFrame([_row(reason="fallback_best(a)")])
    )
    assert output.loc[0, "review_status"] == "HUMAN_REVIEW_REQUIRED"
    assert "fallback_or_unknown_reason" in output.loc[0, "review_reason"]
    assert report.accepted_suggestions == 0


def test_duplicate_paths_fail_closed() -> None:
    frame = pd.DataFrame([_row(), _row()])
    output, report = review_autolabeler_results(frame)
    assert output["review_status"].eq("HUMAN_REVIEW_REQUIRED").all()
    assert report.duplicate_paths == 2


def test_invalid_schema_is_rejected() -> None:
    with pytest.raises(ValueError, match="missing columns"):
        review_autolabeler_results(pd.DataFrame([{"image_path": "x.jpg"}]))


def test_policy_rejects_invalid_values() -> None:
    with pytest.raises(ValueError, match="minimum_votes"):
        AutoLabelerPolicy(minimum_votes=0)


def test_malformed_model_output_fails_closed() -> None:
    row = _row()
    row["d_score"] = 1.5
    output, report = review_autolabeler_results(pd.DataFrame([row]))
    assert output.loc[0, "review_status"] == "HUMAN_REVIEW_REQUIRED"
    assert "malformed_model_output" in output.loc[0, "review_reason"]
    assert report.accepted_suggestions == 0


def test_written_artifacts_are_hash_bound_and_training_ineligible(tmp_path) -> None:
    results = tmp_path / "results.csv"
    output = tmp_path / "triage.csv"
    report_path = tmp_path / "review.json"
    pd.DataFrame([_row()]).to_csv(results, index=False)

    report = write_review_artifacts(
        results_path=results,
        output_path=output,
        report_path=report_path,
        policy=AutoLabelerPolicy(),
    )

    written = pd.read_csv(output, keep_default_na=False)
    payload = __import__("json").loads(report_path.read_text(encoding="utf-8"))
    assert written.loc[0, "split"] == "excluded"
    assert written.loc[0, "training_eligible"] in (False, "False")
    assert report.source_results_sha256 == payload["source_results_sha256"]
    assert report.triage_output_sha256 == payload["triage_output_sha256"]


def test_writer_refuses_overwriting_input(tmp_path) -> None:
    results = tmp_path / "results.csv"
    pd.DataFrame([_row()]).to_csv(results, index=False)
    with pytest.raises(ValueError, match="must be distinct"):
        write_review_artifacts(
            results_path=results,
            output_path=results,
            report_path=tmp_path / "review.json",
            policy=AutoLabelerPolicy(),
        )

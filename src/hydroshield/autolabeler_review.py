from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class AutoLabelerPolicy:
    """Fail-closed policy for whole-image AutoLabeler suggestions.

    AutoLabeler is a classifier. Its output may prioritize human review, but it
    cannot create a segmentation mask or become label provenance by itself.
    """

    allowed_classes: tuple[str, ...] = ("non_water", "water")
    minimum_votes: int = 3
    minimum_score: float = 0.70

    def __post_init__(self) -> None:
        if len(self.allowed_classes) < 2 or len(set(self.allowed_classes)) != len(
            self.allowed_classes
        ):
            raise ValueError("allowed_classes must contain unique class names")
        if self.minimum_votes < 1:
            raise ValueError("minimum_votes must be positive")
        if not 0.0 <= self.minimum_score <= 1.0:
            raise ValueError("minimum_score must be in [0, 1]")


@dataclass(frozen=True)
class AutoLabelerReviewReport:
    rows: int
    accepted_suggestions: int
    human_review_required: int
    duplicate_paths: int
    model_columns: tuple[str, ...]
    policy: AutoLabelerPolicy
    claim_ceiling: str = "WHOLE_IMAGE_TRIAGE_ONLY_NOT_SEGMENTATION_GROUND_TRUTH"
    source_results_sha256: str | None = None
    triage_output_sha256: str | None = None

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["policy"]["allowed_classes"] = list(
            self.policy.allowed_classes
        )
        payload["model_columns"] = list(self.model_columns)
        return payload


def _model_keys(columns: Iterable[str]) -> tuple[str, ...]:
    names = set(str(column) for column in columns)
    keys = sorted(
        column[: -len("_pred")]
        for column in names
        if column.endswith("_pred")
        and f"{column[: -len('_pred')]}_score" in names
    )
    if not keys:
        raise ValueError("AutoLabeler results contain no paired *_pred/*_score columns")
    return tuple(keys)


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _assert_safe_triage_output(frame: pd.DataFrame) -> None:
    """Refuse output that could be mistaken for segmentation supervision."""

    required = {
        "mask_path",
        "label_provenance",
        "quality_status",
        "split",
        "training_eligible",
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"triage output is missing safety columns: {missing}")
    if frame["mask_path"].astype(str).str.strip().ne("").any():
        raise ValueError("AutoLabeler triage output must never contain mask paths")
    if frame["training_eligible"].astype(bool).any():
        raise ValueError("AutoLabeler triage output must be training-ineligible")
    if frame["split"].astype(str).ne("excluded").any():
        raise ValueError("AutoLabeler triage output must use the excluded split")
    if frame["quality_status"].astype(str).ne("quarantined").any():
        raise ValueError("AutoLabeler triage output must remain quarantined")
    if frame["label_provenance"].astype(str).ne(
        "unverified_autolabeler_suggestion"
    ).any():
        raise ValueError("AutoLabeler triage output has unsafe label provenance")


def review_autolabeler_results(
    frame: pd.DataFrame,
    policy: AutoLabelerPolicy = AutoLabelerPolicy(),
) -> tuple[pd.DataFrame, AutoLabelerReviewReport]:
    required = {"image_path", "final_pred", "final_score", "final_reason"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"AutoLabeler results are missing columns: {missing}")
    if frame.empty:
        raise ValueError("AutoLabeler results contain no rows")
    frame = frame.copy().reset_index(drop=True)
    model_keys = _model_keys(frame.columns)
    duplicate_mask = frame["image_path"].astype(str).duplicated(keep=False)
    reviewed: list[dict[str, object]] = []

    for index, source in frame.fillna("").iterrows():
        path = str(source["image_path"]).strip()
        label = str(source["final_pred"]).strip()
        reason = str(source["final_reason"]).strip()
        failures: list[str] = []
        try:
            score = float(source["final_score"])
        except (TypeError, ValueError):
            score = float("nan")
        votes = 0
        malformed_model_output = False
        for key in model_keys:
            prediction = str(source[f"{key}_pred"]).strip()
            try:
                model_score = float(source[f"{key}_score"])
            except (TypeError, ValueError):
                model_score = float("nan")
            if (
                prediction not in policy.allowed_classes
                or not np.isfinite(model_score)
                or not 0.0 <= model_score <= 1.0
            ):
                malformed_model_output = True
            if prediction == label and np.isfinite(model_score):
                votes += 1

        if not path:
            failures.append("missing_image_path")
        if bool(duplicate_mask.loc[index]):
            failures.append("duplicate_image_path")
        if label not in policy.allowed_classes:
            failures.append("unsupported_class")
        if re.match(r"^vote(?:\(|$)", reason) is None:
            failures.append("fallback_or_unknown_reason")
        if not np.isfinite(score) or not 0.0 <= score <= 1.0:
            failures.append("invalid_final_score")
        elif score < policy.minimum_score:
            failures.append("score_below_policy")
        if votes < policy.minimum_votes:
            failures.append("votes_below_policy")
        if malformed_model_output:
            failures.append("malformed_model_output")

        accepted = not failures
        reviewed.append(
            {
                "image_path": path,
                "suggested_class": label if label in policy.allowed_classes else "",
                "suggestion_score": score if np.isfinite(score) else "",
                "supporting_votes": votes,
                "review_status": (
                    "HUMAN_REVIEW_REQUIRED" if not accepted else "TRIAGE_SUGGESTION"
                ),
                "review_reason": "accepted_for_triage" if accepted else ";".join(failures),
                "mask_path": "",
                "label_provenance": "unverified_autolabeler_suggestion",
                "quality_status": "quarantined",
                "split": "excluded",
                "split_rationale": "autolabeler_triage_requires_human_mask_annotation",
                "training_eligible": False,
            }
        )

    output = pd.DataFrame(reviewed)
    _assert_safe_triage_output(output)
    accepted_count = int(output["review_status"].eq("TRIAGE_SUGGESTION").sum())
    report = AutoLabelerReviewReport(
        rows=len(output),
        accepted_suggestions=accepted_count,
        human_review_required=len(output) - accepted_count,
        duplicate_paths=int(duplicate_mask.sum()),
        model_columns=model_keys,
        policy=policy,
    )
    return output, report


def write_review_artifacts(
    *,
    results_path: Path,
    output_path: Path,
    report_path: Path,
    policy: AutoLabelerPolicy,
) -> AutoLabelerReviewReport:
    """Validate input and atomically write a hash-bound triage result and receipt."""

    resolved = {
        "results": results_path.resolve(),
        "output": output_path.resolve(),
        "report": report_path.resolve(),
    }
    if len(set(resolved.values())) != len(resolved):
        raise ValueError("results, output and report paths must be distinct")
    if not results_path.is_file():
        raise FileNotFoundError(f"AutoLabeler results do not exist: {results_path}")

    output, report = review_autolabeler_results(
        pd.read_csv(results_path, keep_default_na=False), policy
    )
    _assert_safe_triage_output(output)
    output_bytes = output.to_csv(index=False).encode("utf-8")
    report = AutoLabelerReviewReport(
        **{
            **asdict(report),
            "policy": report.policy,
            "source_results_sha256": _sha256_file(results_path),
            "triage_output_sha256": _sha256_bytes(output_bytes),
        }
    )
    report_bytes = (
        json.dumps(report.to_dict(), indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    output_tmp = output_path.with_name(f".{output_path.name}.tmp")
    report_tmp = report_path.with_name(f".{report_path.name}.tmp")
    try:
        output_tmp.write_bytes(output_bytes)
        report_tmp.write_bytes(report_bytes)
        output_tmp.replace(output_path)
        report_tmp.replace(report_path)
    finally:
        output_tmp.unlink(missing_ok=True)
        report_tmp.unlink(missing_ok=True)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Review AutoLabeler CSV output as whole-image triage only"
    )
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--minimum-votes", type=int, default=3)
    parser.add_argument("--minimum-score", type=float, default=0.70)
    parser.add_argument(
        "--classes", nargs="+", default=["non_water", "water"]
    )
    args = parser.parse_args()
    policy = AutoLabelerPolicy(
        allowed_classes=tuple(args.classes),
        minimum_votes=args.minimum_votes,
        minimum_score=args.minimum_score,
    )
    report = write_review_artifacts(
        results_path=args.results,
        output_path=args.output,
        report_path=args.report,
        policy=policy,
    )
    print(json.dumps(report.to_dict(), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

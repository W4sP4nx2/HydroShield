"""Human duplicate-review contract for the MaSTr1325 feasibility study.

The code prepares and validates evidence; it never makes the visual decision on
behalf of the reviewer.  A completed receipt still cannot establish publisher
capture independence or authorize training by itself.
"""

from __future__ import annotations

import csv
import hashlib
import html
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)


SHA256_PATTERN = r"^[0-9a-f]{64}$"
PLACEHOLDER_REVIEWERS = {"", "unknown", "reviewer", "pending", "n/a", "none"}
PLACEHOLDER_REVIEWER_MARKERS = ("replace_with", "placeholder")
PLACEHOLDER_REASON_MARKERS = ("REPLACE_WITH", "AI_DRAFT")


class ContactSheetBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    group_id: str = Field(pattern=r"^dhash-[0-9]{3}$")
    path: str = Field(min_length=1)
    sha256: str = Field(pattern=SHA256_PATTERN)


class DuplicateGroupDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    group_id: str = Field(pattern=r"^dhash-[0-9]{3}$")
    action: Literal[
        "ACCEPT_CONSERVATIVE_GROUP",
        "EXCLUDE_EXACT_DUPLICATES",
        "EXCLUDE_ALL",
    ]
    kept_sample_ids: tuple[str, ...]
    excluded_sample_ids: tuple[str, ...]
    reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=10, max_length=500)
    ]

    @field_validator("reason")
    @classmethod
    def reject_placeholder_or_ai_rationale(cls, value: str) -> str:
        normalized = value.upper()
        if any(marker in normalized for marker in PLACEHOLDER_REASON_MARKERS):
            raise ValueError(
                "reason must be the accountable human reviewer's rationale"
            )
        return value

    @model_validator(mode="after")
    def validate_partition(self) -> "DuplicateGroupDecision":
        kept = set(self.kept_sample_ids)
        excluded = set(self.excluded_sample_ids)
        if len(kept) != len(self.kept_sample_ids):
            raise ValueError(f"{self.group_id}: duplicate kept sample IDs")
        if len(excluded) != len(self.excluded_sample_ids):
            raise ValueError(f"{self.group_id}: duplicate excluded sample IDs")
        if kept & excluded:
            raise ValueError(f"{self.group_id}: kept and excluded samples overlap")
        if self.action == "ACCEPT_CONSERVATIVE_GROUP" and excluded:
            raise ValueError(
                f"{self.group_id}: conservative acceptance cannot exclude members"
            )
        if self.action == "EXCLUDE_EXACT_DUPLICATES" and (not kept or not excluded):
            raise ValueError(
                f"{self.group_id}: exact-duplicate exclusion needs kept and excluded members"
            )
        if self.action == "EXCLUDE_ALL" and kept:
            raise ValueError(f"{self.group_id}: EXCLUDE_ALL cannot keep members")
        return self


class ReviewAttestations(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reviewed_every_contact_sheet: Literal[True]
    decisions_are_human_not_ai: Literal[True]
    understands_dhash_does_not_prove_capture_identity: Literal[True]
    accepts_exploratory_no_generalization_claim_ceiling: Literal[True]


class DuplicateReviewDecisionFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    study_class: Literal["PUBLIC_VISION_FEASIBILITY"]
    dataset: Literal["mastr1325"]
    source_review_csv_sha256: str = Field(pattern=SHA256_PATTERN)
    source_summary_sha256: str = Field(pattern=SHA256_PATTERN)
    contact_sheets: tuple[ContactSheetBinding, ...] = Field(min_length=1)
    reviewer_id: str = Field(pattern=r"^[A-Za-z0-9._:@+-]{3,128}$")
    reviewed_at_utc: datetime
    attestations: ReviewAttestations
    decisions: tuple[DuplicateGroupDecision, ...] = Field(min_length=1)

    @field_validator("reviewer_id")
    @classmethod
    def reject_placeholder_reviewer(cls, value: str) -> str:
        normalized = value.strip().lower()
        if (
            normalized in PLACEHOLDER_REVIEWERS
            or any(marker in normalized for marker in PLACEHOLDER_REVIEWER_MARKERS)
        ):
            raise ValueError("reviewer_id must identify the accountable human reviewer")
        return value

    @model_validator(mode="after")
    def validate_identity_and_uniqueness(self) -> "DuplicateReviewDecisionFile":
        offset = self.reviewed_at_utc.utcoffset()
        if offset is None or offset.total_seconds() != 0:
            raise ValueError("reviewed_at_utc must include an explicit UTC offset")
        group_ids = [item.group_id for item in self.decisions]
        if len(group_ids) != len(set(group_ids)):
            raise ValueError("decision groups must be unique")
        sheet_groups = [item.group_id for item in self.contact_sheets]
        if len(sheet_groups) != len(set(sheet_groups)):
            raise ValueError("contact-sheet groups must be unique")
        return self


class DuplicateReviewReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    study_class: Literal["PUBLIC_VISION_FEASIBILITY"] = "PUBLIC_VISION_FEASIBILITY"
    dataset: Literal["mastr1325"] = "mastr1325"
    finalized_at_utc: datetime
    reviewer_id: str
    reviewed_at_utc: datetime
    source_review_csv_sha256: str = Field(pattern=SHA256_PATTERN)
    source_summary_sha256: str = Field(pattern=SHA256_PATTERN)
    decision_file_sha256: str = Field(pattern=SHA256_PATTERN)
    contact_sheet_count: int
    group_count: int
    sample_count: int
    kept_sample_count: int
    excluded_sample_count: int
    action_counts: dict[str, int]
    review_complete: Literal[True] = True
    evidence_bundle_refreeze_required: Literal[True] = True
    dataset_manifest_refreeze_required: bool
    training_permitted: Literal[False] = False
    next_action: str
    claim_ceiling: str
    receipt_sha256: str = Field(pattern=SHA256_PATTERN)


class DuplicateReviewValidation(BaseModel):
    """Dry-run result; validates evidence but does not issue a receipt."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    valid: Literal[True] = True
    dataset: Literal["mastr1325"] = "mastr1325"
    reviewer_id: str
    decision_file_sha256: str = Field(pattern=SHA256_PATTERN)
    group_count: int = Field(ge=1)
    sample_count: int = Field(ge=1)
    kept_sample_count: int = Field(ge=0)
    excluded_sample_count: int = Field(ge=0)
    dataset_manifest_refreeze_required: bool
    receipt_issued: Literal[False] = False
    training_permitted: Literal[False] = False
    next_action: str


class AccessibleReviewIndexReceipt(BaseModel):
    """Receipt for a non-authoritative, accessible evidence index."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    dataset: Literal["mastr1325"] = "mastr1325"
    output_path: str
    output_sha256: str = Field(pattern=SHA256_PATTERN)
    source_review_csv_sha256: str = Field(pattern=SHA256_PATTERN)
    source_summary_sha256: str = Field(pattern=SHA256_PATTERN)
    group_count: int = Field(ge=1)
    sample_count: int = Field(ge=1)
    contact_sheet_count: int = Field(ge=1)
    javascript_present: Literal[False] = False
    authoritative_decision_surface: Literal[False] = False
    receipt_issued: Literal[False] = False
    training_permitted: Literal[False] = False
    next_action: str


class RecommendationGroups(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    near_duplicate_sequence_groups: tuple[str, ...]
    mixed_hash_collision_groups: tuple[str, ...]


class DuplicateReviewRecommendation(BaseModel):
    """Typed AI recommendation that can prepare, but never approve, a draft."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    schema_version: Literal["1.0"]
    dataset: Literal["mastr1325"]
    review_status: Literal["ai_visual_recommendation_pending_human_acceptance"]
    reviewed_group_count: int = Field(ge=1)
    reviewed_sample_count: int = Field(ge=1)
    exact_duplicate_groups: tuple[str, ...]
    recommendations: RecommendationGroups


@dataclass(frozen=True)
class _ReviewSources:
    records_by_group: dict[str, list[dict[str, str]]]
    rows_by_group: dict[str, list[str]]
    summary: dict[str, Any]
    review_csv_sha256: str
    summary_sha256: str


def build_duplicate_review_template(
    *,
    review_csv: Path,
    summary_path: Path,
) -> dict[str, Any]:
    """Build an unapproved template bound to the exact review evidence."""

    sources = _read_review_sources(review_csv, summary_path)
    return _build_review_template(sources, summary_path.parent)


def _build_review_template(sources: _ReviewSources, review_root: Path) -> dict[str, Any]:
    rows_by_group = sources.rows_by_group
    sheets = _contact_sheet_bindings(review_root, sources.summary, rows_by_group)
    return {
        "schema_version": 1,
        "study_class": "PUBLIC_VISION_FEASIBILITY",
        "dataset": "mastr1325",
        "source_review_csv_sha256": sources.review_csv_sha256,
        "source_summary_sha256": sources.summary_sha256,
        "contact_sheets": [item.model_dump(mode="json") for item in sheets],
        "reviewer_id": "REPLACE_WITH_ACCOUNTABLE_HUMAN_ID",
        "reviewed_at_utc": "REPLACE_WITH_UTC_TIMESTAMP",
        "attestations": {
            "reviewed_every_contact_sheet": False,
            "decisions_are_human_not_ai": False,
            "understands_dhash_does_not_prove_capture_identity": False,
            "accepts_exploratory_no_generalization_claim_ceiling": False,
        },
        "decisions": [
            {
                "group_id": group_id,
                "action": "REPLACE_WITH_ALLOWED_ACTION",
                "kept_sample_ids": sample_ids,
                "excluded_sample_ids": [],
                "reason": "REPLACE_WITH_HUMAN_VISUAL_RATIONALE",
            }
            for group_id, sample_ids in rows_by_group.items()
        ],
        "allowed_actions": [
            "ACCEPT_CONSERVATIVE_GROUP",
            "EXCLUDE_EXACT_DUPLICATES",
            "EXCLUDE_ALL",
        ],
        "instructions": (
            "Review every bound contact sheet. For a visually distinct or near-"
            "sequence set, keep all members under ACCEPT_CONSERVATIVE_GROUP. "
            "Exclude members only when the human reviewer identifies exact "
            "duplicates. Do not split a dHash group into invented capture groups."
        ),
    }


def build_accessible_review_index(
    *, review_csv: Path, summary_path: Path, output_path: Path
) -> AccessibleReviewIndexReceipt:
    """Write a semantic, keyboard-friendly index beside the bound evidence.

    This is a review aid, not a decision form. The finalizer continues to trust
    only the hash-bound JSON decision and source evidence.
    """

    if output_path.exists():
        raise FileExistsError(f"output already exists: {output_path}")
    review_root = summary_path.parent.resolve()
    if output_path.parent.resolve() != review_root:
        raise ValueError("accessible index must be written beside the review summary")

    sources = _read_review_sources(review_csv, summary_path)
    rows_by_group = sources.rows_by_group
    records_by_group = sources.records_by_group
    bindings = _contact_sheet_bindings(review_root, sources.summary, rows_by_group)
    bindings_by_group = {item.group_id: item for item in bindings}

    review_csv_sha256 = sources.review_csv_sha256
    summary_sha256 = sources.summary_sha256
    navigation = "".join(
        f'<li><a href="#{html.escape(group_id, quote=True)}">'
        f"{html.escape(group_id)}</a></li>"
        for group_id in rows_by_group
    )
    sections: list[str] = []
    for group_id, sample_ids in rows_by_group.items():
        binding = bindings_by_group[group_id]
        records = records_by_group[group_id]
        digest_text = ", ".join(sorted({record["dhash64"] for record in records}))
        sample_text = ", ".join(sample_ids)
        table_rows = "".join(
            "<tr>"
            f'<th scope="row">{html.escape(record["sample_id"])}</th>'
            f"<td><code>{html.escape(record['file_path'])}</code></td>"
            f"<td><code>{html.escape(record['mask_path'])}</code></td>"
            "</tr>"
            for record in records
        )
        sections.append(
            f'<section id="{html.escape(group_id, quote=True)}" '
            f'aria-labelledby="heading-{html.escape(group_id, quote=True)}">'
            f'<h2 id="heading-{html.escape(group_id, quote=True)}">'
            f"{html.escape(group_id)}</h2>"
            f"<p><strong>Samples:</strong> {html.escape(sample_text)}</p>"
            f"<p><strong>dHash:</strong> <code>{html.escape(digest_text)}</code></p>"
            "<figure>"
            f'<a href="{html.escape(binding.path, quote=True)}">'
            f'<img src="{html.escape(binding.path, quote=True)}" '
            f'alt="Contact sheet for {html.escape(group_id, quote=True)}; '
            f"RGB images and colour mask overlays for samples "
            f'{html.escape(sample_text, quote=True)}."></a>'
            f"<figcaption>Open the full-resolution contact sheet. SHA-256: "
            f"<code>{binding.sha256}</code></figcaption></figure>"
            '<div class="table-scroll" tabindex="0" role="region" '
            f'aria-label="Source files for {html.escape(group_id, quote=True)}">'
            "<table><caption>Source paths represented in this contact sheet</caption>"
            '<thead><tr><th scope="col">Sample</th>'
            '<th scope="col">RGB path</th><th scope="col">Mask path</th>'
            f"</tr></thead><tbody>{table_rows}</tbody></table></div>"
            '<p><a href="#group-list">Return to group list</a></p></section>'
        )

    document = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MaSTr1325 duplicate-review evidence index</title>
<style>
:root {{ color-scheme: light; font-family: system-ui, -apple-system, sans-serif; line-height: 1.5; }}
body {{ margin: 0; color: #102a30; background: #fff; }}
header, main, footer {{ max-width: 76rem; margin: auto; padding: 1.25rem; }}
header {{ background: #0c355f; color: #fff; max-width: none; }}
header > * {{ max-width: 76rem; margin-left: auto; margin-right: auto; }}
.warning {{ background: #fff1c7; color: #5d3b00; border-left: .4rem solid #a96500; padding: 1rem; }}
.boundary {{ background: #e8f1f8; border-left: .4rem solid #0c355f; padding: 1rem; }}
nav ol {{ columns: 2; }}
section {{ border-top: .2rem solid #0c355f; padding-top: 1rem; margin-top: 2.5rem; }}
img {{ display: block; max-width: 100%; height: auto; border: 1px solid #52666c; }}
figure {{ margin: 1rem 0; }}
figcaption {{ overflow-wrap: anywhere; }}
table {{ border-collapse: collapse; width: 100%; }}
caption {{ text-align: left; font-weight: 700; margin-bottom: .5rem; }}
th, td {{ border: 1px solid #7b8c91; padding: .55rem; text-align: left; }}
th {{ background: #edf3f5; }}
code {{ overflow-wrap: anywhere; }}
.table-scroll {{ overflow-x: auto; }}
a {{ color: #005ea8; }}
a:focus, [tabindex="0"]:focus {{ outline: .2rem solid #ffbf47; outline-offset: .15rem; }}
.skip {{ position: absolute; left: -10000px; top: auto; }}
.skip:focus {{ left: 1rem; top: 1rem; background: #fff; color: #000; padding: .75rem; z-index: 10; }}
@media (max-width: 42rem) {{ nav ol {{ columns: 1; }} }}
@media print {{ .skip, nav {{ display: none; }} section {{ break-before: page; }} }}
</style>
</head>
<body>
<a class="skip" href="#main">Skip to review evidence</a>
<header><h1>MaSTr1325 duplicate-review evidence index</h1>
<p>{len(rows_by_group)} visual groups · {sum(len(v) for v in rows_by_group.values())} flagged samples</p></header>
<main id="main">
<p class="warning"><strong>Human decision required.</strong> This index is a review aid and does not authorize training. Record decisions only in the bound JSON template.</p>
<section aria-labelledby="instructions"><h2 id="instructions">Review instructions</h2>
<ol><li>Inspect every full-resolution contact sheet.</li>
<li>Compare RGB content with the colour mask overlay.</li>
<li>Choose one allowed action for every group in the bound JSON template.</li>
<li>Do not infer capture identity or independence from a dHash collision.</li></ol>
<dl><dt><code>ACCEPT_CONSERVATIVE_GROUP</code></dt><dd>Keep every member together.</dd>
<dt><code>EXCLUDE_EXACT_DUPLICATES</code></dt><dd>Keep at least one member and name every exclusion.</dd>
<dt><code>EXCLUDE_ALL</code></dt><dd>Exclude every member for a documented reason.</dd></dl></section>
<aside class="boundary"><h2>Evidence and claim boundary</h2>
<p>Review CSV SHA-256: <code>{review_csv_sha256}</code><br>
Summary SHA-256: <code>{summary_sha256}</code></p>
<p>Completion proves only that an accountable human reviewed these exact images. It does not establish capture independence, target-site transfer, model performance, contamination detection, operator benefit or climate impact.</p></aside>
<nav aria-labelledby="group-list"><h2 id="group-list">Review groups</h2><ol>{navigation}</ol></nav>
{"".join(sections)}
</main>
<footer><p>HydroShield public-vision feasibility study · human review only · no autonomous decision authority</p></footer>
</body>
</html>
"""
    output_path.write_text(document, encoding="utf-8")
    return AccessibleReviewIndexReceipt(
        output_path=str(output_path.resolve()),
        output_sha256=_sha256(output_path),
        source_review_csv_sha256=review_csv_sha256,
        source_summary_sha256=summary_sha256,
        group_count=len(rows_by_group),
        sample_count=sum(len(items) for items in rows_by_group.values()),
        contact_sheet_count=len(bindings),
        next_action=(
            "Use this index to inspect every group, then complete and validate the "
            "separate hash-bound JSON decision. This index issues no receipt."
        ),
    )


def build_duplicate_review_recommendation_draft(
    *, review_csv: Path, summary_path: Path, recommendation_path: Path
) -> dict[str, Any]:
    """Prefill conservative actions while preserving every human decision gate."""

    sources = _read_review_sources(review_csv, summary_path)
    rows_by_group = sources.rows_by_group
    recommendation_bytes = recommendation_path.read_bytes()
    recommendation = DuplicateReviewRecommendation.model_validate(
        _parse_json_object(recommendation_bytes, str(recommendation_path))
    )
    recommended_groups = (
        set(recommendation.recommendations.near_duplicate_sequence_groups)
        | set(recommendation.recommendations.mixed_hash_collision_groups)
        | set(recommendation.exact_duplicate_groups)
    )
    if recommended_groups != set(rows_by_group):
        missing = sorted(set(rows_by_group) - recommended_groups)
        extra = sorted(recommended_groups - set(rows_by_group))
        raise ValueError(
            f"recommendation groups mismatch; missing={missing}, extra={extra}"
        )
    if recommendation.reviewed_group_count != len(rows_by_group):
        raise ValueError("recommendation group count does not match review CSV")
    sample_count = sum(len(items) for items in rows_by_group.values())
    if recommendation.reviewed_sample_count != sample_count:
        raise ValueError("recommendation sample count does not match review CSV")

    classifications: dict[str, str] = {}
    for group_id in recommendation.recommendations.near_duplicate_sequence_groups:
        classifications[group_id] = "near_duplicate_sequence"
    for group_id in recommendation.recommendations.mixed_hash_collision_groups:
        classifications[group_id] = "mixed_hash_collision"
    for group_id in recommendation.exact_duplicate_groups:
        classifications[group_id] = "possible_exact_duplicate"

    draft = _build_review_template(sources, summary_path.parent)
    for item in draft["decisions"]:
        group_id = item["group_id"]
        item["action"] = "ACCEPT_CONSERVATIVE_GROUP"
        item["kept_sample_ids"] = list(rows_by_group[group_id])
        item["excluded_sample_ids"] = []
        item["reason"] = (
            "AI_DRAFT_REPLACE_WITH_HUMAN_RATIONALE: conservative keep-all "
            f"suggestion from classification {classifications[group_id]}."
        )
    draft["recommendation_provenance"] = {
        "path": str(recommendation_path.resolve()),
        "sha256": hashlib.sha256(recommendation_bytes).hexdigest(),
        "status": recommendation.review_status,
        "authority": "NON_AUTHORITATIVE_AI_DRAFT",
    }
    draft["instructions"] = (
        "AI recommendation copied only as a conservative keep-all draft. The "
        "accountable human must inspect every bound contact sheet, replace every "
        "AI_DRAFT reason with their own rationale, confirm or change each action, "
        "supply identity and UTC time, and set all attestations deliberately. "
        "Validation rejects the AI draft reasons and authorizes nothing."
    )
    return draft


def finalize_duplicate_review(
    *,
    review_csv: Path,
    summary_path: Path,
    decision_path: Path,
    finalized_at_utc: datetime | None = None,
) -> DuplicateReviewReceipt:
    """Validate a human decision file against the immutable review evidence."""

    _, receipt = _finalize_duplicate_review_snapshot(
        review_csv=review_csv,
        summary_path=summary_path,
        decision_bytes=decision_path.read_bytes(),
        finalized_at_utc=finalized_at_utc,
    )
    return receipt


def _finalize_duplicate_review_snapshot(
    *,
    review_csv: Path,
    summary_path: Path,
    decision_bytes: bytes,
    finalized_at_utc: datetime | None = None,
) -> tuple[DuplicateReviewDecisionFile, DuplicateReviewReceipt]:
    decision_payload = _parse_json_object(decision_bytes, "duplicate-review decision")
    decision_payload.pop("allowed_actions", None)
    decision_payload.pop("instructions", None)
    decision_payload.pop("recommendation_provenance", None)
    decision = DuplicateReviewDecisionFile.model_validate(decision_payload)
    sources = _read_review_sources(review_csv, summary_path)
    rows_by_group = sources.rows_by_group

    if decision.source_review_csv_sha256 != sources.review_csv_sha256:
        raise ValueError("decision file is stale: review CSV SHA-256 changed")
    if decision.source_summary_sha256 != sources.summary_sha256:
        raise ValueError("decision file is stale: review summary SHA-256 changed")
    expected_sheets = _contact_sheet_bindings(
        summary_path.parent, sources.summary, rows_by_group
    )
    if decision.contact_sheets != expected_sheets:
        raise ValueError("decision file contact-sheet bindings are missing or stale")

    decisions = {item.group_id: item for item in decision.decisions}
    if set(decisions) != set(rows_by_group):
        missing = sorted(set(rows_by_group) - set(decisions))
        extra = sorted(set(decisions) - set(rows_by_group))
        raise ValueError(f"decision groups mismatch; missing={missing}, extra={extra}")

    kept: set[str] = set()
    excluded: set[str] = set()
    action_counts: dict[str, int] = {}
    for group_id, expected_samples in rows_by_group.items():
        item = decisions[group_id]
        observed = set(item.kept_sample_ids) | set(item.excluded_sample_ids)
        if observed != set(expected_samples):
            missing = sorted(set(expected_samples) - observed)
            extra = sorted(observed - set(expected_samples))
            raise ValueError(
                f"{group_id}: member partition mismatch; missing={missing}, extra={extra}"
            )
        if item.action == "ACCEPT_CONSERVATIVE_GROUP" and set(
            item.kept_sample_ids
        ) != set(expected_samples):
            raise ValueError(
                f"{group_id}: conservative acceptance must keep all members"
            )
        if item.action == "EXCLUDE_ALL" and set(item.excluded_sample_ids) != set(
            expected_samples
        ):
            raise ValueError(f"{group_id}: EXCLUDE_ALL must exclude all members")
        kept.update(item.kept_sample_ids)
        excluded.update(item.excluded_sample_ids)
        action_counts[item.action] = action_counts.get(item.action, 0) + 1

    unsigned: dict[str, Any] = {
        "schema_version": 1,
        "study_class": "PUBLIC_VISION_FEASIBILITY",
        "dataset": "mastr1325",
        "finalized_at_utc": finalized_at_utc or datetime.now(timezone.utc),
        "reviewer_id": decision.reviewer_id,
        "reviewed_at_utc": decision.reviewed_at_utc,
        "source_review_csv_sha256": decision.source_review_csv_sha256,
        "source_summary_sha256": decision.source_summary_sha256,
        "decision_file_sha256": hashlib.sha256(decision_bytes).hexdigest(),
        "contact_sheet_count": len(expected_sheets),
        "group_count": len(rows_by_group),
        "sample_count": sum(len(items) for items in rows_by_group.values()),
        "kept_sample_count": len(kept),
        "excluded_sample_count": len(excluded),
        "action_counts": action_counts,
        "review_complete": True,
        "evidence_bundle_refreeze_required": True,
        "dataset_manifest_refreeze_required": bool(excluded),
        "training_permitted": False,
        "next_action": (
            "Rebuild and hash the controlled data evidence bundle. If any sample "
            "was excluded, regenerate the manifest and split receipts first. "
            "Then issue a new external Colab input registry and verify all three "
            "inputs in the live CUDA runtime before the overfit gate."
        ),
        "claim_ceiling": (
            "Human duplicate-review completion only. It does not establish "
            "publisher capture independence, target-site generalization, model "
            "quality, contamination detection, product value or climate impact."
        ),
    }
    receipt = DuplicateReviewReceipt.model_validate(
        {**unsigned, "receipt_sha256": _payload_sha256(unsigned)}
    )
    return decision, receipt


def validate_duplicate_review_decision(
    *, review_csv: Path, summary_path: Path, decision_path: Path
) -> DuplicateReviewValidation:
    """Dry-run the full finalizer without writing or presenting a receipt."""

    candidate = finalize_duplicate_review(
        review_csv=review_csv,
        summary_path=summary_path,
        decision_path=decision_path,
    )
    return DuplicateReviewValidation(
        reviewer_id=candidate.reviewer_id,
        decision_file_sha256=candidate.decision_file_sha256,
        group_count=candidate.group_count,
        sample_count=candidate.sample_count,
        kept_sample_count=candidate.kept_sample_count,
        excluded_sample_count=candidate.excluded_sample_count,
        dataset_manifest_refreeze_required=(
            candidate.dataset_manifest_refreeze_required
        ),
        next_action=(
            "Decision is valid. Run the finalize command once to issue the "
            "non-overwriting receipt; validation alone authorizes nothing."
        ),
    )


def write_json_without_overwrite(payload: dict[str, Any], output: Path) -> Path:
    if output.exists():
        raise FileExistsError(f"output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    with output.open("x", encoding="utf-8") as stream:
        stream.write(data)
    return output


def write_duplicate_review_receipt(
    receipt: DuplicateReviewReceipt, output: Path
) -> Path:
    return write_json_without_overwrite(receipt.model_dump(mode="json"), output)


def _read_review_sources(review_csv: Path, summary_path: Path) -> _ReviewSources:
    review_bytes = review_csv.read_bytes()
    summary_bytes = summary_path.read_bytes()
    records = _parse_review_records(review_bytes)
    rows = {
        group_id: [record["sample_id"] for record in group_records]
        for group_id, group_records in records.items()
    }
    summary = _parse_json_object(summary_bytes, str(summary_path))
    _validate_summary(rows, summary)
    return _ReviewSources(
        records, rows, summary, hashlib.sha256(review_bytes).hexdigest(),
        hashlib.sha256(summary_bytes).hexdigest(),
    )


def _load_review_records(review_csv: Path) -> dict[str, list[dict[str, str]]]:
    return _parse_review_records(review_csv.read_bytes())


def _parse_review_records(review_bytes: bytes) -> dict[str, list[dict[str, str]]]:
    with StringIO(review_bytes.decode("utf-8"), newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"group_id", "sample_id", "file_path", "mask_path", "dhash64"}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError(
                f"review CSV is missing required columns: {sorted(required)}"
            )
        rows = list(reader)
    groups: dict[str, list[dict[str, str]]] = {}
    seen_samples: set[str] = set()
    for row in rows:
        group_id = str(row["group_id"]).strip()
        sample_id = str(row["sample_id"]).strip()
        if not group_id or not sample_id:
            raise ValueError("review CSV contains an empty group or sample ID")
        if sample_id in seen_samples:
            raise ValueError(f"sample appears more than once: {sample_id}")
        seen_samples.add(sample_id)
        record = {key: str(value).strip() for key, value in row.items() if key}
        groups.setdefault(group_id, []).append(record)
    if not groups:
        raise ValueError("review CSV contains no groups")
    return groups


def _validate_summary(
    rows_by_group: dict[str, list[str]], summary: dict[str, Any]
) -> None:
    if summary.get("dataset") != "mastr1325":
        raise ValueError("review summary dataset must be mastr1325")
    if summary.get("group_count") != len(rows_by_group):
        raise ValueError("review summary group count does not match CSV")
    sample_count = sum(len(items) for items in rows_by_group.values())
    if summary.get("sample_count") != sample_count:
        raise ValueError("review summary sample count does not match CSV")


def _contact_sheet_bindings(
    review_root: Path,
    summary: dict[str, Any],
    rows_by_group: dict[str, list[str]],
) -> tuple[ContactSheetBinding, ...]:
    raw_paths = summary.get("contact_sheets")
    if not isinstance(raw_paths, list):
        raise ValueError("review summary contact_sheets must be a list")
    bindings: list[ContactSheetBinding] = []
    for raw_path in raw_paths:
        relative = Path(str(raw_path))
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"unsafe contact-sheet path: {relative}")
        path = (review_root / relative).resolve()
        if not path.is_relative_to(review_root.resolve()):
            raise ValueError(f"contact sheet escapes review root: {relative}")
        group_id = relative.stem
        if group_id not in rows_by_group:
            raise ValueError(f"unexpected contact-sheet group: {group_id}")
        if not path.is_file():
            raise ValueError(f"contact sheet is missing: {path}")
        bindings.append(
            ContactSheetBinding(
                group_id=group_id,
                path=relative.as_posix(),
                sha256=_sha256(path),
            )
        )
    bindings.sort(key=lambda item: item.group_id)
    if {item.group_id for item in bindings} != set(rows_by_group):
        raise ValueError("contact sheets do not cover every review group")
    return tuple(bindings)


def _parse_json_object(data: bytes, source: str) -> dict[str, Any]:
    payload = json.loads(data.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {source}")
    return payload


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _payload_sha256(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        payload,
        default=_json_default,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"unsupported JSON value: {type(value).__name__}")

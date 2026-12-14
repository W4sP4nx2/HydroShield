from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping


REQUIRED_DECISIONS = (
    "accept_nvidia_noncommercial_research_or_evaluation_terms",
    "accept_ade20k_and_imagenet_pretraining_provenance_for_this_thesis_run",
    "accept_no_generalization_claim_ceiling",
    "confirm_no_product_or_commercial_use_of_resulting_derivative",
)

REQUIRED_FIELDS = (
    "authorized",
    "dataset",
    "dataset_revision",
    "dataset_license",
    "checkpoint",
    "checkpoint_revision",
    "evidence_tier",
    "intended_use",
    "approved_by",
    "approved_at",
    "decision_required",
)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1_048_576), b""):
            digest.update(block)
    return digest.hexdigest()


def _nonempty_text(payload: Mapping[str, Any], field: str) -> str:
    value = payload.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"authorization field {field!r} must be non-empty text")
    return value.strip()


def _validate_approval_time(value: str) -> None:
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError("approved_at must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("approved_at must include an explicit UTC offset")


def load_run_authorization(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"authorization receipt does not exist: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("authorization receipt is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("authorization receipt must be a JSON object")
    return payload


def validate_run_authorization(
    path: Path,
    *,
    checkpoint: str,
    checkpoint_revision: str,
    evidence_tier: str,
    dataset: str,
    dataset_revision: str,
    dataset_license: str,
) -> dict[str, Any]:
    payload = load_run_authorization(path)
    missing = sorted(set(REQUIRED_FIELDS) - set(payload))
    if missing:
        raise ValueError(f"authorization receipt is missing fields: {missing}")
    if payload.get("authorized") is not True:
        raise ValueError("authorization receipt is not approved")

    decisions = payload.get("decision_required")
    if not isinstance(decisions, dict):
        raise ValueError("decision_required must be an object")
    missing_decisions = sorted(set(REQUIRED_DECISIONS) - set(decisions))
    if missing_decisions:
        raise ValueError(
            f"authorization receipt is missing decisions: {missing_decisions}"
        )
    rejected = [name for name in REQUIRED_DECISIONS if decisions.get(name) is not True]
    if rejected:
        raise ValueError(f"authorization decisions are not accepted: {rejected}")

    approved_by = _nonempty_text(payload, "approved_by")
    approved_at = _nonempty_text(payload, "approved_at")
    _validate_approval_time(approved_at)
    intended_use = _nonempty_text(payload, "intended_use")
    if intended_use != "noncommercial_public_research_segmentation_learnability":
        raise ValueError("authorization intended_use is outside the approved experiment")

    expected = {
        "checkpoint": checkpoint,
        "checkpoint_revision": checkpoint_revision,
        "evidence_tier": evidence_tier,
        "dataset": dataset,
        "dataset_revision": dataset_revision,
        "dataset_license": dataset_license,
    }
    mismatches = {
        field: {"expected": value, "observed": payload.get(field)}
        for field, value in expected.items()
        if payload.get(field) != value
    }
    if mismatches:
        raise ValueError(f"authorization receipt does not match this run: {mismatches}")

    return {
        **payload,
        "approved_by": approved_by,
        "approved_at": approved_at,
        "receipt_sha256": file_sha256(path),
    }


def issue_run_authorization(
    request_path: Path,
    output_path: Path,
    *,
    approved_by: str,
    approved_at: str,
) -> dict[str, Any]:
    """Issue an immutable receipt from an explicit, fail-closed request.

    Calling this function is the recorded approval action. It must never be
    invoked by an unattended training job or used to overwrite an earlier
    receipt.
    """

    request = load_run_authorization(request_path)
    missing = sorted(set(REQUIRED_FIELDS) - set(request))
    if missing:
        raise ValueError(f"authorization request is missing fields: {missing}")
    if request.get("authorized") is not False:
        raise ValueError("authorization request must be explicitly unauthorized")
    decisions = request.get("decision_required")
    if not isinstance(decisions, dict) or set(decisions) != set(REQUIRED_DECISIONS):
        raise ValueError("authorization request must contain exactly four decisions")
    if any(decisions.get(name) is not False for name in REQUIRED_DECISIONS):
        raise ValueError("authorization request decisions must start unaccepted")

    normalized_approver = approved_by.strip()
    if not normalized_approver:
        raise ValueError("approved_by must be non-empty text")
    normalized_time = approved_at.strip()
    _validate_approval_time(normalized_time)

    if request_path.resolve() == output_path.resolve():
        raise ValueError("authorization receipt must not overwrite its request")
    if output_path.exists():
        raise FileExistsError(f"authorization receipt already exists: {output_path}")

    receipt = {
        **request,
        "authorized": True,
        "approved_by": normalized_approver,
        "approved_at": normalized_time,
        "decision_required": {name: True for name in REQUIRED_DECISIONS},
        "request_sha256": file_sha256(request_path),
    }
    receipt.pop("note", None)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_name(f".{output_path.name}.tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary authorization path exists: {temporary}")
    temporary.write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(output_path)

    validated = validate_run_authorization(
        output_path,
        checkpoint=_nonempty_text(receipt, "checkpoint"),
        checkpoint_revision=_nonempty_text(receipt, "checkpoint_revision"),
        evidence_tier=_nonempty_text(receipt, "evidence_tier"),
        dataset=_nonempty_text(receipt, "dataset"),
        dataset_revision=_nonempty_text(receipt, "dataset_revision"),
        dataset_license=_nonempty_text(receipt, "dataset_license"),
    )
    return validated


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Issue a HydroShield training receipt after an authorized human "
            "explicitly accepts all four recorded decisions."
        )
    )
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--approved-by", required=True)
    parser.add_argument("--approved-at", required=True)
    for decision in REQUIRED_DECISIONS:
        parser.add_argument(
            f"--{decision.replace('_', '-')}",
            action="store_true",
            required=True,
        )
    args = parser.parse_args()
    result = issue_run_authorization(
        args.request,
        args.output,
        approved_by=args.approved_by,
        approved_at=args.approved_at,
    )
    print(
        json.dumps(
            {
                "output": str(args.output),
                "approved_by": result["approved_by"],
                "approved_at": result["approved_at"],
                "receipt_sha256": result["receipt_sha256"],
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()

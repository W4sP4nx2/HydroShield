"""Fail-closed structural audit for an authorized target-utility CSV package."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import pandas as pd


AUTHORIZATION_FIELDS = frozenset(
    {
        "authorization_id",
        "data_owner",
        "approved_by",
        "approved_at_utc",
        "research_purpose",
        "permitted_source_ids",
        "compute_location",
        "retention_until_utc",
        "allowed_outputs",
    }
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1_048_576), b""):
            digest.update(block)
    return digest.hexdigest()


def _utc(value: Any, field: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc)


def validate_authorization(payload: Mapping[str, Any]) -> dict[str, Any]:
    missing = sorted(AUTHORIZATION_FIELDS - set(payload))
    if missing:
        raise ValueError(f"authorization is missing fields: {missing}")
    approved = _utc(payload["approved_at_utc"], "approved_at_utc")
    retention = _utc(payload["retention_until_utc"], "retention_until_utc")
    if retention <= approved:
        raise ValueError("retention_until_utc must follow approved_at_utc")
    permitted = payload["permitted_source_ids"]
    outputs = payload["allowed_outputs"]
    if not isinstance(permitted, list) or not permitted:
        raise ValueError("permitted_source_ids must be a non-empty list")
    if not isinstance(outputs, list) or not outputs:
        raise ValueError("allowed_outputs must be a non-empty list")
    return {
        "authorization_id": str(payload["authorization_id"]),
        "data_owner": str(payload["data_owner"]),
        "approved_by": str(payload["approved_by"]),
        "approved_at_utc": approved.isoformat().replace("+00:00", "Z"),
        "research_purpose": str(payload["research_purpose"]),
        "permitted_source_ids": [str(value) for value in permitted],
        "compute_location": str(payload["compute_location"]),
        "retention_until_utc": retention.isoformat().replace("+00:00", "Z"),
        "allowed_outputs": [str(value) for value in outputs],
    }


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def audit_source(
    definition: Mapping[str, Any],
    *,
    authorization: Mapping[str, Any],
    controlled_data_root: Path,
) -> dict[str, Any]:
    source_id = str(definition.get("source_id", ""))
    failures: list[str] = []
    if source_id not in authorization["permitted_source_ids"]:
        failures.append("SOURCE_NOT_AUTHORIZED")
    path = Path(str(definition.get("path", ""))).expanduser().resolve()
    if not _is_within(path, controlled_data_root):
        failures.append("SOURCE_OUTSIDE_CONTROLLED_ROOT")
    if not path.is_file():
        return {
            "source_id": source_id,
            "status": "BLOCKED",
            "failures": [*failures, "SOURCE_FILE_MISSING"],
        }

    frame = pd.read_csv(path)
    required_columns = [str(value) for value in definition.get("required_columns", [])]
    missing_columns = sorted(set(required_columns) - set(frame.columns))
    if missing_columns:
        failures.append("REQUIRED_COLUMNS_MISSING")

    invalid_timestamps: dict[str, int] = {}
    for column in definition.get("timestamp_columns", []):
        name = str(column)
        if name not in frame:
            continue
        parsed = pd.to_datetime(frame[name], utc=True, errors="coerce")
        invalid_timestamps[name] = int(parsed.isna().sum())
        if invalid_timestamps[name]:
            failures.append(f"INVALID_TIMESTAMP:{name}")

    range_violations: dict[str, int] = {}
    for column, bounds in definition.get("numeric_ranges", {}).items():
        if column not in frame:
            continue
        values = pd.to_numeric(frame[column], errors="coerce")
        lower, upper = bounds
        invalid = values.isna()
        if lower is not None:
            invalid |= values < float(lower)
        if upper is not None:
            invalid |= values > float(upper)
        range_violations[str(column)] = int(invalid.sum())
        if range_violations[str(column)]:
            failures.append(f"INVALID_NUMERIC_RANGE:{column}")

    return {
        "source_id": source_id,
        "source_kind": str(definition.get("source_kind", "")),
        "source_revision": str(definition.get("source_revision", "")),
        "path_hash": hashlib.sha256(str(path).encode("utf-8")).hexdigest(),
        "sha256": _sha256(path),
        "rows": int(len(frame)),
        "columns": [str(column) for column in frame.columns],
        "required_columns": required_columns,
        "missing_columns": missing_columns,
        "duplicate_rows": int(frame.duplicated().sum()),
        "missing_values": {
            str(column): int(value) for column, value in frame.isna().sum().items()
        },
        "invalid_timestamps": invalid_timestamps,
        "range_violations": range_violations,
        "failures": sorted(set(failures)),
        "status": "PASS_STRUCTURAL_AND_DECLARED_RANGE_AUDIT" if not failures else "BLOCKED",
        "claim_ceiling": "structural intake only; semantic and outcome validity require owner review",
    }


def audit_package(
    authorization_path: Path,
    inventory_path: Path,
    controlled_data_root: Path,
    output_path: Path,
) -> dict[str, Any]:
    authorization_raw = json.loads(authorization_path.read_text(encoding="utf-8"))
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    authorization = validate_authorization(authorization_raw)
    sources = inventory.get("sources", [])
    if not isinstance(sources, list) or not sources:
        raise ValueError("inventory requires a non-empty sources list")
    source_receipts = [
        audit_source(
            source,
            authorization=authorization,
            controlled_data_root=controlled_data_root,
        )
        for source in sources
    ]
    passed = all(source["status"].startswith("PASS") for source in source_receipts)
    receipt = {
        "schema_version": "1.0",
        "receipt_type": "target_utility_structural_intake",
        "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "authorization": authorization,
        "authorization_sha256": _sha256(authorization_path),
        "inventory_sha256": _sha256(inventory_path),
        "sources": source_receipts,
        "status": "PASS_STRUCTURAL_INTAKE" if passed else "BLOCKED",
        "next_gate": (
            "owner-reviewed dictionaries, units, methods, denominators and outcome semantics"
            if passed
            else "repair authorization, scope or source-contract failures before cleaning"
        ),
        "release_claim": "PROHIBITED",
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return receipt


def write_blocked_preflight(output_path: Path) -> dict[str, Any]:
    receipt = {
        "schema_version": "1.0",
        "receipt_type": "target_utility_intake_preflight",
        "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "status": "BLOCKED_NO_AUTHORIZATION_OR_TARGET_FILES",
        "required_before_ingestion": [
            "signed bounded authorization",
            "data-owner and approver identities",
            "permitted source IDs and research purpose",
            "compute location, retention date and allowed outputs",
            "native files plus dictionaries, units, methods and revisions",
        ],
        "decision": "do not ingest, clean, model, upload or publish target-utility data",
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authorization", type=Path)
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--controlled-data-root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--blocked-preflight", action="store_true")
    arguments = parser.parse_args()
    if arguments.blocked_preflight:
        result = write_blocked_preflight(arguments.output.resolve())
    else:
        if not all((arguments.authorization, arguments.inventory, arguments.controlled_data_root)):
            parser.error("authorization, inventory and controlled-data-root are required")
        result = audit_package(
            arguments.authorization.resolve(),
            arguments.inventory.resolve(),
            arguments.controlled_data_root.resolve(),
            arguments.output.resolve(),
        )
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

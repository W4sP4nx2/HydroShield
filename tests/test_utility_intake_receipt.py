from __future__ import annotations

import json

import pandas as pd

from hydroshield.pipelines.audit_utility_intake import audit_package


def test_authorized_utility_intake_writes_traceable_structural_receipt(tmp_path) -> None:
    controlled = tmp_path / "controlled"
    controlled.mkdir()
    source = controlled / "iot.csv"
    pd.DataFrame(
        {
            "record_id": ["a", "b"],
            "station_id": ["station-1", "station-1"],
            "observed_at_utc": ["2026-01-01T00:00:00Z", "2026-01-01T00:05:00Z"],
            "measurement_name": ["turbidity", "turbidity"],
            "value": [1.0, 2.0],
            "unit": ["NTU", "NTU"],
        }
    ).to_csv(source, index=False)
    authorization = tmp_path / "authorization.json"
    authorization.write_text(
        json.dumps(
            {
                "authorization_id": "auth-1",
                "data_owner": "owner",
                "approved_by": "approver",
                "approved_at_utc": "2026-01-01T00:00:00Z",
                "research_purpose": "bounded test",
                "permitted_source_ids": ["iot-1"],
                "compute_location": "local-test",
                "retention_until_utc": "2027-01-01T00:00:00Z",
                "allowed_outputs": ["aggregate receipt"],
            }
        ),
        encoding="utf-8",
    )
    inventory = tmp_path / "inventory.json"
    inventory.write_text(
        json.dumps(
            {
                "sources": [
                    {
                        "source_id": "iot-1",
                        "source_kind": "iot",
                        "path": str(source),
                        "source_revision": "export-1",
                        "required_columns": list(pd.read_csv(source).columns),
                        "timestamp_columns": ["observed_at_utc"],
                        "numeric_ranges": {"value": [0, 10]},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "receipt.json"
    receipt = audit_package(authorization, inventory, controlled, output)
    assert receipt["status"] == "PASS_STRUCTURAL_INTAKE"
    assert receipt["sources"][0]["rows"] == 2
    assert receipt["sources"][0]["sha256"]
    assert output.is_file()


def test_utility_intake_blocks_unapproved_source_and_bad_timestamp(tmp_path) -> None:
    controlled = tmp_path / "controlled"
    controlled.mkdir()
    source = controlled / "iot.csv"
    pd.DataFrame({"observed_at_utc": ["not-a-time"]}).to_csv(source, index=False)
    authorization = tmp_path / "authorization.json"
    authorization.write_text(
        json.dumps(
            {
                "authorization_id": "auth-1",
                "data_owner": "owner",
                "approved_by": "approver",
                "approved_at_utc": "2026-01-01T00:00:00Z",
                "research_purpose": "bounded test",
                "permitted_source_ids": ["other"],
                "compute_location": "local-test",
                "retention_until_utc": "2027-01-01T00:00:00Z",
                "allowed_outputs": ["aggregate receipt"],
            }
        ),
        encoding="utf-8",
    )
    inventory = tmp_path / "inventory.json"
    inventory.write_text(
        json.dumps(
            {
                "sources": [
                    {
                        "source_id": "iot-1",
                        "source_kind": "iot",
                        "path": str(source),
                        "source_revision": "export-1",
                        "required_columns": ["observed_at_utc"],
                        "timestamp_columns": ["observed_at_utc"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    receipt = audit_package(
        authorization, inventory, controlled, tmp_path / "receipt.json"
    )
    assert receipt["status"] == "BLOCKED"
    failures = receipt["sources"][0]["failures"]
    assert "SOURCE_NOT_AUTHORIZED" in failures
    assert "INVALID_TIMESTAMP:observed_at_utc" in failures

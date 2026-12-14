"""Small read-only evidence adapter for the shared daily review experiment."""

import csv
import io
import json
from hashlib import sha256
from pathlib import Path

SUMMARY_SHA256 = "4123c8a2cc2a7381f9bb5feedcbfd594459523b8f24a0c299eb145bbcabb4514"
PARENT_SHA256 = "2f68be4f41d1d8c759cfb397f468770f4570b5de9509ee4482e3f3f9fe00e0d1"


def _read(path: Path, digest: str, limit: int) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError("A regular shared study file is required")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit or sha256(data).hexdigest() != digest:
        raise ValueError("Shared review evidence is missing or has changed")
    return data


def shared_payload(summary_path: Path, packet: dict) -> dict:
    """Validate the v5 parent and the two bounded study inputs for every consumer."""
    parent = json.dumps(packet, allow_nan=False, separators=(",", ":"), sort_keys=True).encode() + b"\n"
    if sha256(parent).hexdigest() != PARENT_SHA256:
        raise ValueError("The shared study requires its pinned v5 parent")
    summary = json.loads(_read(summary_path, SUMMARY_SHA256, 8192))
    if (
        summary["status"] != "RESEARCH_ONLY"
        or summary["deployment_authorized"] is not False
        or summary["refitted"] is not False
        or summary["trace_2025_sha256"] != packet["timeline_sha256"]
        or summary["frozen_sha256"] != packet["external_rise"]["frozen_sha256"]
    ):
        raise ValueError("Mismatched shared study scope")
    raw = _read(summary_path.with_name("metrics.csv"), summary["sha256"]["metrics.csv"], 20000)
    records = [
        {k: v if k in ("cohort", "method", "policy") else int(v) for k, v in r.items()}
        for r in csv.DictReader(io.StringIO(raw.decode()))
    ]
    return dict(
        schema_version=1,
        summary_sha256=SUMMARY_SHA256,
        parent_receipt_sha256=PARENT_SHA256,
        status=summary["status"],
        deployment_authorized=False,
        decision="REQUEST_INDEPENDENT_REVIEW",
        plan_sha256=summary["plan_sha256"],
        frozen_sha256=summary["frozen_sha256"],
        description="Historical simulation. One first qualifying review per UTC receipt date and method. "
        "Monthly keeps the first common count per month. Both outcomes describe the same reviews. "
        "Delay is simulated. No operator decisions measured.",
        methods={
            "both": "Either LoRA trigger",
            "current": "Current turbidity",
            "logistic": "Either logistic trigger",
            "short": "30-minute LoRA alone",
            "long": "Two-hour LoRA alone",
        },
        cohorts=summary["cohorts"],
        metrics=records,
    )

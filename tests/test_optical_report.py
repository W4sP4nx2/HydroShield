"""Recompute the ADR-019 table and check its scope without external datasets."""

import csv
import json
from collections import Counter
from pathlib import Path
from shutil import copytree

import pytest

from hydroshield.evaluation.optical_report import recount, table

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/optical"


def test_published_metrics_recompute_from_per_chip_counts():
    results = recount(FIXTURES)
    assert table(FIXTURES) in (ROOT / "docs/SATELLITE_EVALUATION.md").read_text()
    for metric in ("water_iou", "mean_boundary_f1"):
        assert max(results, key=lambda arm: results[arm][metric]) == "MNDWI"
    audit = json.loads((FIXTURES / "audit.json").read_bytes())
    assert audit["verified_masks"] == 402
    assert audit["zero_lora_overlap"] == 24
    assert audit["support"]["test"] == {"valid": 17415398, "water": 792224}
    scores = json.loads((FIXTURES / "scores.json").read_bytes())
    assert scores["deployment_enabled"] is False
    with (FIXTURES / "splits.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len({row["id"] for row in rows}) == 232
    assert {(r["event"], r["split"]) for r in rows} == {
        ("India", "train"),
        ("Pakistan", "train"),
        ("Paraguay", "validation"),
        ("USA", "test"),
    }
    kept = [row for row in rows if row["decision"] == "include"]
    assert Counter(row["split"] for row in kept) == dict(train=85, validation=65, test=67)
    assert {row["id"] + ".npz" for row in kept if row["split"] == "test"} == set(scores["masks"])


@pytest.mark.parametrize(
    "name", ["scores.json", "test-plan.json", "chips.csv", "lora.json", "lock.json"]
)
def test_recount_rejects_changed_evidence(tmp_path, name):
    root = copytree(FIXTURES, tmp_path / "results")
    with (root / name).open("ab") as out:
        out.write(b" ")
    with pytest.raises(ValueError, match="Changed study file"):
        recount(root)

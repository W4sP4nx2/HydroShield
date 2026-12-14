from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_every_research_figure_has_a_claim_bounded_provenance_receipt() -> None:
    manifest = json.loads(
        (ROOT / "docs/research/evidence/figure_provenance_manifest.json").read_text(
            encoding="utf-8"
        )
    )
    receipts = manifest["figures"]
    assert len(receipts) == 7
    required = {
        "sources",
        "sample_counts",
        "data_state",
        "units",
        "missing_value_treatment",
        "grouping",
        "code_sha256",
        "random_seed",
        "evidence_class",
        "proves",
        "does_not_prove",
    }
    for receipt in receipts:
        assert required.issubset(receipt)
        figure = ROOT / receipt["figure"]
        assert figure.is_file()
        assert hashlib.sha256(figure.read_bytes()).hexdigest() == receipt["figure_sha256"]


def test_scatter_receipt_exposes_pairwise_denominators_and_unknown_units() -> None:
    receipt = json.loads(
        (
            ROOT
            / "docs/research/evidence/figure_receipts/water_quality_proxy_scatter.json"
        ).read_text(encoding="utf-8")
    )
    assert receipt["sample_counts"] == {
        "input_rows": 3276,
        "ph_hardness_pairwise_complete": 2785,
        "turbidity_trihalomethanes_pairwise_complete": 3114,
    }
    assert "absent" in receipt["units"]
    assert "causality" in receipt["does_not_prove"]

import os
from pathlib import Path

import pytest

from hydroshield.cli.audit_rise_errors import load_study, missed_cases, pinned
from hydroshield.evaluation.rise_errors import capacity, audit

OUT = Path(os.environ.get("HYDROSHIELD_AUDIT_OUTPUTS", Path(__file__).resolve().parents[1] / "outputs"))


def test_error_attribution_and_reconciliation():
    sites = load_study(OUT)
    evidence = []
    for site, report in sites:
        for h in (30, 120):
            probe = {i: 0.0 for i, r in enumerate(site["rows"]) if r[1] is not None}
            results, events, reviews, _ = audit(site, h, report["forecasts"][str(h)], probe)
            cases = list(missed_cases(site, h, events))
            for method in ("lora", "current"):
                actual = results[method]
                assert actual["missed"] == actual["never_triggered"] + actual["cap_blocked"]
                assert actual["reviews"] == actual["detected"] + actual["false"] + actual["unknown"]
                assert actual["detected"] <= actual["ceiling_given_triggers"] <= results["perfect_hindsight_ceiling"]
                assert sum(row["method"] == method for row in cases) == actual["missed"]
                assert sum(row["method"] == method for row in reviews) == actual["reviews"]
            for row in cases:
                assert row["best_check_utc"] < row["crossing_utc"]
                assert bool(row["blocking_review_utc"]) == (row["miss_reason"] == "blocked")
            evidence.append(
                (
                    results["lora"]["never_triggered"],
                    results["lora"]["cap_blocked"],
                    results["lora"]["false"],
                    results["current"]["false"],
                )
            )
    assert evidence == [(121, 150, 124, 105), (82, 159, 66, 71), (14, 41, 32, 32), (11, 34, 17, 20)]


def test_bound_reassigns_events_at_midnight():
    assert capacity({1: {"a", "b"}, 2: {"a"}, 3: set()}) == 2


def test_source_change_stops_audit(tmp_path):
    data = tmp_path / "unreviewed.json"
    data.write_text("{}")
    with pytest.raises(ValueError, match="fingerprint"):
        pinned(data, "0" * 64)

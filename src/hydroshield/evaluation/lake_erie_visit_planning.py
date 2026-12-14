"""Estimate pilot evidence collection under the two archived visit-date mixes."""

from __future__ import annotations

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from math import comb
from pathlib import Path


MINIMUM_CLASS_PATTERNS = 4
DATE_BUDGETS = (8, 12, 16, 24)


def _read(path: Path) -> tuple[dict, str]:
    payload = path.read_bytes()
    return json.loads(payload), sha256(payload).hexdigest()


def _probability(date_budget: int, share: float) -> float:
    return sum(comb(date_budget, count) * share ** count * (1 - share) ** (date_budget - count)
               for count in range(MINIMUM_CLASS_PATTERNS, date_budget + 1))


def _scenario(dates: set[str], sufficient_pattern_dates: set[str]) -> dict:
    n = len(dates)
    if n < 2:
        raise ValueError("a leave-one-date-out calculation needs at least two archived dates")
    k = len(dates & sufficient_pattern_dates)
    share = k / n
    alternatives = {(k - int(day in sufficient_pattern_dates)) / (n - 1) for day in dates}
    leave_one_out_shares = (min(alternatives), max(alternatives))
    return {
        "archived_dates": n,
        "both_class_pattern_dates": k,
        "observed_pattern_share": share,
        "date_budgets": [
            {
                "visit_dates": budget,
                "minimum_class_evidence_probability": _probability(budget, share),
                "leave_one_archived_date_sensitivity": [
                    _probability(budget, alternative) for alternative in leave_one_out_shares
                ],
            }
            for budget in DATE_BUDGETS
        ],
    }


def estimate(coverage_path: Path, evidence_path: Path) -> dict:
    coverage, coverage_digest = _read(coverage_path)
    evidence, evidence_digest = _read(evidence_path)
    if coverage["source_sha256"]["manifest"] != evidence["sources_sha256"]["lake_erie_manifest_v4"]:
        raise ValueError("coverage and classification evidence must bind the same manifest")
    by_id = {row["record_id"]: row for row in evidence["records"]
             if row["proposed_split"] == "proposed_test" and row["visit_group_id"].startswith("2026-")}
    if len(coverage["rows"]) != len(by_id) or {row["record_id"] for row in coverage["rows"]} != by_id.keys():
        raise ValueError("coverage and classification rows must have identical 2026 membership")

    by_date: dict[str, list[tuple[str, bool]]] = defaultdict(list)
    catalogue_dates = set()
    for row in coverage["rows"]:
        source = by_id[row["record_id"]]
        date = row["visit_date"]
        pairs_for_date = by_date[date]
        if (date, row["site_id"]) != (source["visit_group_id"], source["site_id"]):
            raise ValueError("coverage row names a different station or date")
        if row["archived_catalogue_scene_count"]:
            catalogue_dates.add(date)
        qualified = row["disposition"] == "imagery_qualified"
        if qualified != (source["classification_disposition"] == "scored_on_holdout"):
            raise ValueError("qualification and frozen scored membership disagree")
        if qualified:
            label = source["classification_target_above_cutoff"]
            if not isinstance(label, bool):
                raise ValueError("eligible visits need exact binary reference labels")
            pairs_for_date.append((row["site_id"], label))

    stations = set(evidence["scope"]["proposed_test"]["stations"])
    mixed = set()
    for date, entries in by_date.items():
        if any(not label for _, label in entries):
            if len(entries) != 2 or sum(label for _, label in entries) != 1 or {site for site, _ in entries} != stations:
                raise ValueError("a date with a lower reference case differs from the paired archive pattern")
            mixed.add(date)
    if len(by_date) != coverage["visit_dates"] or not mixed <= catalogue_dates:
        raise ValueError("paired dates disagree with reported catalogue coverage")
    # Every lower case arrived with exactly one higher case at the other station.
    # Four such day patterns meet all class, visit, and station minimums.
    return {
        "schema_version": 1,
        "purpose": "historical sensitivity of the minimum independent-date collection gate",
        "source_sha256": {"coverage_report": coverage_digest, "classification_evidence": evidence_digest},
        "cohort": {
            "records": len(by_id), "archived_visit_dates": len(by_date), "catalogue_available_dates": len(catalogue_dates),
            "usable_dates": sum(bool(entries) for entries in by_date.values()),
            "paired_class_pattern_dates": sorted(mixed),
        },
        "conditions": [
            "Visit slots reuse the observed 2026 date-pattern distribution independently.",
            "Catalogue-conditioned results use knowledge of the archived scene retrieval outcome.",
            "Estimates concern eligibility and class support only. Model performance, weather dependence and future archive availability are outside this calculation.",
        ],
        "all_archived_date_patterns": _scenario(set(by_date), mixed),
        "catalogue_available_in_archive": _scenario(catalogue_dates, mixed),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("coverage", "evidence", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    args = parser.parse_args()
    result = estimate(args.coverage, args.evidence)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()

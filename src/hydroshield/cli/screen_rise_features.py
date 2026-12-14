"""Produce the exploratory feature screen and case ledgers from verified local archives."""

import argparse
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from hydroshield.cli.rise_feature_report import viewer
from hydroshield.cli.audit_rise_errors import FROZEN, TRACE, load_study, write_summary, write_table
from hydroshield.evaluation.rise_feature_compare import compare, trace_changes, monthly_check
from hydroshield.evaluation.rise_feature_patterns import MISSES, describe, check_misses, by_pattern
from hydroshield.evaluation.rise_feature_probes import FEATURES, prepare

PLAN = "d037fe9aeff38ab8c90194e0821a81519a09fa0ecc37a3ce05c1d9e29df4d7cf"


def build(outputs, data_root, destination):
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    plan = Path(__file__).with_name("rise_feature_plan.md").read_bytes()
    if sha256(plan).hexdigest() != PLAN:
        raise ValueError("Missing or altered investigation plan")
    dev = prepare(data_root)
    tables = {
        k: []
        for k in (
            "never-triggered",
            "case-results",
            "matched",
            "native",
            "ranked-days",
            "paired",
            "selected-reviews",
            "monthly",
            "changed-events",
        )
    }
    counts = {}
    for site, parent in load_study(outputs):
        for h in (30, 120):
            fits, details = dev[h]
            report = compare(site, h, parent["forecasts"][str(h)], fits, details)
            if site["station"] == "Hackberry Bay":
                records, counts[h] = describe(site, h, report, details["triggers"]["lora"])
                tables["never-triggered"].extend(records)
                tables["case-results"].extend(trace_changes(report, site, h, details["triggers"]))
            tables["monthly"].extend(monthly_check(site, h, report))
            tables["paired"].extend(report["pairs"])
            tables["selected-reviews"].extend(report["reviews"])
            for r in report["totals"]:
                key = {"first_B": "matched", "ranked_days": "ranked-days", "native": "native"}[r["comparison"]]
                tables[key].append(r)
            times = report["times"]
            base = report["events"]["first_B"]["lora"]
            for arm, hits in report["events"]["first_B"].items():
                for e in sorted(hits.keys() ^ base.keys()):
                    original = report["events"]["native"]["lora"]
                    tables["changed-events"].append(
                        {
                            "station": site["station"],
                            "horizon_min": h,
                            "arm": arm,
                            "crossing_utc": times[e].isoformat(),
                            "change_vs_matched_lora": "gained" if e in hits else "lost",
                            "original_lora": "hit"
                            if e in original
                            else "never_triggered"
                            if e in report["targets"]
                            else "blocked",
                            "matched_lora_review_utc": times[base[e]].isoformat() if e in base else "",
                            "candidate_review_utc": times[hits[e]].isoformat() if e in hits else "",
                        }
                    )
    coverage = check_misses(outputs, tables["never-triggered"])
    tables["patterns"] = by_pattern(tables["never-triggered"], counts, tables["case-results"])
    meta = {
        "study": "Retrospective feature screen on inspected 2025 records",
        "plan_sha256": PLAN,
        "frozen_sha256": FROZEN,
        "timeline_sha256": TRACE,
        "misses_sha256": MISSES,
        "deployment_authorized": False,
        "lora_refitted": False,
        "test_labels_used_for_fit": False,
        "features": FEATURES,
        "coverage": coverage,
        "versions": {k: version(k) for k in ("numpy", "scikit-learn", "scipy", "onnxruntime")},
        "probes": {str(h): details for h, (_, details) in dev.items()},
        "additional_sensitivity": "After observing different budget end dates, check identical monthly totals across arms.",
        "files": {},
    }
    with TemporaryDirectory(dir=destination.parent) as tmp:
        folder = Path(tmp)
        (folder / "plan.md").write_bytes(plan)
        for key, rows in tables.items():
            path = folder / (key + ".csv")
            write_table(path, rows)
            meta["files"][path.name] = {"sha256": sha256(path.read_bytes()).hexdigest(), "rows": len(rows)}
        page = folder / "explore.html"
        page.write_text(viewer(tables), encoding="utf-8")
        meta["files"][page.name] = {"sha256": sha256(page.read_bytes()).hexdigest()}
        write_summary(folder / "evidence.json", meta)
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        folder.rename(destination)
    return coverage


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    print(build(args.outputs, args.data_root, args.destination))

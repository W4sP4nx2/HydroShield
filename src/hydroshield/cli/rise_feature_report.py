"""Offline case viewer built only from the feature-study tables."""

from pathlib import Path
import json


def viewer(tables):
    output = {key: {"30": {}, "120": {}} for key in ("features", "patterns", "cases")}
    for table, name in (("matched", "features"), ("monthly", "features"), ("patterns", "patterns")):
        for row in tables[table]:
            if row.get("station", "Hackberry Bay") != "Hackberry Bay":
                continue
            bucket = output[name][str(row["horizon_min"])].setdefault(row["arm"], {})
            if table == "monthly":
                bucket.update(budget=row["matched_reviews"], hits=row["mean_detected"], fp=row["mean_false"])
            elif table == "patterns":
                bucket[row["pattern"]] = row
            else:
                bucket.update(row)
    cases = output["cases"]
    for row in tables["never-triggered"]:
        cases[str(row["horizon_min"])][row["crossing_utc"]] = {**row, "tests": {}}
    for r in tables["case-results"]:
        cases[str(r["horizon_min"])][r["crossing_utc"]]["tests"][r["arm"]] = [
            r["first_B_hit"],
            r["best_check_utc"],
            r["best_score_or_fnu"],
            r["trigger"],
            r["native_result"],
            r["matched_lead_min"],
        ]
    for h in cases:
        cases[h] = list(cases[h].values())
    content = json.dumps(output, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    if template.count("__FEATURE_PAYLOAD__") != 1:
        raise ValueError("Missing viewer slot")
    return template.replace("__FEATURE_PAYLOAD__", content)

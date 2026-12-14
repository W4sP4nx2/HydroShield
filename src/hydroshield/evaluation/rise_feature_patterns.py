"""Event groups are retrospective descriptions, never model inputs from the future."""

import csv
from collections import Counter
from hashlib import sha256
from io import StringIO

from hydroshield.evaluation.rise_feature_probes import CUTOFF, PATTERNS, pattern

MISSES = "eb1dcdfd2893bbb34e533c11efb014966943b757822dc2274580e4a53950e34f"


def check_misses(outputs, records):
    data = (outputs / "Station-replay/daily-errors/missed-rises.csv").read_bytes()
    if sha256(data).hexdigest() != MISSES:
        raise ValueError("Original missed-rise ledger changed")
    actual = {(r["horizon_min"], r["crossing_utc"]) for r in records}
    expected = {
        (int(r["horizon_min"]), r["crossing_utc"])
        for r in csv.DictReader(StringIO(data.decode()))
        if r["station"] == "Hackberry Bay" and r["method"] == "lora" and r["miss_reason"] == "below"
    }
    if actual != expected or len(actual) != len(records) or Counter(h for h, _ in actual) != {30: 121, 120: 82}:
        raise ValueError("Never-triggered events do not match original ledger")
    overlap = Counter(t for _, t in actual)
    for r in records:
        r["both_horizons"] = overlap[r["crossing_utc"]] == 2
    return {"unique": len(overlap), "both": sum(n == 2 for n in overlap.values())}


def describe(site, h, report, threshold):
    t = report["times"]
    v = [r[0] for r in site["rows"]]
    previously = {t[i].date(): i for i in report["plans"]["native"]["lora"]}
    control = report["events"]["native"]["current"]
    all_events = Counter()
    records = []
    for j, choices in sorted(report["opportunities"].items()):
        last = choices[-1]
        hist = v[last - 4 : last + 1]
        group = pattern(hist)
        all_events[group] += 1
        if j not in report["targets"]:
            continue
        score = report["scores"]["lora"]
        best = max(choices, key=score.get)
        available = any(previously.get(t[i].date(), len(v)) > i for i in choices)
        prior = sorted({previously[t[i].date()] for i in choices if previously.get(t[i].date(), len(v)) < i})
        records.append(
            {
                "station": site["station"],
                "horizon_min": h,
                "crossing_utc": t[j].isoformat(),
                "pattern": group,
                "last_check_utc": t[last].isoformat(),
                **{
                    f"fnu_{lag}m_before_check": value
                    for lag, value in zip((120, 90, 60, 30), hist[:-1], strict=True)
                },
                "check_fnu": hist[-1],
                "delta_30m": round(hist[-1] - hist[-2], 6),
                "gap_to_cutoff_fnu": round(CUTOFF - hist[-1], 6),
                "crossing_fnu": v[j],
                "following_fnu": v[j + 1] if j + 1 < len(v) else None,
                "checks": len(choices),
                "best_check_utc": t[best].isoformat(),
                "maximum_lora_score": float(score[best]),
                "trigger": threshold,
                "below_by": float(threshold - score[best]),
                "allowance_available_at_any_check": available,
                "earlier_lora_reviews_utc": " | ".join(t[i].isoformat() for i in prior),
                "current_detected": j in control,
                "current_review_utc": t[control[j]].isoformat() if j in control else "",
                "matched_recoveries": " | ".join(
                    arm for arm, hits in report["events"]["first_B"].items() if j in hits
                ),
            }
        )
    return records, all_events


def by_pattern(records, full, case_rows):
    rows = []
    for h in (30, 120):
        subset = [x for x in records if x["horizon_min"] == h]
        arms = sorted({r["arm"] for r in case_rows if r["horizon_min"] == h})
        for p in PATTERNS:
            cases = [x for x in subset if x["pattern"] == p]
            dates = {x["crossing_utc"] for x in cases}
            for arm in arms:
                matches = [
                    x for x in case_rows if x["arm"] == arm and x["horizon_min"] == h and x["crossing_utc"] in dates
                ]
                if len(matches) != len(cases):
                    raise ValueError("Missing case probe")
                rows.append(
                    {
                        "horizon_min": h,
                        "pattern": p,
                        "arm": arm,
                        "all_reachable": full[h][p],
                        "never_triggered": len(cases),
                        "both_horizons": sum(x["both_horizons"] for x in cases),
                        "allowance_available": sum(x["allowance_available_at_any_check"] for x in cases),
                        "current_caught_original": sum(x["current_detected"] for x in cases),
                        "matched_caught": sum(x["first_B_hit"] for x in matches),
                        "native_caught": sum(x["native_result"] == "hit" for x in matches),
                        "native_blocked": sum(x["native_result"] == "blocked" for x in matches),
                        "native_below": sum(x["native_result"] == "below" for x in matches),
                    }
                )
    return rows

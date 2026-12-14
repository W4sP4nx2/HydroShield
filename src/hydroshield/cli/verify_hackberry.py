"""Independent schedule audit using raw 2025 USGS observations. Python 3.9+.

This checks score coverage, thresholds, review schedules and event counting.
It does not reproduce model inference, joins or model fitting. Writes only stdout.
"""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from itertools import product
import json
import math
from pathlib import Path

ARMS = "lora current level flow gao nbg hydro all_gao all_nbg mud".split()
POLICIES = ("native", "first_B", "monthly")
METRICS = ("reviews", "detected", "jumps", "false", "unknown")
# From frozen USGS external replay, calibrated on Q4 2024 at Empire.
LORA = {30: 0.12822569906711578, 120: 0.3063361421227455}
CURRENT = 47.349999999999994
CUTOFF = Decimal("60.3")
STEP = timedelta(minutes=30)
START = datetime(2025, 1, 1, tzinfo=timezone.utc)
GROUPS = set(product((1, 4), ("rise", "jump"), (30, 120)))
SHA = [
    "97173340a6518b3a6926ce4e65a8539ecde0e5e7eb0b1eb9cd0356d1d93c2e05",
    "4c00c88c0681b89593e79b2b80c950f06dc4522722115ff778d5969ab119fac6",
    "7cb5d616d060b3c447e53c93635472255faff3fd71671e373b98a31017efe0cf",
    "dd29da8a727297a75ac027d9d3f371c9f6b77b296cab35c817464df9e0ffde6f",
]


def require(condition, *context):
    if not condition:
        raise ValueError(context)


def slot(timestamp):
    t = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    require(t.year == 2025 and t.utcoffset() == timedelta(0) and not (t - START) % STEP, timestamp)
    return (t - START) // STEP


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def labels(raw):
    data = {}
    for q, expected in enumerate(SHA, start=1):
        path = raw / f"2025-Q{q}.csv"
        require(sha256(path.read_bytes()).hexdigest() == expected, "different target archive", path)
        for r in rows(path):
            i = slot(r["time"])
            require(
                i not in data
                and not r["qualifier"]
                and r["approval_status"] == "Approved"
                and r["unit_of_measure"] == "_FNU"
                and r["monitoring_location_id"] == "USGS-073802512"
                and r["parameter_code"] == "63680"
                and r["statistic_id"] == "00011",
                i,
            )
            data[i] = Decimal(r["value"])
    eligible = sorted(i for i in data if data[i] <= CUTOFF and all(k in data for k in range(i - 4, i)))
    crossings = {i for i in data if i - 1 in data and data[i - 1] <= CUTOFF < data[i]}
    reachable = crossings.intersection(i + 1 for i in eligible)
    jumps = {
        i for i in reachable if max(data[k] for k in range(i - 5, i)) <= CUTOFF and data[i - 1] - data[i - 2] >= 10
    }
    counts = (
        len(data),
        len(eligible),
        len({i // 48 for i in eligible}),
        len(crossings),
        len(reachable),
        len(jumps),
    )
    require(counts == (13572, 10351, 272, 316, 310, 41), counts)
    # Positive: index of first crossing. Negative: -1. Unknown: -2.
    outcomes = {}
    for h in LORA:
        leads = {}
        for i in eligible:
            leads[i] = -1
            for k in range(i + 1, i + 1 + h // 30):
                if k not in data:
                    leads[i] = -2
                    break
                if k in crossings:
                    leads[i] = k
                    break
        require({k for k in leads.values() if k >= 0} == reachable, h, "wrong reachable set")
        require(
            (sum(k >= 0 for k in leads.values()), sum(k == -2 for k in leads.values()))
            == {30: (310, 37), 120: (881, 134)}[h],
            h,
            "wrong lead counts",
        )
        outcomes[h] = leads
    return data, outcomes, jumps


def group(r):
    key = int(r["lag_h"]), r["target"], int(r["horizon_min"])
    require(key in GROUPS, key)
    return key


def baseline_checks(scores, h, leads, jumps):
    never = {v for v in leads.values() if v >= 0} - {leads[i] for i, p in scores.items() if p >= LORA[h]}
    require((len(never), len(never & jumps)) == {30: (121, 17), 120: (82, 22)}[h], "legacy misses", h)


def audit(raw, result):
    data, outcomes, jumps = labels(raw)
    months = {i: (START + i * STEP).month for i in outcomes[30]}
    daily = {(k, a): {} for k in GROUPS for a in ARMS}
    seen, frozen = defaultdict(set), defaultdict(dict)
    for r in rows(result / "scores.csv"):
        k = group(r)
        h = k[2]
        i = slot(r["check_utc"])
        require(i in outcomes[h] and i not in seen[k], "unexpected or duplicate origin", k, i)
        seen[k].add(i)
        for a in ARMS:
            score = float(r[a])
            require(math.isfinite(score), k, a, i)
            if a == "current":
                require(abs(score - float(data[i])) < 1e-4, "FNU score mismatch", k, i, score, data[i])
            if a == "lora":
                require(frozen[h].setdefault(i, score) == score and 0 <= score <= 1, "inconsistent LoRA", k, i)
            if score >= (CURRENT if a == "current" else LORA[h]):
                by_day = daily[k, a]
                day = i // 48
                by_day[day] = min(i, by_day.get(day, i))
    for h in LORA:
        baseline_checks(frozen[h], h, outcomes[h], jumps)
    expected, budgets = {}, {}
    for k in sorted(GROUPS):
        h = k[2]
        require(seen[k] == set(outcomes[h]), "missing origins", k, len(seen[k]))
        full = {a: sorted(daily[k, a].values()) for a in ARMS}
        budget = min(map(len, full.values()))
        month_counts = [Counter(months[i] for i in times) for times in full.values()]
        per_month = {m: min(c[m] for c in month_counts) for m in range(1, 13)}
        budgets["/".join(map(str, k))] = [budget, sum(per_month.values())]
        for a, times in full.items():
            counter = Counter()
            monthly = []
            for i in times:
                m = months[i]
                counter[m] += 1
                if counter[m] <= per_month[m]:
                    monthly.append(i)
            for policy, selected in zip(POLICIES, (times, times[:budget], monthly)):
                results = [outcomes[h][i] for i in selected]
                detected = {n for n in results if n >= 0}
                expected[k, policy, a] = (
                    len(results),
                    len(detected),
                    len(detected & jumps),
                    results.count(-1),
                    results.count(-2),
                )
            baseline = {
                (30, "lora"): (164, 39, 124, 1),
                (30, "current"): (147, 41, 105, 1),
                (120, "lora"): (138, 69, 66, 3),
                (120, "current"): (147, 73, 71, 3),
            }
            if (h, a) in baseline:
                rev, hit, _, false, unknown = expected[k, "native", a]
                require((rev, hit, false, unknown) == baseline[h, a], k, a, "native controls disagree")
    checked, errors, skipped = set(), [], Counter()
    for r in rows(result / "comparison.csv"):
        if r["policy"] not in POLICIES:
            skipped[r["policy"]] += 1
            continue
        key = group(r), r["policy"], r["arm"]
        require(key in expected and key not in checked, "duplicate or unexpected comparison", key)
        checked.add(key)
        actual = tuple(int(r[m]) for m in METRICS)
        if expected[key] != actual:
            errors.append((key, expected[key], actual))
    require(checked == set(expected), "missing comparisons", sorted(set(expected) - checked)[:5])
    require(not errors, "mismatches", len(errors), METRICS, "expected then found", errors[:5])
    return {
        "status": "pass",
        "score_rows": sum(map(len, seen.values())),
        "checks_per_group": len(months),
        "reachable": 310,
        "jumps": len(jumps),
        "comparisons": len(checked),
        "tested_metrics": METRICS,
        "budgets_first_B_then_monthly": budgets,
        "other_policies_skipped": skipped,
        "hashes": {n: sha256((result / n).read_bytes()).hexdigest() for n in ("scores.csv", "comparison.csv")},
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw", type=Path, required=True)
    p.add_argument("--result", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(audit(args.raw, args.result), indent=2))

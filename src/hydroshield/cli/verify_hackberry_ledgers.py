"""Supplement verify.py with an independent check of every review and jump ledger."""

from collections import defaultdict, Counter
from pathlib import Path
from statistics import median
import argparse
import json
from hydroshield.cli import verify_hackberry as v


def schedules(scores, months, h):
    daily = defaultdict(dict)
    ranked = defaultdict(dict)
    for t in sorted(scores):
        for arm, score in scores[t].items():
            if score >= (v.CURRENT if arm == "current" else v.LORA[h]):
                daily[arm].setdefault(t // 48, t)
            choice = ranked[arm]
            if t // 48 not in choice or scores[choice[t // 48]][arm] < score:
                choice[t // 48] = t
    n = min(map(len, daily.values()))
    overlap = set.intersection(*(set(days) for days in daily.values()))
    counts = [Counter(months[t] for t in times.values()) for times in daily.values()]
    quotas = {m: min(c[m] for c in counts) for m in range(1, 13)}
    for arm in v.ARMS:
        times = sorted(daily[arm].values())
        peaks = sorted(ranked[arm].values(), key=lambda t: (-scores[t][arm], t))
        monthly = [t for m in quotas for t in [i for i in times if months[i] == m][: quotas[m]]]
        yield "native", arm, times
        yield "first_B", arm, times[:n]
        yield "monthly", arm, monthly
        yield "same_dates", arm, [i for i in times if i // 48 in overlap]
        yield "ranked_days", arm, sorted(peaks[: len(daily["lora"])])


def audit(raw, result):
    data, outcomes, jumps = v.labels(raw)
    months = {i: (v.START + i * v.STEP).month for i in outcomes[30]}
    scores = defaultdict(dict)
    for r in v.rows(result / "scores.csv"):
        scores[v.group(r)][v.slot(r["check_utc"])] = {a: float(r[a]) for a in v.ARMS}
    selections, events, expected = {}, {}, {}
    for group, points in scores.items():
        h = group[-1]
        out = outcomes[h]
        lead = defaultdict(list)
        for t, crossing in out.items():
            if crossing in jumps:
                lead[crossing].append(t)
        for policy, arm, times in schedules(points, months, h):
            key = group, policy, arm
            first = {}
            unknown = negative = repeat = 0
            for t in times:
                j = out[t]
                if j == -2:
                    status = "unknown"
                    unknown += 1
                elif j == -1:
                    status = "false"
                    negative += 1
                elif j in first:
                    status = "repeat"
                    repeat += 1
                else:
                    first[j] = t
                    status = "jump" if j in jumps else "other_rise"
                selections[key, t] = status
            for j in jumps:
                eligible = lead[j]
                n = sum(points[t][arm] >= (v.CURRENT if arm == "current" else v.LORA[h]) for t in eligible)
                legacy = not any(points[t]["lora"] >= v.LORA[h] for t in eligible)
                events[key, j] = first.get(j), len(eligible), n, legacy
            leads = [(j - t) * 30 for j, t in first.items()]
            early = sum(j in jumps and j - t >= 2 for j, t in first.items())
            expected[key] = (
                len(times),
                len(first),
                len(jumps & first.keys()),
                negative,
                unknown,
                repeat,
                early,
                median(leads) if leads else None,
            )
    stats = {"schedules": len(expected), "reviews": len(selections), "jumps": len(events)}
    for r in v.rows(result / "reviews.csv"):
        key = v.group(r), r["policy"], r["arm"]
        t = v.slot(r["check_utc"])
        status = selections.pop((key, t))
        j = outcomes[key[0][-1]][t]
        v.require(
            status == r["result"]
            and float(r["fnu"]) == float(data[t])
            and float(r["score"]) == scores[key[0]][t][key[2]],
            key,
            t,
            status,
            r,
        )
        v.require(
            (v.slot(r["crossing_utc"]) == j and int(r["lead_min"]) == (j - t) * 30)
            if j >= 0
            else not r["crossing_utc"] and not r["lead_min"],
            key,
            t,
            j,
            r,
        )
    for r in v.rows(result / "jumps.csv"):
        key = v.group(r), r["policy"], r["arm"]
        j = v.slot(r["crossing_utc"])
        t, n, qualified, legacy = events.pop((key, j))
        v.require(
            (r["status"] == "detected") == (t is not None)
            and n == int(r["eligible_checks"])
            and qualified == int(r["qualified_checks"])
            and str(legacy) == r["original_never_triggered"],
            key,
            j,
            t,
            n,
            qualified,
            legacy,
            r,
        )
        v.require(
            (v.slot(r["review_utc"]) == t and int(r["lead_min"]) == (j - t) * 30)
            if t is not None
            else not r["review_utc"] and not r["lead_min"],
            key,
            j,
            r,
        )
    for r in v.rows(result / "comparison.csv"):
        key = v.group(r), r["policy"], r["arm"]
        want = expected.pop(key)
        cols = (*v.METRICS, "repeat_hits", "jumps_60min_or_more", "median_lead_min")
        found = tuple(float(r[k]) if r[k] else None for k in cols)
        v.require(want == found, key, want, found)
    v.require(not selections and not expected and not events, len(selections), len(expected), len(events))
    return {
        "status": "pass",
        **stats,
        "metrics": cols,
        "hashes": {
            n: v.sha256((result / n).read_bytes()).hexdigest()
            for n in ("scores.csv", "comparison.csv", "reviews.csv", "jumps.csv")
        },
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--raw", type=Path, required=True)
    p.add_argument("--result", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(audit(args.raw, args.result), indent=2))

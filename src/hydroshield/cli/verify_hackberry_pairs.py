"""Check matched workload schedules, guarded flow and individual jump records."""

from collections import defaultdict
from pathlib import Path
import argparse
import json
from hydroshield.cli import verify_hackberry as v

METRICS = ("jumps", "false", "unknown", "all_rises", "jumps_60min_or_more")
GROUPS = {
    "flow": ("flow",),
    "hydro": ("flow", "level"),
    "all_gao": ("flow", "level", "gao"),
    "all_nbg": ("flow", "level", "nbg"),
}


def summarize(times, outcome, jumps):
    first = {}
    negatives = set()
    unknown = 0
    for t in times:
        e = outcome[t]
        if e == -1:
            negatives.add(t)
        elif e == -2:
            unknown += 1
        else:
            first.setdefault(e, t)
    leads = {e: 30 * (e - t) for e, t in first.items() if e in jumps}
    return (
        (len(leads), len(negatives), unknown, len(first), sum(m >= 60 for m in leads.values())),
        leads,
        negatives,
        len(times) - len(first) - len(negatives) - unknown,
    )


def values(field):
    return {v.slot(t) for t in field.split("|") if t}


def audit(raw, result):
    data, outcomes, jumps = v.labels(Path(raw))
    result = Path(result)
    native = defaultdict(list)
    for r in v.rows(result / "reviews.csv"):
        if r["policy"] == "native":
            native[v.group(r), r["arm"]].append(v.slot(r["check_utc"]))
    for seq in native.values():
        seq.sort()
    aligned = {}
    for r in v.rows(result / "aligned.csv"):
        aligned[int(r["lag_h"]), v.slot(r["check_utc"])] = r
    scores = defaultdict(dict)
    for r in v.rows(result / "scores.csv"):
        scores[v.group(r)][v.slot(r["check_utc"])] = r
    events = {}
    counts = {}
    for filename in ("pairwise.csv", "flow_guard.csv"):
        guard = filename == "flow_guard.csv"
        arms = GROUPS if guard else v.ARMS[2:]
        expected = {(g, c, a) for g in v.GROUPS for c in ("lora", "current") for a in arms}
        counts[filename] = len(expected)
        for row in v.rows(result / filename):
            g, a, c = v.group(row), row["arm"], row["reference"]
            expected.remove((g, c, a))
            lag, _, h = g
            lead = outcomes[h]
            reference = native[g, c]
            candidate = native[g, a]
            if guard:
                low, high = float(row["fit_min_cfs"]), float(row["fit_max_cfs"])
                fields = [
                    stem + "_" + field
                    for stem in GROUPS[a]
                    for field in (
                        ("mm", "3h_mm", "6h_mm")
                        if stem in ("gao", "nbg")
                        else ("ft", "delta_1h_ft", "delta_6h_ft")
                        if stem == "level"
                        else ("cfs", "delta_1h_cfs", "delta_6h_cfs")
                    )
                ]
                daily = {}
                reverted = 0
                for t in sorted(lead):
                    x = aligned[lag, t]
                    off = all(x[k] for k in fields) and not low <= float(x["flow_cfs"]) <= high
                    reverted += int(off)
                    if float(scores[g][t]["lora" if off else a]) >= v.LORA[h]:
                        daily.setdefault(t // 48, t)
                v.require(reverted == int(row["checks_reverted"]), g, a, c, reverted, row["checks_reverted"])
                candidate = list(daily.values())
            n = min(len(reference), len(candidate))
            total = max(len(reference), len(candidate)) if len(reference) != len(candidate) else 1
            v.require(total == int(row["offsets"]), g, a, c, total, row["offsets"])
            diffs = [0] * 5
            passed = 0
            for offset in range(total):

                def thin(seq):
                    if len(seq) == n:
                        return seq
                    return [x for i, x in enumerate(seq) if (i * n + offset) % len(seq) < n]

                a1 = summarize(thin(reference), lead, jumps)[0]
                a2 = summarize(thin(candidate), lead, jumps)[0]
                passed += a2[0] > a1[0] and a2[1] <= a1[1] and a2[2] <= a1[2]
                for idx in range(5):
                    diffs[idx] += a2[idx] - a1[idx]
            v.require(passed == int(row["offsets_passing_counts"]), g, a, c, passed, row["offsets_passing_counts"])
            for idx, metric in enumerate(METRICS):
                want = float(row["mean_offset_delta_" + metric])
                v.require(abs(diffs[idx] / total - want) < 0.000051, g, a, c, metric, diffs[idx] / total, want)
            check = dict(reviews_each=n, reference_full=len(reference), arm_full=len(candidate))
            u, p, f, rr = summarize(reference[:n], lead, jumps)
            w, q, b, ra = summarize(candidate[:n], lead, jumps)
            check.update(
                gained=len(q.keys() - p.keys()),
                lost=len(p.keys() - q.keys()),
                false_checks_added=len(b - f),
                false_checks_removed=len(f - b),
                repeat_reference=rr,
                repeat_arm=ra,
            )
            for name, x, y in zip(METRICS, u, w):
                check["reference_" + name] = x
                check["arm_" + name] = y
                check["delta_" + name] = y - x
            for name, value in check.items():
                v.require(int(row[name]) == value, filename, g, c, a, name, value, row[name])
            v.require(
                values(row["new_jump_utc"]) == q.keys() - p.keys()
                and values(row["lost_jump_utc"]) == p.keys() - q.keys(),
                filename,
                g,
                a,
                c,
            )
            v.require(
                v.slot(row["reference_last_utc"]) == reference[n - 1]
                and v.slot(row["arm_last_utc"]) == candidate[n - 1],
                filename,
                g,
                a,
                c,
            )
            if not guard and c == "lora":
                for j in jumps:
                    checks = [i for i in range(j - h // 30, j) if lead.get(i) == j]
                    never = all(float(scores[g][t]["lora"]) < v.LORA[h] for t in checks)
                    change = ("kept" if j in p else "gained") if j in q else ("lost" if j in p else "missed")
                    events[g, a, j] = (n, str(never), len(checks), str(p.get(j, "")), str(q.get(j, "")), change)
        v.require(not expected, "missing", filename, len(expected))
    counts["pair_jumps.csv"] = len(events)
    for row in v.rows(result / "pair_jumps.csv"):
        g, a, j = v.group(row), row["arm"], v.slot(row["crossing_utc"])
        want = events.pop((g, a, j))
        found = (
            int(row["reviews_each"]),
            row["original_never_triggered"],
            int(row["eligible_checks"]),
            row["lora_lead_min"],
            row["candidate_lead_min"],
            row["change"],
        )
        v.require(found == want, g, a, j, found, want)
        t = v.slot(row["last_check_utc"])
        v.require(
            t == j - 1
            and float(row["fnu"]) == float(data[t])
            and all(
                float(row[field]) == float(scores[g][t][arm])
                for field, arm in (("last_lora_score", "lora"), ("last_candidate_score", a))
            ),
            g,
            a,
            t,
        )
        for field in ("level_ft", "level_delta_6h_ft", "mud_ft", "flow_cfs", "gao_6h_mm", "nbg_6h_mm"):
            v.require(row[field] == aligned[g[0], t][field], g, a, t, field)
    v.require(not events, "missing pair jump", len(events))
    return {
        "status": "pass",
        "counts": counts,
        "metrics": METRICS,
        "hashes": {n: v.sha256((result / n).read_bytes()).hexdigest() for n in counts},
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--raw", type=Path, required=True)
    p.add_argument("--result", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(audit(args.raw, args.result), indent=2))

"""Outcome-blind work matching and event-level accounting for Hackberry Bay."""

from collections import defaultdict
import csv
from datetime import datetime
import numpy as np
from hydroshield.evaluation.episode_cooldown import outcomes, summarize
from hydroshield.evaluation.hackberry_signals import ARM, digest, apply
from hydroshield.evaluation.rise_feature_compare import first_checks, ranked_checks
from hydroshield.evaluation.rise_feature_probes import pattern

PRIOR = "89fc8450d91ec28baa4ff3f8ba81865fdf50637532d4dc12f8e67e1f2fde3808"


def schedules(indices, times, scores, thresholds):
    dates = [t.date() for t in times]
    full = {arm: first_checks(indices, dates, v, thresholds[arm]) for arm, v in scores.items()}
    b = min(map(len, full.values()))
    common = set.intersection(*({dates[i] for i in v} for v in full.values()))
    if not b or not common:
        raise ValueError("Insufficient support")
    months = {k: [] for k in full}
    for m in range(1, 13):
        rows = {k: [i for i in v if dates[i].month == m] for k, v in full.items()}
        n = min(map(len, rows.values()))
        for k, v in rows.items():
            months[k].extend(v[:n])
    return {
        "native": full,
        "first_B": {k: v[:b] for k, v in full.items()},
        "monthly": months,
        "same_dates": {k: [i for i in v if dates[i] in common] for k, v in full.items()},
        "ranked_days": {k: ranked_checks(indices, dates, v, len(full["lora"])) for k, v in scores.items()},
    }


def make_schedules(site, h, target, indices, times, test, fits):
    col = 1 + int(h == 120)
    rows = site["rows"]
    p = np.array([rows[i][col] for i in indices])
    scores = {"lora": p, "current": np.array([rows[i][0] for i in indices])}
    for arm, x in test.items():
        scores[arm] = apply(p, x, fits[h, target, arm])
    threshold = {a: site["triggers"]["current" if a == "current" else str(h)] for a in scores}
    plan = schedules(indices, times, scores, threshold)
    for arm, c in (("lora", col + 2), ("current", 5)):
        if plan["native"][arm] != [i for i, r in enumerate(rows) if r[c] == 1]:
            raise ValueError("Frozen dispatch changed")
    return plan, scores, threshold


def study_events(rows, times, h, prior):
    leads = [r[6 + int(h == 120)] for r in rows]
    choices = defaultdict(list)
    for i, lead in enumerate(leads):
        if lead and lead > 0:
            choices[i + lead // 30].append(i)
    fnu = [r[0] for r in rows]
    jumps = {e for e in choices if pattern(fnu[e - 5 : e]) == "jump"}
    miss = {e for e in jumps if all(rows[i][3 + int(h == 120)] == 0 for i in choices[e])}
    if digest(prior) != PRIOR:
        raise ValueError("Prior miss ledger changed")
    with prior.open() as f:
        check = {
            datetime.fromisoformat(r["crossing_utc"])
            for r in csv.DictReader(f)
            if int(r["horizon_min"]) == h and r["pattern"] == "jump"
        }
    if (len(choices), len(jumps), len(miss)) != (310, 41, 17 if h == 30 else 22) or {
        times[e] for e in miss
    } != check:
        raise ValueError("Prior misses or denominator differ")
    return leads, choices, jumps, miss


def coverage(meta, indices, x, jumps, miss, choices):
    for a, matrix in x.items():
        ok = {i for i, v in zip(indices, np.isfinite(matrix).all(axis=1), strict=True) if v}
        yield {
            **meta,
            "arm": a,
            "eligible": len(indices),
            "with_features": len(ok),
            "fallback": len(indices) - len(ok),
            "coverage_pct": round(100 * len(ok) / len(indices), 2),
            "jump_last_check": sum(e - 1 in ok for e in jumps),
            "jump_any_check": sum(bool(ok.intersection(choices[e])) for e in jumps),
            "jump_misses_with_any": sum(bool(ok.intersection(choices[e])) for e in miss),
            "jump_misses": len(miss),
        }


def paired(a, b, jumps):
    counts = np.zeros((53, 3), int)
    for (hits, false, _, _), direction in ((a, -1), (b, 1)):
        for k, slots in enumerate([hits.keys() & jumps, false, hits]):
            for i in slots:
                counts[i // 336, k] += direction
    samples = np.random.default_rng(42).integers(0, 53, size=(2000, 53))
    bounds = np.quantile(counts[samples].sum(axis=1), [0.025, 0.975], axis=0, method="inverted_cdf")
    return {
        f"{key}_{limit}": int(bounds[j, i])
        for i, key in enumerate(("jumps", "false", "detected"))
        for j, limit in enumerate(("lo", "hi"))
    }


def summarize_arm(slots, arm, leads, jumps, miss, times, base, control):
    result = outcomes(slots, leads)
    hits, false, unknown, _ = result
    caught = hits.keys() & jumps
    row = {
        "arm": arm,
        **summarize(slots, leads, times, 310),
        "jumps": len(caught),
        "jumps_missed": len(jumps - caught),
        "jumps_pct": round(len(caught) / len(jumps) * 100, 2),
        "jumps_60min_or_more": sum(e - hits[e] >= 2 for e in caught),
        "original_misses_recovered": len(caught & miss),
        "first_review_utc": times[slots[0]].isoformat(),
        "last_review_utc": times[slots[-1]].isoformat(),
    }
    for name, ref in (("lora", base), ("current", control)):
        found = ref[0].keys() & jumps
        comparable = len(slots) == sum(map(len, ref))
        row.update(
            {
                f"vs_{name}_" + k: v
                for k, v in {
                    "gained": len(caught - found),
                    "lost": len(found - caught),
                    "delta_jumps": len(caught) - len(found),
                    "delta_false": len(false) - len(ref[1]),
                    "delta_unknown": len(unknown) - len(ref[2]),
                    "delta_detected": len(hits) - len(ref[0]),
                    "passes_counts": comparable
                    and len(caught) > len(found)
                    and len(false) <= len(ref[1])
                    and len(unknown) <= len(ref[2]),
                    **paired(ref, result, jumps),
                }.items()
            }
        )
    return row, result


def evaluate(meta, site, indices, times, plan, scores, threshold, x, events, tables):
    leads, choices, jumps, miss = events
    rows = site["rows"]
    pos = {i: j for j, i in enumerate(indices)}
    for policy, methods in plan.items():
        if policy != "native" and len(set(map(len, methods.values()))) != 1:
            raise ValueError("Workload mismatch")
        base, control = (outcomes(methods[k], leads) for k in ("lora", "current"))
        for arm, slots in methods.items():
            key = {**meta, "policy": policy, "arm": arm}
            record, (hits, false, unknown, repeats) = summarize_arm(
                slots, arm, leads, jumps, miss, [t.date() for t in times], base, control
            )
            for label, index in (("first", slots[0]), ("last", slots[-1])):
                record[label + "_review_utc"] = times[index].isoformat()
            if record["max_per_day"] != 1 or len(slots) != sum(map(len, (hits, false, unknown, repeats))):
                raise ValueError("Review accounting error")
            tables["comparison"].append({**key, **record})
            for i in slots:
                e = i + leads[i] // 30 if leads[i] > 0 else None
                kind = (
                    "unknown"
                    if i in unknown
                    else "false"
                    if i in false
                    else "repeat"
                    if i in repeats
                    else "jump"
                    if e in jumps
                    else "other_rise"
                )
                tables["reviews"].append(
                    {
                        **key,
                        "check_utc": times[i].isoformat(),
                        "fnu": rows[i][0],
                        "score": scores[arm][pos[i]],
                        "trigger": threshold[arm],
                        "fallback": arm in ARM and not np.isfinite(x[arm][pos[i]]).all(),
                        "result": kind,
                        "lead_min": leads[i] if e else None,
                        "crossing_utc": times[e].isoformat() if e else None,
                    }
                )
            for e in sorted(jumps):
                valid = choices[e]
                qualified = [i for i in valid if scores[arm][pos[i]] >= threshold[arm]]
                native = plan["native"][arm]
                status = (
                    "detected"
                    if e in hits
                    else "ranked_out"
                    if policy == "ranked_days"
                    else "below"
                    if not qualified
                    else "workload_match"
                    if any(i in native for i in qualified)
                    else "day_used"
                )
                tables["jumps"].append(
                    {
                        **key,
                        "crossing_utc": times[e].isoformat(),
                        "prior_fnu": rows[e - 1][0],
                        "step_fnu": round(rows[e - 1][0] - rows[e - 2][0], 6),
                        "crossing_fnu": rows[e][0],
                        "original_never_triggered": e in miss,
                        "eligible_checks": len(valid),
                        "checks_with_inputs": sum(
                            arm not in ARM or np.isfinite(x[arm][pos[i]]).all() for i in valid
                        ),
                        "qualified_checks": len(qualified),
                        "status": status,
                        "matched_lora_hit": e in base[0],
                        "vs_lora": "gained"
                        if e in hits and e not in base[0]
                        else "lost"
                        if e in base[0] and e not in hits
                        else "same",
                        "review_utc": times[hits[e]].isoformat() if e in hits else None,
                        "lead_min": leads[hits[e]] if e in hits else None,
                    }
                )

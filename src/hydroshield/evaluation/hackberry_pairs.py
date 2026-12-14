"""Additional equal-count comparisons when one low-activity arm limits the entire panel."""

import numpy as np
from hydroshield.evaluation.episode_cooldown import outcomes, sample
from hydroshield.evaluation.hackberry_compare import paired
from hydroshield.evaluation.hackberry_signals import ARM


def count(slots, leads, jumps):
    hits, false, unknown, _ = outcomes(slots, leads)
    return np.array(
        [
            len(jumps & hits.keys()),
            len(false),
            len(unknown),
            len(hits),
            sum(e - hits[e] >= 2 for e in jumps & hits.keys()),
        ]
    )


def offsets(series, budget, leads, jumps):
    if len(series) == budget:
        return count(series, leads, jumps)[None, :]
    return np.array([count(sample(series, budget, o), leads, jumps) for o in range(len(series))])


def compare_pairs(meta, full, events, times):
    leads, _, jumps, miss = events
    for ref in ("lora", "current"):
        for arm in ARM:
            left, right = full[ref], full[arm]
            n = min(len(left), len(right))
            a, b = left[:n], right[:n]
            r, s = outcomes(a, leads), outcomes(b, leads)
            found, new = r[0].keys() & jumps, s[0].keys() & jumps
            old = count(a, leads, jumps)
            candidate = count(b, leads, jumps)
            diff = offsets(right, n, leads, jumps) - offsets(left, n, leads, jumps)
            ok = (diff[:, 0] > 0) & (diff[:, 1] <= 0) & (diff[:, 2] <= 0)
            metrics = {"reviews_each": n, "reference_full": len(left), "arm_full": len(right)}
            for i, k in enumerate(("jumps", "false", "unknown", "all_rises", "jumps_60min_or_more")):
                metrics["reference_" + k] = int(old[i])
                metrics["arm_" + k] = int(candidate[i])
                metrics["delta_" + k] = int(candidate[i] - old[i])
                metrics["mean_offset_delta_" + k] = round(float(diff[:, i].mean()), 4)
            yield {
                **meta,
                "reference": ref,
                "arm": arm,
                **metrics,
                "first_B_passes_counts": bool(
                    len(new) > len(found) and len(s[1]) <= len(r[1]) and len(s[2]) <= len(r[2])
                ),
                "gained": len(new - found),
                "false_checks_added": len(set(s[1]) - set(r[1])),
                "false_checks_removed": len(set(r[1]) - set(s[1])),
                "repeat_reference": len(r[3]),
                "repeat_arm": len(s[3]),
                "lost": len(found - new),
                "original_misses_recovered": len(new & miss),
                "new_jump_utc": "|".join(times[e].isoformat() for e in sorted(new - found)),
                "lost_jump_utc": "|".join(times[e].isoformat() for e in sorted(found - new)),
                "reference_last_utc": times[a[-1]].isoformat(),
                "arm_last_utc": times[b[-1]].isoformat(),
                "offsets": len(ok),
                "offsets_passing_counts": int(ok.sum()),
                "offset_pass_pct": round(100 * float(ok.mean()), 2),
                **paired(r, s, jumps),
            }


def ranges(meta, train, cal, test):
    for a in ("level", "flow", "mud", "gao", "nbg"):
        for k, col in enumerate(
            ("last", "delta_1h", "delta_6h") if a not in ("gao", "nbg") else ("last", "sum_3h", "sum_6h")
        ):

            def values(x):
                v = x[a][np.isfinite(x[a]).all(axis=1), k]
                return np.expm1(v) if a in ("gao", "nbg") else v

            t = values(train)
            for period, matrix in (("fit", train), ("calibration", cal), ("test", test)):
                x = values(matrix)
                yield {
                    **meta,
                    "arm": a,
                    "column": col,
                    "period": period,
                    "checks": len(x),
                    **{f"q{q}": round(float(np.percentile(x, q)), 4) for q in (0, 5, 50, 95, 100)},
                    "below_fit_min": int((x < t.min()).sum()),
                    "above_fit_max": int((x > t.max()).sum()),
                }


def flow_guard(train, test, y, scores):
    """Diagnostic only. Revert out-of-range flows to the uncorrected score."""
    result = dict(scores)
    counts = {}
    for a, keys in ARM.items():
        if "flow" not in keys:
            continue
        col = keys.index("flow") * 3
        v = train[a][np.isfinite(train[a]).all(axis=1) & (y >= 0), col]
        outside = np.isfinite(test[a]).all(axis=1) & ((test[a][:, col] < v.min()) | (test[a][:, col] > v.max()))
        result[a] = np.where(outside, scores["lora"], scores[a])
        counts[a] = {
            "fit_min_cfs": float(v.min()),
            "fit_max_cfs": float(v.max()),
            "checks_reverted": int(outside.sum()),
        }
    return result, counts


def cases(meta, full, events, times, records, scores, indices):
    """One row per jump and candidate for the pairwise test against LoRA."""
    leads, choices, jumps, miss = events
    pos = {i: j for j, i in enumerate(indices)}
    for arm in ARM:
        n = min(len(full["lora"]), len(full[arm]))
        ref, alt = (outcomes(full[a][:n], leads)[0] for a in ("lora", arm))
        for e in sorted(jumps):
            j = pos[e - 1]
            yield {
                **meta,
                "arm": arm,
                "reviews_each": n,
                "crossing_utc": times[e].isoformat(),
                "original_never_triggered": e in miss,
                "eligible_checks": len(choices[e]),
                "lora_lead_min": leads[ref[e]] if e in ref else None,
                "candidate_lead_min": leads[alt[e]] if e in alt else None,
                "change": ("gained" if e not in ref else "kept")
                if e in alt
                else ("lost" if e in ref else "missed"),
                "last_check_utc": times[e - 1].isoformat(),
                "last_lora_score": scores["lora"][j],
                "last_candidate_score": scores[arm][j],
                **{
                    k: records[j][k]
                    for k in (
                        "fnu",
                        "level_ft",
                        "level_delta_6h_ft",
                        "mud_ft",
                        "flow_cfs",
                        "gao_6h_mm",
                        "nbg_6h_mm",
                    )
                },
            }

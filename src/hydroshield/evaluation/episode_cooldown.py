"""Frozen threshold review timing. Selection functions cannot access outcomes."""

from collections import Counter
from datetime import timedelta
from statistics import median

HOURS = (2, 4, 6, 12)


def dispatch(qualified, dates, hours, *, carry):
    """Start one episode on a False -> True transition, including after an unavailable slot.

    A suppressed episode does not start or extend a timer. If carry is true, one
    credit arrives on the first qualifying check of each UTC day, as for daily
    dispatch. Unused credits roll forward. A review immediately spends one.
    """
    if hours not in HOURS or len(qualified) != len(dates):
        raise ValueError("Incompatible clock or cooldown")
    daily, onsets, scheduled = [], [], []
    credits = 0
    for i, active in enumerate(qualified):
        if not active:
            continue
        if not daily or dates[i] != dates[daily[-1]]:
            daily.append(i)
            credits += 1
        if i and qualified[i - 1]:
            continue
        onsets.append(i)
        if scheduled and i - scheduled[-1] < 2 * hours:
            continue
        if carry and not credits:
            continue
        scheduled.append(i)
        if carry:
            credits -= 1
    return daily, onsets, scheduled


def sample(slots, budget, offset=None):
    """Outcome-blind retrospective sampling at equal intervals in candidate order."""
    total = len(slots)
    if offset is None:
        offset = total // 2
    if budget <= 0 or budget > total or not 0 <= offset < total:
        raise ValueError("Invalid review count or offset")
    return [slots[(j * total + offset) // budget] for j in range(budget)]


def outcomes(selected, leads):
    hits, false, unknown, repeats = {}, [], [], []
    previous = -1
    for i in selected:
        if i <= previous or leads[i] not in (-1, 0, 30, 60, 90, 120):
            raise ValueError("Each review needs a unique ordered eligible check")
        previous = i
        if leads[i] == -1:
            unknown.append(i)
        elif leads[i] == 0:
            false.append(i)
        else:
            event = i + leads[i] // 30
            if event in hits:
                repeats.append(i)
            else:
                hits[event] = i
    return hits, false, unknown, repeats


def summarize(selected, leads, dates, reachable):
    hits, false, unknown, repeat = outcomes(selected, leads)
    counts = Counter(dates[i] for i in selected)
    return {
        "reviews": len(selected),
        "detected": len(hits),
        "missed": reachable - len(hits),
        "false": len(false),
        "unknown": len(unknown),
        "repeat_hits": len(repeat),
        "days_reviewed": len(counts),
        "multi_review_days": sum(n > 1 for n in counts.values()),
        "max_per_day": max(counts.values(), default=0),
        "median_lead_min": median(leads[i] for i in hits.values()) if hits else None,
    }


def paired(baseline, proposed, leads, dates, reachable):
    if len(baseline) != len(proposed):
        raise ValueError("Actual review counts must be equal")
    a = outcomes(baseline, leads)[0]
    b = outcomes(proposed, leads)[0]
    before = summarize(baseline, leads, dates, reachable)
    after = summarize(proposed, leads, dates, reachable)
    return {
        "reviews_each": len(baseline),
        "reachable": reachable,
        **{f"daily_{k}": v for k, v in before.items() if k != "reviews"},
        **{f"episode_{k}": v for k, v in after.items() if k != "reviews"},
        "delta_detected": len(b) - len(a),
        "delta_false": after["false"] - before["false"],
        "delta_unknown": after["unknown"] - before["unknown"],
        "recovered": len(b.keys() - a.keys()),
        "lost": len(a.keys() - b.keys()),
        "both_detected": len(a.keys() & b.keys()),
        "same_review_times": len(set(baseline) & set(proposed)),
        "earlier_shared": sum(b[e] < a[e] for e in a.keys() & b.keys()),
        "later_shared": sum(b[e] > a[e] for e in a.keys() & b.keys()),
    }


def sensitivity(slots, budget, leads):
    """Every equally likely offset has the same exact budget. This is not a confidence interval."""
    scores = []
    for offset in range(len(slots)):
        groups = outcomes(sample(slots, budget, offset), leads)
        scores.append(tuple(map(len, groups)))
    result = {"offsets": len(scores)}
    for idx, name in enumerate(("detected", "false", "unknown", "repeat_hits")):
        values = [r[idx] for r in scores]
        result["mean_" + name] = round(sum(values) / len(values), 4)
        result["min_" + name] = min(values)
        result["max_" + name] = max(values)
    return result, scores


def intervals(daily, candidate, leads, times):
    """Descriptive paired resampling over the full study year, seven-day blocks, matching the parent study."""
    import numpy as np

    start = times[0].replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    counts = np.zeros((53, 2), dtype=int)
    for slots, sign in ((candidate, 1), (daily, -1)):
        hits, false, _, _ = outcomes(slots, leads)
        for col, events in enumerate((hits, false)):
            for i in events:
                counts[(times[i] - start) // timedelta(days=7), col] += sign
    rolling = np.random.default_rng(42).integers(0, 53, size=(2000, 53))
    lo, hi = np.quantile(counts[rolling].sum(axis=1), [0.025, 0.975], axis=0, method="inverted_cdf")
    return {
        "delta_detected_low": int(lo[0]),
        "delta_detected_high": int(hi[0]),
        "delta_false_low": int(lo[1]),
        "delta_false_high": int(hi[1]),
    }


def compare(site, minutes, method, reference):
    from datetime import datetime

    offset = int(minutes == 120)
    if minutes not in (30, 120) or method not in ("lora", "current"):
        raise ValueError("Unexpected model or horizon")
    start = datetime.fromisoformat(site["start"])
    times = [start + i * timedelta(minutes=30) for i in range(len(site["rows"]))]
    dates = [t.date() for t in times]
    rows = site["rows"]
    threshold = site["triggers"][str(minutes) if method == "lora" else "current"]
    col = 1 + offset if method == "lora" else 0
    qualified = [r[1] is not None and r[col] >= threshold for r in rows]
    original = [i for i, r in enumerate(rows) if r[3 + offset if method == "lora" else 5] == 1]
    shared = min(reference["methods"][name]["reviews"] for name in ("current", "lora"))
    reachable = reference["eligible_crossings"]
    results = []
    for hours in HOURS:
        daily, onsets, native = dispatch(qualified, dates, hours, carry=False)
        _, _, online = dispatch(qualified, dates, hours, carry=True)
        if daily != original or len(online) > len(daily):
            raise ValueError("Unexpected daily policy or excess review spending")
        if len(native) < len(daily):
            raise ValueError("Cannot match entire daily budget without duplicating reviews")
        common = min(len(daily), len(online))
        midpoint = sample(native, len(daily))
        same_daily = sample(daily, shared)
        same_episode = sample(native, shared)
        # All selections above use only flags, dates and counts. Only now access labels.
        leads = [r[6 + offset] for r in rows]
        scope = {"station": site["station"], "horizon_min": minutes, "method": method, "cooldown_hours": hours}
        base = summarize(daily, leads, dates, reachable)
        raw = summarize(native, leads, dates, reachable)
        causal = {
            **scope,
            "published_daily_reviews": len(daily),
            "unspent_credits": len(daily) - common,
            **paired(daily[:common], online, leads, dates, reachable),
            **intervals(daily[:common], online, leads, times),
        }
        phase_stats, phases = sensitivity(native, len(daily), leads)
        better = sum(
            hit > base["detected"] and false <= base["false"] and unknown <= base["unknown"]
            for hit, false, unknown, _ in phases
        )
        matched = {
            **scope,
            "all_episodes": len(onsets),
            **{"raw_" + k: v for k, v in raw.items()},
            **paired(daily, midpoint, leads, dates, reachable),
            **phase_stats,
            "offsets_more_hits_no_more_false_or_unknown": better,
        }
        cross = {
            **scope,
            **paired(same_daily, same_episode, leads, dates, reachable),
            **{"daily_" + k: v for k, v in sensitivity(daily, shared, leads)[0].items()},
            **{"episode_" + k: v for k, v in sensitivity(native, shared, leads)[0].items()},
        }
        plans = {
            "chronological": (daily[:common], online),
            "full_budget": (daily, midpoint),
            "common_budget": (same_daily, same_episode),
        }
        results.append((scope, causal, matched, cross, plans, native, times, leads))
    return results

"""A causal single daily slot and a separate retrospective workload comparison."""

from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from math import isfinite
import numpy as np

from hydroshield.evaluation.rise_replay import STEP, observed_crossings, outcome

DELAYS = (0, 15, 30, 60, 120)
MAIN = ("both", "current", "logistic")
ALL = MAIN + ("short", "long")
MINUTE = timedelta(minutes=1)


def triggers(row, limits):
    """The scheduler cannot see future sensor outcomes or the previous dual budget."""
    flags = {}
    for score, role in (("lora", "both"), ("logistic", "logistic")):
        sides = []
        for h, side in (("30", "short"), ("120", "long")):
            x = row[f"{score}_{h}"]
            if not isfinite(x) or not 0 <= x <= 1:
                raise ValueError("Invalid score")
            if x >= limits[h][score]:
                sides.append(side)
                if score == "lora":
                    flags[side] = side
        if sides:
            flags[role] = "both" if len(sides) == 2 else sides[0]
    if row["fnu"] >= limits["30"]["current"]:
        flags["current"] = "current"
    return flags


def daily(rows, limits, delay):
    if type(delay) is not int or delay not in DELAYS:
        raise ValueError("Unsupported delivery delay")
    picked = {method: [] for method in ALL}
    prev = None
    for row in rows:
        at = datetime.fromisoformat(row["at_utc"])
        if at.tzinfo != UTC or (prev and at <= prev):
            raise ValueError("Expected strictly ordered UTC checks")
        prev = at
        if row["lora_30"] is None:
            continue
        receipt = at + delay * MINUTE
        for key, signal in triggers(row, limits).items():
            calls = picked[key]
            if not calls or calls[-1][1].date() != receipt.date():
                calls.append((at, receipt, signal))
    return picked


def match_monthly(schedule):
    groups = defaultdict(lambda: {k: [] for k in MAIN})
    for method in MAIN:
        for check in schedule[method]:
            groups[check[1].strftime("%Y-%m")][method].append(check)
    kept = {k: [] for k in MAIN}
    quotas = []
    for month, months in sorted(groups.items()):
        counts = {k: len(v) for k, v in months.items()}
        n = min(counts.values())
        for k in MAIN:
            kept[k].extend(months[k][:n])
        quotas.append(dict(receipt_month=month, **counts, matched_each=n))
    return kept, quotas


def label(at, points, horizon):
    y = outcome(at, points, 60.3, horizon)
    if not y.known:
        return -1
    return (y.crossing - at) // MINUTE if y.crossing is not None else 0


def reachable(queue, points, h):
    return {origin.at + d * MINUTE for origin in queue if (d := label(origin.at, points, h)) > 0}


def jump(at, points):
    history = [points[at - i * STEP] for i in (5, 4, 3, 2, 1)]
    return max(history) <= 60.3 and round(history[-1] - history[-2], 6) >= 10


def assess(selections, points, h, events):
    seen = set()
    timely = set()
    false = set()
    counts = Counter()
    receipts = []
    for at, received, signal in selections:
        lead = label(at, points, h)
        event = at + lead * MINUTE if lead > 0 else None
        if lead < 0:
            status = "unknown"
        elif lead == 0:
            status = "false"
            false.add(received)
        elif event in seen:
            status = "repeat"
        else:
            if event not in events:
                raise ValueError("Unreachable selection")
            seen.add(event)
            status = "useful" if event > received else "late"
            if status == "useful":
                timely.add(event)
            if jump(event, points):
                counts["jumps"] += 1
                counts["early_jumps"] += int(event - received >= 60 * MINUTE)
        counts[status] += 1
        receipts.append((lead, status, event.isoformat() if event else ""))
    selected = len(selections)
    if len(seen) + len(false) + counts["unknown"] + counts["repeat"] != selected:
        raise ValueError("Incomplete review ledger")
    stats = dict(
        reviews=selected,
        detected=len(seen),
        reachable=len(events),
        missed=len(events) - len(seen),
        **{key: counts[key] for key in ("useful", "late", "false", "unknown", "repeat", "jumps", "early_jumps")},
    )
    return stats, receipts, {"useful": timely, "false": false}


def intervals(a, b, start, stop):
    """Pairs on contiguous seven-day UTC blocks, with the last block allowed to be shorter."""
    first = start.date()
    last = max([(stop - STEP).date()] + [t.date() for group in (a, b) for times in group.values() for t in times])
    nblocks = (last - first).days // 7 + 1
    delta = np.zeros((nblocks, 2), dtype=int)
    for stream, sign in ((a, 1), (b, -1)):
        for j, key in enumerate(("useful", "false")):
            for when in stream[key]:
                delta[(when.date() - first).days // 7, j] += sign
    draws = np.random.default_rng(42).integers(0, nblocks, (2000, nblocks))
    samples = delta[draws].sum(axis=1)
    result = {"blocks": nblocks}
    for i, key in enumerate(("useful", "false")):
        lower, upper = np.percentile(samples[:, i], [2.5, 97.5])
        result.update(
            {key + "_change": int(delta[:, i].sum()), key + "_lo": float(lower), key + "_hi": float(upper)}
        )
    return result


def run_cohort(cohort, start, points, queue, grid, limits, tables):
    cross = observed_crossings(points, 60.3)
    events = {h: reachable(queue, points, h) for h in (30, 120)}
    base = daily(grid, limits, 0)
    old = {at for method in ("short", "long") for at, _, _ in base[method]}
    second = sum(n == 2 for n in Counter(t.date() for t in old).values())
    original_checks = [(t, t, "separate") for t in sorted(old)]
    separate = {str(h): assess(original_checks, points, h, events[h])[0] for h in (30, 120)}
    if {at for at, _, _ in base["both"]} != {
        min(t for t in old if t.date() == d) for d in {t.date() for t in old}
    }:
        raise ValueError("Shared choice must be the first separate review on that day")
    if len(base["both"]) != len(old) - second:
        raise ValueError("Shared schedule differs from earliest individual signal")
    for delay in DELAYS:
        native = daily(grid, limits, delay)
        matched, quotas = match_monthly(native)
        meta = dict(cohort=cohort, delay_min=delay)
        tables["quotas"].extend({**meta, **q} for q in quotas)
        for policy, schedules in (("native", native), ("monthly", matched)):
            for_compare = {}
            for method, records in schedules.items():
                group = dict(**meta, policy=policy, method=method)
                ledger = {}
                for h in (30, 120):
                    result, ledger[h], for_compare[method, h] = assess(records, points, h, events[h])
                    tables["metrics"].append(dict(**group, horizon_min=h, **result))
                for (t, receipt, signal), short, long in zip(records, ledger[30], ledger[120], strict=True):
                    tables["reviews"].append(
                        dict(
                            **group,
                            at_utc=t.isoformat(),
                            receipt_utc=receipt.isoformat(),
                            signal=signal,
                            lead_30=short[0],
                            lead_120=long[0],
                            status_30=short[1],
                            status_120=long[1],
                            crossing_30=short[2],
                            crossing_120=long[2],
                        )
                    )
            if policy == "monthly":
                for ref in ("current", "logistic"):
                    for h in (30, 120):
                        diff = intervals(
                            for_compare["both", h], for_compare[ref, h], start, start + len(grid) * STEP
                        )
                        tables["paired"].append(dict(**meta, horizon_min=h, reference=ref, **diff))
    return dict(
        approved=len(points),
        scheduled=len(grid),
        eligible=len(queue),
        first_utc=min(points).isoformat(),
        last_utc=max(points).isoformat(),
        observed_crossings=len(cross),
        reachable={str(h): len(ev) for h, ev in events.items()},
        separate_review_times=len(old),
        separate_zero_delay=separate,
        two_review_days=second,
    )

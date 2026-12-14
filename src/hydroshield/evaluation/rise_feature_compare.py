"""Separate review selection from outcome matching in the USGS feature screen."""

from collections import Counter, defaultdict
from datetime import datetime

import numpy as np

from hydroshield.evaluation.episode_cooldown import intervals, outcomes, sensitivity, summarize
from hydroshield.evaluation.rise_feature_probes import arm_scores, transform
from hydroshield.evaluation.rise_replay import STEP


def first_checks(eligible, dates, values, threshold):
    if len(eligible) != len(values) or not np.isfinite(values).all() or not np.isfinite(threshold):
        raise ValueError("Invalid scoring stream")
    by_day = {}
    for i, value in zip(eligible, values, strict=True):
        if value >= threshold:
            by_day.setdefault(dates[i], i)
    return list(by_day.values())


def ranked_checks(eligible, dates, values, budget):
    """Retrospective top day peaks, resolving ties by earlier check."""
    best = {}
    for i, level in zip(eligible, values, strict=True):
        day = dates[i]
        if day not in best or level > best[day][0]:
            best[day] = (float(level), i)
    if not 0 < budget <= len(best):
        raise ValueError("Insufficient eligible dates")
    return sorted(i for _, i in sorted(best.values(), key=lambda pair: (-pair[0], pair[1]))[:budget])


def select(site, h, fits, triggers):
    rows = site["rows"]
    j = int(h == 120)
    times = [datetime.fromisoformat(site["start"]) + i * STEP for i in range(len(rows))]
    dates = [t.date() for t in times]
    fnu = [r[0] for r in rows]
    eligible = [i for i, r in enumerate(rows) if r[1 + j] is not None]
    matrix = np.asarray([transform(fnu[i - 4 : i + 1]) for i in eligible], dtype=np.float32)
    scores = arm_scores(fits, matrix, [rows[i][1 + j] for i in eligible], [fnu[i] for i in eligible])
    full = {a: first_checks(eligible, dates, s, triggers[a]) for a, s in scores.items()}
    for name, col in (("lora", 3 + j), ("current", 5)):
        if full[name] != [i for i, r in enumerate(rows) if r[col] == 1]:
            raise ValueError("Original selection mismatch")
    budget = min(map(len, full.values()))
    if budget == 0:
        raise ValueError("No common workload")
    plans = {
        "native": full,
        "first_B": {a: v[:budget] for a, v in full.items()},
        "ranked_days": {a: ranked_checks(eligible, dates, s, len(full["lora"])) for a, s in scores.items()},
    }
    indexed = {name: dict(zip(eligible, values, strict=True)) for name, values in scores.items()}
    return times, dates, indexed, plans


def pass_counts(a, b, prefix=""):
    return bool(
        a[prefix + "detected"] > b[prefix + "detected"]
        and a[prefix + "false"] <= b[prefix + "false"]
        and a[prefix + "unknown"] <= b[prefix + "unknown"]
    )


def compare(site, h, reference, fits, details):
    triggers = details["triggers"]
    times, dates, scores, plans = select(site, h, fits, triggers)
    # Labels become visible only after the three complete review schedules are fixed.
    leads = [r[6 + int(h == 120)] for r in site["rows"]]
    choices = defaultdict(list)
    for i, lead in enumerate(leads):
        if lead and lead > 0:
            choices[i + lead // 30].append(i)
    targets = {e for e, z in choices.items() if all(scores["lora"][i] < triggers["lora"] for i in z)}
    if len(choices) != reference["eligible_crossings"]:
        raise ValueError("Unexpected distinct event count")
    scope = {"station": site["station"], "horizon_min": h}
    aggregates, selected, contrast = [], [], []
    events = {}
    for policy, schedule in plans.items():
        result = {}
        hits = {}
        for arm, picks in schedule.items():
            daily = plans["native"][arm]
            hit, _, _, repeated = outcomes(picks, leads)
            hits[arm] = hit
            current = summarize(picks, leads, dates, len(choices))
            if policy == "native" and arm in ("lora", "current", "logistic"):
                for key in ("detected", "false", "unknown", "reviews", "missed"):
                    if current[key] != reference["methods"][arm][key]:
                        raise ValueError(f"Original report mismatch in {arm}/{key}")
            if policy == "first_B":
                current.update(sensitivity(daily, len(picks), leads)[0])
            row = {
                **scope,
                "comparison": policy,
                "arm": arm,
                "trigger": triggers[arm] if policy != "ranked_days" else None,
                "last_review_utc": times[picks[-1]].isoformat(),
                "recovered_never_triggered": len(targets & set(hit)),
                **current,
            }
            result[arm] = row
            for i in picks:
                lead = leads[i]
                event = i + lead // 30 if lead > 0 else None
                selected.append(
                    {
                        **scope,
                        "comparison": policy,
                        "arm": arm,
                        "review_utc": times[i].isoformat(),
                        "fnu": site["rows"][i][0],
                        "score_or_fnu": float(scores[arm][i]),
                        "outcome": "repeat"
                        if i in repeated
                        else "hit"
                        if event
                        else "unknown"
                        if lead < 0
                        else "false",
                        "crossing_utc": times[event].isoformat() if event else "",
                        "original_lora_never_triggered": event in targets,
                    }
                )
        events[policy] = hits
        for arm, row in result.items():
            row["gained_vs_lora"] = len(hits[arm].keys() - hits["lora"].keys())
            row["lost_vs_lora"] = len(hits["lora"].keys() - hits[arm].keys())
            if policy != "native":
                if len(set(map(len, schedule.values()))) != 1:
                    raise ValueError("Not matched")
                for control in ("lora", "logistic", "current"):
                    if control == arm:
                        continue
                    b = result[control]
                    test = {
                        **scope,
                        "comparison": policy,
                        "arm": arm,
                        "control": control,
                        "reviews_each": row["reviews"],
                        "extra_hits": row["detected"] - b["detected"],
                        "extra_false": row["false"] - b["false"],
                        "extra_unknown": row["unknown"] - b["unknown"],
                        "gained": len(hits[arm].keys() - hits[control].keys()),
                        "lost": len(hits[control].keys() - hits[arm].keys()),
                        "more_hits_no_extra_false_or_unknown": pass_counts(row, b),
                        **intervals(schedule[control], schedule[arm], leads, times),
                    }
                    if policy == "first_B":
                        test["offset_means_pass"] = pass_counts(row, b, "mean_")
                        for key in ("detected", "false", "unknown"):
                            test["offset_delta_" + key] = round(row["mean_" + key] - b["mean_" + key], 4)
                    else:
                        test.update(
                            offset_means_pass=None,
                            offset_delta_detected=None,
                            offset_delta_false=None,
                            offset_delta_unknown=None,
                        )
                    contrast.append(test)
            aggregates.append(row)
    return dict(
        totals=aggregates,
        reviews=selected,
        pairs=contrast,
        targets=targets,
        opportunities=choices,
        events=events,
        times=times,
        scores=scores,
        plans=plans,
    )


def trace_changes(report, site, h, thresholds):
    """Match each originally silent rise to all probes, including those later blocked."""
    rows = []
    for event in sorted(report["targets"]):
        choices = report["opportunities"][event]
        for arm, values in report["scores"].items():
            best = max(choices, key=values.get)
            full = report["events"]["native"][arm]
            first = report["events"]["first_B"][arm]
            ranking = report["events"]["ranked_days"][arm]
            rows.append(
                {
                    "station": site["station"],
                    "horizon_min": h,
                    "crossing_utc": report["times"][event].isoformat(),
                    "arm": arm,
                    "best_check_utc": report["times"][best].isoformat(),
                    "best_score_or_fnu": float(values[best]),
                    "trigger": thresholds[arm],
                    "native_result": "hit"
                    if event in full
                    else "blocked"
                    if values[best] >= thresholds[arm]
                    else "below",
                    "first_B_hit": event in first,
                    "ranked_days_hit": event in ranking,
                    "matched_lead_min": (event - first[event]) * 30 if event in first else None,
                }
            )
    return rows


def monthly_check(site, h, report):
    """Additional sensitivity to different end dates. Match number of reviews within each month."""
    times = report["times"]
    leads = [r[6 + int(h == 120)] for r in site["rows"]]
    calendars = report["plans"]["native"]
    groups = defaultdict(lambda: defaultdict(list))
    for arm, picks in calendars.items():
        for i in picks:
            groups[times[i].month][arm].append(i)
    if any(
        len(report["events"]["native"][arm]) != sum(leads[i] > 0 for i in picks) for arm, picks in calendars.items()
    ):
        raise ValueError("A repeated event would invalidate monthly additive accounting")
    minima = {m: min(len(slots[a]) for a in calendars) for m, slots in groups.items()}
    results = []
    for arm in calendars:
        totals = Counter()
        for m, amount in minima.items():
            if amount == 0:
                continue
            slots = groups[m][arm]
            # Every native review has inclusion probability amount/len(slots)
            # under uniform offsets, with exactly 'amount' selected in this month.
            for i in slots:
                key = "detected" if leads[i] > 0 else "false" if leads[i] == 0 else "unknown"
                totals[key] += amount / len(slots)
                if leads[i] > 0 and i + leads[i] // 30 in report["targets"]:
                    totals["rescued"] += amount / len(slots)
        results.append(
            {
                "station": site["station"],
                "horizon_min": h,
                "arm": arm,
                "matched_reviews": sum(minima.values()),
                "monthly_counts_jan_to_dec": " | ".join(str(minima.get(m, 0)) for m in range(1, 13)),
                **{"mean_" + k: round(totals[k], 5) for k in ("detected", "false", "unknown", "rescued")},
            }
        )
    return results

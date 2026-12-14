"""Audit historical reviews separately from distinct sensor crossings, without refitting."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from statistics import median

STEP = timedelta(minutes=30)
STATUS = {0: "below", 1: "reviewed", 2: "blocked", None: "unavailable"}


def capacity(edges: dict[int, set]) -> int:
    """Hindsight bound. Match a distinct event to one eligible forecast day, including across midnight."""
    owners = {}

    def assign(event, seen):
        for day in sorted(edges[event]):
            if day not in seen:
                seen.add(day)
                if day not in owners or assign(owners[day], seen):
                    owners[day] = event
                    return True
        return False

    return sum(assign(event, set()) for event in edges)


def audit(site, minutes, reference, zero_change):
    """Return matched crossing, selected review and trigger disagreement ledgers."""
    if minutes not in (30, 120):
        raise ValueError("Only the two frozen study horizons are supported")
    k = int(minutes == 120)
    rows, cutoff = site["rows"], site["cutoff_fnu"]
    clock = datetime.fromisoformat(site["start"])
    times = [clock + i * STEP for i in range(len(rows))]
    days = [t.date() for t in times]
    v = [row[0] for row in rows]
    leads = [row[6 + k] for row in rows]
    origins = [i for i, lead in enumerate(leads) if lead is not None]
    flags = {"lora": [r[3 + k] for r in rows], "current": [r[5] for r in rows]}
    selected = {name: {days[i]: i for i in origins if f[i] == 1} for name, f in flags.items()}
    limits = site["triggers"]
    threshold = limits[str(minutes)]
    scope = {"station": site["station"], "horizon_min": minutes}

    def stamp(i):
        return times[i].isoformat() if i is not None and 0 <= i < len(v) else ""

    def observed(i):
        return v[i] if 0 <= i < len(v) else None

    def kind(i):
        return "unknown" if leads[i] < 0 else "false" if leads[i] == 0 else "hit"

    def details(i):
        return {
            **scope,
            "check_utc": stamp(i),
            "fnu_120m_before": v[i - 4],
            "fnu_30m_before": v[i - 1],
            "current_fnu": v[i],
            "lora_score": rows[i][1 + k],
            "lora_trigger": threshold,
            "current_trigger_fnu": round(limits["current"], 8),
            "lora_status": STATUS[flags["lora"][i]],
            "current_status": STATUS[flags["current"][i]],
            "score_if_changes_zero": zero_change[i],
            "window": kind(i),
            "lead_min_if_crossed": leads[i] if leads[i] > 0 else None,
            "crossing_utc": stamp(i + leads[i] // 30) if leads[i] > 0 else "",
            "next_fnu": observed(i + 1),
        }

    def followup(i):
        # Extend a known negative to two hours, or to four hours for the longer forecast.
        for lag in range(minutes // 30 + 1, (120 if minutes == 30 else 240) // 30 + 1):
            if observed(i + lag) is None:
                return "unknown"
            if v[i + lag] > cutoff:
                return "later_crossing"
        return "none"

    opportunities = defaultdict(list)
    for i in origins:
        if leads[i] > 0:
            opportunities[i + leads[i] // 30].append(i)
    crossings = [j for j in range(1, len(rows)) if None not in (v[j - 1], v[j]) and v[j - 1] <= cutoff < v[j]]
    if set(opportunities) - set(crossings) or len(opportunities) != reference["eligible_crossings"]:
        raise ValueError("Crossing inventory does not match published evaluation")
    out, reviews, disagreements = [], [], []
    blocked = {name: defaultdict(set) for name in flags}
    for j in crossings:
        choices = opportunities.get(j, [])
        record = {
            **scope,
            "crossing_utc": stamp(j),
            "prior_fnu": v[j - 1],
            "crossing_fnu": v[j],
            "next_fnu": observed(j + 1),
            "eligible_checks": len(choices),
            "max_lora_score": max((rows[i][1 + k] for i in choices), default=None),
            "lora_trigger": threshold,
            "current_trigger_fnu": round(limits["current"], 8),
        }
        for name, f in flags.items():
            hits = [i for i in choices if f[i] == 1]
            held = [i for i in choices if f[i] == 2]
            reason = "unreachable" if not choices else "hit" if hits else "blocked" if held else "below"
            earlier = sorted({selected[name][days[i]] for i in held}) if reason == "blocked" else []
            for i in earlier:
                blocked[name][i].add(j)
            record.update(
                {
                    name: reason,
                    name + "_first_review_utc": stamp(hits[0]) if hits else "",
                    name + "_lead_min": leads[hits[0]] if hits else None,
                    name + "_qualifying_checks": len(hits) + len(held),
                    name + "_prior_review_utc": " | ".join(stamp(i) for i in earlier),
                    name + "_prior_result": " | ".join(sorted({kind(i) for i in earlier})),
                }
            )
        out.append(record)

    result = {
        "observed": len(crossings),
        "reachable": len(opportunities),
        "eligible_checks": len(origins),
        "reachable_on_dates": len({days[j] for j in opportunities}),
        "next_at_or_below": sum(observed(j + 1) is not None and v[j + 1] <= cutoff for j in opportunities),
        "next_unknown": sum(observed(j + 1) is None for j in opportunities),
        "perfect_hindsight_ceiling": capacity({j: {days[i] for i in z} for j, z in opportunities.items()}),
        "event_pairs_lora_then_current": dict(Counter(r["lora"] + "/" + r["current"] for r in out)),
        "shared_hit_lora_timing": dict(
            Counter(
                "earlier"
                if r["lora_lead_min"] > r["current_lead_min"]
                else "later"
                if r["lora_lead_min"] < r["current_lead_min"]
                else "same"
                for r in out
                if r["lora"] == r["current"] == "hit"
            )
        ),
        "paired_difference": reference["paired_crossing_differences"]["current"],
    }
    false_sets = {}
    for name, f in flags.items():
        picks = list(selected[name].values())
        for i in picks:
            reviews.append(
                {
                    **details(i),
                    "method": name,
                    "later_check_to_min": (120 if minutes == 30 else 240) if kind(i) == "false" else None,
                    "later_result": followup(i) if kind(i) == "false" else "",
                    "blocked_rises": len(blocked[name][i]),
                }
            )
        above = [i for i in origins if f[i] in (1, 2)]
        false = {i for i in picks if kind(i) == "false"}
        false_sets[name] = false
        groups = Counter(r[name] for r in out)
        expected = reference["methods"][name]
        measured = dict(
            reviews=len(picks),
            detected=groups["hit"],
            missed=groups["below"] + groups["blocked"],
            false=len(false),
            unknown=sum(kind(i) == "unknown" for i in picks),
        )
        if any(expected[key] != val for key, val in measured.items()):
            raise ValueError("Dispatch or labels disagree with the original report")
        result[name] = {
            **measured,
            "never_triggered": groups["below"],
            "cap_blocked": groups["blocked"],
            "blocked_after": dict(Counter(r[name + "_prior_result"] for r in out if r[name] == "blocked")),
            "false_reviews_blocking_rises": sum(bool(blocked[name][i]) for i in false),
            "false_then_fell": sum(v[i + 1] < v[i] for i in false),
            "false_followup": dict(Counter(followup(i) for i in false)),
            "uncapped": dict(
                reviews=len(above),
                detected=groups["hit"] + groups["blocked"],
                false=sum(kind(i) == "false" for i in above),
                unknown=sum(kind(i) == "unknown" for i in above),
            ),
            "ceiling_given_triggers": capacity({j: {days[i] for i in z if f[i]} for j, z in opportunities.items()}),
            "average_precision": expected["ap"],
            "retrospective_equal_budget": expected["equal_budget"],
        }
    result["same_false_timestamp"] = len(false_sets["lora"] & false_sets["current"])
    for name in flags:
        other = "current" if name == "lora" else "lora"
        unique = [i for i in origins if flags[name][i] and not flags[other][i]]
        disagreements.extend({**details(i), "trigger_only": name} for i in unique)
        subset = [i for i in unique if flags[name][i] == 1]
        fp = [i for i in subset if kind(i) == "false"]
        result[name]["only_this_trigger"] = {
            "windows": len(unique),
            "outcomes": dict(Counter(kind(i) for i in unique)),
            "prior_30m_rising": sum(v[i] > v[i - 1] for i in unique),
            "prior_30m_falling": sum(v[i] < v[i - 1] for i in unique),
            "median_FNU": median(v[i] for i in unique) if unique else None,
            "median_change_30m": round(median(v[i] - v[i - 1] for i in unique), 4) if unique else None,
            "reversed_by_zero_changes": sum((zero_change[i] >= threshold) != (name == "lora") for i in unique),
            "selected": len(subset),
            "selected_outcomes": dict(Counter(kind(i) for i in subset)),
            "false_preceded_by_increase": sum(v[i] > v[i - 1] for i in fp),
            "false_preceded_by_decrease": sum(v[i] < v[i - 1] for i in fp),
            "false_peak": sum(v[i - 1] < v[i] > v[i + 1] for i in fp),
        }
    return result, out, reviews, disagreements

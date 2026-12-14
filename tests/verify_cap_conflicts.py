"""Rebuild zero-delay LoRA conflicts from the public half-hour grid and audit the review ledger."""

import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from hashlib import sha256
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "outputs/Station-replay/shared"
PINS = {
    "reviews": "37567baa2cdb78becade601c130a82c5d858009c58c4ff0db5101cef6145b89b",
    "grid": "10fe322c98a4509885f3db5d3e91b4b628836949d3142cc0835d906c4905ebe6",
    "metrics": "bdf3ff6f18dacd65cc8df20ce0b20c4f5915fdc1c8833cf9107fd6ee187b3093",
}
TRIGGERS = {"short": ("lora_30", 0.12822569906711578), "long": ("lora_120", 0.3063361421227455)}
NAMES = {"hackberry_2025": "Hackberry 2025", "empire_2025": "Empire 2025", "hackberry_2026": "Hackberry 2026"}


def check(ok):
    if not ok:
        raise ValueError("Pinned grids, outcomes or conflict counts changed")


def read(root, name):
    data = (root / f"{name}.csv").read_bytes()
    check(sha256(data).hexdigest() == PINS[name])
    for r in csv.DictReader(StringIO(data.decode())):
        if name == "grid" or (
            r["policy"] == "native" and r["delay_min"] == "0" and r["method"] in ("short", "long", "both")
        ):
            yield r


def outcome(points, at, horizon):
    for minutes in range(30, horizon + 1, 30):
        when = at + timedelta(minutes=minutes)
        if when not in points:
            return "unknown", ""
        if points[when] > 60.3:
            return "hit", when.isoformat()
    return "false", ""


def audit(root):
    checks, totals = {}, {}
    for r in read(root, "reviews"):
        check(r["receipt_utc"] == r["at_utc"])
        checks[r["cohort"], r["method"], r["at_utc"]] = r
    for r in read(root, "metrics"):
        totals[r["cohort"], r["method"], int(r["horizon_min"])] = r
    points = defaultdict(dict)
    schedules = defaultdict(lambda: {"short": {}, "long": {}, "both": {}})
    for r in read(root, "grid"):
        site, at = r["cohort"], datetime.fromisoformat(r["at_utc"])
        if r["fnu"]:
            points[site][at] = float(r["fnu"])
        for name, (field, limit) in TRIGGERS.items():
            if r[field] and float(r[field]) >= limit:
                for method in (name, "both"):
                    schedules[site][method].setdefault(at.date(), at)
    conflicts, board = [], []
    for site, title in NAMES.items():
        s = schedules[site]
        keep = s["both"]
        both_days = s["short"].keys() & s["long"].keys()
        staggered = sorted(d for d in both_days if s["long"][d] != s["short"][d])
        times = sorted(set(s["short"].values()) | set(s["long"].values()))
        check(len(times) == len(keep) + len(staggered))
        records = {}
        for d in staggered:
            first = "short" if keep[d] == s["short"][d] else "long"
            second = "long" if first == "short" else "short"
            records[d] = dict(
                cohort=site,
                date_utc=d,
                kept_trigger=first,
                kept_at_utc=keep[d].isoformat(),
                suppressed_trigger=second,
                suppressed_at_utc=s[second][d].isoformat(),
            )
        overview = [
            title,
            len(keep) - len(both_days),
            len(both_days) - len(staggered),
            *[sum(r["kept_trigger"] == k for r in records.values()) for k in ("short", "long")],
            len(times),
            len(keep),
        ]
        check(overview[1] == len(s["short"]) - len(both_days))  # no long-only dates in these three archives
        board.append(overview)
        ledger = {m: {at: checks.pop((site, m, at.isoformat())) for at in calls.values()} for m, calls in s.items()}
        for h in (30, 120):
            labels = {at: outcome(points[site], at, h) for at in times}
            kept = {labels[t][1] for t in keep.values() if labels[t][1]}
            for d, row in records.items():
                later = s[row["suppressed_trigger"]][d]
                a, b = labels[keep[d]], labels[later]
                row[f"kept_{h}"] = a[0]
                row[f"kept_crossing_{h}_utc"] = a[1]
                row[f"suppressed_{h}"] = b[0]
                row[f"suppressed_crossing_{h}_utc"] = b[1]
                row[f"effect_{h}"] = (
                    "removed_" + b[0] if not b[1] else "crossing_retained" if b[1] in kept else "crossing_lost"
                )
            for name, slots in [("merged", times), *((k, sorted(v.values())) for k, v in s.items())]:
                counts, seen = Counter(), set()
                for t in slots:
                    kind, cross = labels[t]
                    status = ("repeat" if cross in seen else "useful") if cross else kind
                    counts[status] += 1
                    if cross:
                        seen.add(cross)
                    if name != "merged":
                        r = ledger[name][t]
                        check((r["status_" + str(h)], r["crossing_" + str(h)]) == (status, cross))
                if name != "merged":
                    metrics = totals.pop((site, name, h))
                    check(
                        len(slots) == int(metrics["reviews"])
                        and all(int(metrics[k]) == counts[k] for k in ("useful", "false", "repeat", "unknown"))
                    )
                if site == "hackberry_2025":
                    board.append(
                        [
                            h,
                            {
                                "merged": "Separate limits",
                                "short": "Short only",
                                "long": "Long only",
                                "both": "Shared limit",
                            }[name],
                            len(slots),
                            len(seen),
                            counts["false"],
                            counts["unknown"],
                            counts["repeat"],
                            len(seen - kept),
                            len(kept - seen),
                        ]
                    )
        conflicts.extend(records.values())
    check(not checks and not totals and len(conflicts) == 49)
    return conflicts, board


def table(rows, n):
    return "\n".join("| " + " | ".join(map(str, fields)) + " |" for fields in rows if len(fields) == n)


def render(root):
    cases, board = audit(root)
    data = StringIO()
    writer = csv.DictWriter(data, fieldnames=list(cases[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(cases)
    text = f"""# Which review did the shared limit displace?

**At Hackberry Bay in 2025, a shared slot saved 41 reviews but missed nine distinct two-hour crossings that separate limits caught.** The removed checks included 24 false reviews and eight repeated detections of crossings still covered by another check. All three unknowns remained. At the same 164 reviews, the short trigger alone caught two more two-hour crossings than the shared rule and produced two fewer false reviews.

[All staggered days](conflicts.csv) · [Original selections](reviews.csv) · [Outcome totals](metrics.csv) · [Protocol](../../../docs/ADR-018-SHARED-REVIEW-CAP.md)

## When did the triggers compete?

Each method could select its first eligible reading each UTC day. These are original schedules with zero assumed delay, before monthly matching. The separate limits count coincident selections once. The shared limit keeps only the earlier of two different selections. No day had only a long selection in these archives.

| Period | Short only days | Simultaneous first signals | Short first | Long first | Separate review times | Shared review times |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
{table(board, 7)}

## Hackberry Bay in 2025

Each window scores the same schedule independently. The last two columns compare distinct crossing timestamps with the shared schedule. Lost means the reference schedule caught the crossing and the shared schedule did not. Gained means the reverse. Never add the two windows.

| Minutes | Reference schedule | Reviews | Hits | False | Unknown | Repeat | Lost with shared | Gained with shared |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
{table(board, 9)}

The 29 short-first days displaced 18 false long checks, five repeats and six distinct two-hour hits. The 12 long-first days displaced six false short checks, three repeats and three distinct two-hour hits. At 30 minutes the 41 displaced checks cost seven hits and removed 34 false reviews. A false review requires a complete window without a crossing. Unknowns still consume a slot.

* **1 February.** The long trigger used the slot at 00:00 UTC. No crossing followed within two hours. The suppressed short check at 02:30 would have caught the 03:00 crossing.
* **20 March.** The short check at 04:00 and the long check at 04:30 both covered the 06:00 crossing within two hours. Dropping the second saved a repeat. Neither warned of a crossing within 30 minutes.

The CSV keeps the two check times and first observed crossing after each check. A suppressed hit counts as retained when any shared check covered that same crossing, even across midnight. The delayed and equal-workload comparisons are separate. The sparse 2026 data stop on 3 February. No human review outcomes were available.

## Verify

Run `python3 tests/verify_cap_conflicts.py` at the project root. The [standard-library checker](../../../tests/verify_cap_conflicts.py) rebuilds choices from frozen scores, recomputes crossings directly from the half-hour grid and checks the ledger, metrics and both reports. Add `--output NEW_FOLDER` to write a separate copy.
"""
    return {"conflicts.csv": data.getvalue(), "conflicts.md": text}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    files = render(args.root)
    if args.output:
        args.output.mkdir(exist_ok=False)
    for name, body in files.items():
        if args.output:
            with (args.output / name).open("x", encoding="utf-8", newline="") as f:
                f.write(body)
        else:
            check((args.root / name).read_bytes() == body.encode())
    print("Verified the three zero-delay LoRA schedules, two windows and all 49 staggered dates.")

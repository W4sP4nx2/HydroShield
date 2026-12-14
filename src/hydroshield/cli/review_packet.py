"""Build a public, aggregate-only workload and warning-time study for the v5 dashboard."""

import argparse
import csv
from datetime import datetime, timedelta
from hashlib import sha256
import io
import json
from pathlib import Path

from hydroshield.cli.station_packet import TRACE
from hydroshield.evaluation.rise_delay import delay_summary, _assess, _schedule, _clock
from hydroshield.public_indicator_advisory import review_focus
from hydroshield.public_indicator_receipt import MAX_BYTES, read_public_snapshot

UPSTREAM = "d086e9d9d443bf3f5792bbcd266edc07b47e65b0c180176ecbf42ee415f6746b"


def checked(path, expected, limit):
    if not path.is_file():
        raise ValueError("Missing review evidence")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit or sha256(data).hexdigest() != expected:
        raise ValueError(f"Unexpected review evidence in {path.name}")
    return data


MONTHLY = "82bfb9fe09c0c01c9f26ca09ae0f9437f33d23d3474e1822fb4a8097002fe3ad"


def monthly_upstream(folder):
    raw = checked(folder / "monthly/matched.csv", MONTHLY, 100000)
    rows = [r for r in csv.DictReader(io.StringIO(raw.decode())) if r["controls"] == "lora+current"]
    if len(rows) != 96:
        raise ValueError("Incomplete monthly comparison")
    joint = sum(r["passes_lora"] == r["passes_current"] == "True" for r in rows)
    result = {"sha256": MONTHLY, "joint_wins": joint, "tests": len(rows)}
    for horizon, arm in [("30", "hydro"), ("120", "level")]:
        row, = (r for r in rows if (r["lag_h"], r["target"], r["horizon_min"], r["arm"]) ==
                ("1", "rise", horizon, arm))
        result[horizon] = {
            "arm": arm, "reviews_each": int(row["reviews_each"]),
            "quota": [int(x) for x in row["jan_to_dec"].split("|")],
            **{m: {k: int(row[f"{m}_{k}"]) for k in ("jumps", "early_jumps", "all_rises", "false", "unknown", "repeat")}
               for m in ("lora", "current", "candidate")},
        }
    return result


def upstream(folder, study):
    index = json.loads(checked(folder / "evidence.json", UPSTREAM, 8192))
    if (
        index["deployment_authorized"] is not False
        or index["neural_weights_changed"] is not False
        or index["frozen_sha256"] != study["external_rise"]["frozen_sha256"]
        or index["trace_sha256"] != TRACE
    ):
        raise ValueError("Upstream experiment belongs to another model")

    def select(name, h, arm):
        raw = checked(folder / name, index["sha256"][name], 80000)
        selected = [
            r
            for r in csv.DictReader(io.StringIO(raw.decode()))
            if (r["target"], r["lag_h"], r["reference"], r["horizon_min"], r["arm"])
            == ("rise", "1", "lora", h, arm)
        ]
        if len(selected) != 1:
            raise ValueError("Expected one paired test")
        row = selected[0]
        return {
            "reviews_each": int(row["reviews_each"]),
            **{
                ("lora" if p == "reference" else "candidate"): {
                    k: int(row[f"{p}_{k}"]) for k in ("jumps", "false", "unknown", "jumps_60min_or_more")
                }
                for p in ("reference", "arm")
            },
        }

    return dict(
        station_id=study["external_rise"]["station_id"],
        evidence_manifest_sha256=UPSTREAM,
        jump_count=41,
        monthly=monthly_upstream(folder),
        minimum_delay_min=60,
        level_flow_30=select("pairwise.csv", "30", "hydro"),
        level_120=select("pairwise.csv", "120", "level"),
        within_range_30=select("flow_guard.csv", "30", "hydro"),
        within_range_120=select("flow_guard.csv", "120", "hydro"),
        follow_up="Check high flows, receipt times and a new period before fitting again.",
        deployment_authorized=False,
    )


def match(site, h, delays, *, monthly=False):
    """Spend daily slots before reading labels. Compare the first common number of reviews."""
    pos = int(h == "120")
    reviews = {
        k: [i for i, r in enumerate(site["rows"]) if r[c] == 1] for k, c in (("lora", 3 + pos), ("current", 5))
    }
    if monthly:
        start = datetime.fromisoformat(site["start"])
        matched = {k: [] for k in reviews}
        for m in range(1, 13):
            part = {
                k: [i for i in ids if (start + timedelta(minutes=30 * i)).month == m] for k, ids in reviews.items()
            }
            quota = min(map(len, part.values()))
            for k, ids in part.items():
                matched[k].extend(ids[:quota])
        reviews = matched
    budget = min(map(len, reviews.values()))
    if not budget:
        raise ValueError("Cannot match empty schedules")
    data = {"reviews_each": budget}
    for k, slots in reviews.items():
        chosen = slots[:budget]
        hit = {}
        false = unknown = repeat = 0
        for i in chosen:
            lead = site["rows"][i][6 + pos]
            if lead == -1:
                unknown += 1
            elif lead == 0:
                false += 1
            elif i + lead // 30 in hit:
                repeat += 1
            else:
                hit[i + lead // 30] = lead
        data[k] = dict(
            false=false,
            unknown=unknown,
            repeat=repeat,
            end_utc=(datetime.fromisoformat(site["start"]) + timedelta(minutes=30 * chosen[-1])).isoformat(),
            useful=[sum(lead > d for lead in hit.values()) for d in delays],
        )
    return data


def metrics(site, study):
    result = delay_summary(site)
    result["matched"] = {}
    result["monthly"] = {}
    result["receipt_day"] = {}
    times = _clock(site)
    if site["id"] != study["station_id"] or site["cutoff_fnu"] != study["cutoff_fnu"]:
        raise ValueError("Inconsistent station or cutoff")
    for h in ("30", "120"):
        result["matched"][h] = match(site, h, result["lags_min"])
        result["monthly"][h] = match(site, h, result["lags_min"], monthly=True)
        for k in ("lora", "current"):
            result["monthly"][h][k].pop("end_utc")
        pos = int(h == "120")
        leads = [r[pos + 6] for r in site["rows"]]
        result["receipt_day"][h] = {}
        for name in ("lora", "current"):
            flags = [r[3 + pos if name == "lora" else 5] for r in site["rows"]]
            series = [_assess(_schedule(times, flags, d), times, leads, d) for d in result["lags_min"]]
            result["receipt_day"][h][name] = {
                k: [v[k] for v in series] for k in ("reviews", "detected", "useful", "false", "unknown", "repeat")
            }
            if result["useful"][h][name][0] != study["forecasts"][h]["methods"][name]["detected"]:
                raise ValueError("Inconsistent historical detections")
    return result


def packet(outputs):
    evidence, parent = read_public_snapshot(outputs / "HydroShield-public-study-v4.json")
    if evidence["schema_version"] != 4 or evidence["timeline_sha256"] != TRACE:
        raise ValueError("Expected the paired station study")
    folder = outputs / "Station-replay"
    traces = json.loads(checked(folder / "HydroShield-station-replay.json", TRACE, 2000000))
    stations = {
        s["id"]: metrics(s, evidence[k])
        for s, k in zip(traces["stations"], ("external_rise", "rise_study"), strict=True)
    }
    review = dict(
        parent_sha256=parent,
        scope="Simulated delays on fixed schedules or with a cap by receipt date. Actual delivery unknown.",
        match="Equal first reviews per year or per month after daily selection. End dates can differ.",
        useful="A distinct first warning must precede the crossing after delay.",
        stations=stations,
        upstream=upstream(folder / "upstream", evidence),
        status="RESEARCH_ONLY",
        deployment_authorized=False,
    )
    del evidence["advisory"], evidence["evidence_sha256"]
    evidence.update(schema_version=5, review_timing=review)

    def encode(x):
        return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()

    digest = sha256(encode(evidence)).hexdigest()
    result = {
        **evidence,
        "evidence_sha256": digest,
        "advisory": {**review_focus(None, digest, study=True), "mode": "LOCAL_DEFAULT", "network_called": False},
    }
    raw = encode(result) + b"\n"
    if len(raw) > MAX_BYTES:
        raise ValueError(f"Packet too large ({len(raw)})")
    return raw


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--outputs", type=Path, default=Path("outputs"))
    p.add_argument("--destination", type=Path, required=True)
    args = p.parse_args()
    raw = packet(args.outputs)
    with args.destination.open("xb") as f:
        f.write(raw)
    print(sha256(raw).hexdigest(), len(raw))


if __name__ == "__main__":
    main()

"""Build a fixed public observation slice for the HydroShield formatter."""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from hydroshield.pipelines.train_evidence_formatter import (
    Example, check_splits, digest, write_json,
)

LAKES = {"s": "Superior", "m": "Michigan", "h": "Huron", "e": "Erie", "o": "Ontario"}
BRISBANE_FIELDS = {
    "Dissolved Oxygen": ("dissolved_oxygen", "Dissolved oxygen", "mg/L"),
    "Chlorophyll": ("chlorophyll", "Chlorophyll", "µg/L"),
}


def number(value: str) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) and result >= 0 else None


def spaced(rows: list, count: int) -> list:
    if len(rows) < count:
        raise ValueError(f"Expected at least {count} eligible rows, found {len(rows)}")
    return [rows[(i * len(rows)) // count] for i in range(count)]


def gpm(path: Path) -> tuple[list[Example], list[Example]]:
    data = json.loads(path.read_text())
    summary = data["summary"]
    point = tuple(summary["sample_point_wgs84"])
    if summary["source_doi"] != "10.5067/GPM/IMERG/3B-HH/07" or summary["rate_unit"] != "mm/h":
        raise ValueError("Unexpected IMERG DOI or unit")
    intervals = {}
    for response in data["sample_responses"]:
        for sample in response["samples"]:
            location = sample["location"]
            if (location["x"], location["y"]) != point:
                continue
            source = sample["attributes"]
            when = source["stdtime"]
            value = number(sample["value"])
            if value is None or source["variable"] != "precipitation":
                continue
            if when in intervals and intervals[when] != value:
                raise ValueError("Conflicting values for an IMERG interval")
            intervals[when] = value
    if len(intervals) != summary["expected_intervals"] or len(intervals) != 48:
        raise ValueError("The frozen IMERG point must contain 48 intervals")
    train, heldout = [], []
    for when, value in sorted(intervals.items()):
        ts = datetime.fromtimestamp(when / 1000, tz=timezone.utc)
        if ts.hour < 12:
            target = train
        elif ts.hour >= 18:
            target = heldout
        else:
            continue
        granule = data["cmr_granule_ids_by_epoch_ms"][str(when)]
        target.append(Example(
            id=granule, source="NASA IMERG", group=f"imerg:{ts.date()}:{ts.hour // 6}",
            observation=f"Satellite estimate at {ts.isoformat()}: rainfall rate {value:.4g} mm/h.",
            intent="precipitation",
        ))
    return train, heldout


def brisbane_value(row: dict, field: str) -> float | None:
    if row.get(f"{field} [quality]", "").strip():
        return None
    return number(row.get(field))


def brisbane(local: Path, publisher: Path) -> tuple[list[Example], list[Example], dict]:
    with local.open(newline="", encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    with publisher.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        units = next(reader)
        if (units.get("Timestamp"), units.get("Chlorophyll"), units.get("Dissolved Oxygen")) != (
            "Units", "ug/L", "mg/L",
        ):
            raise ValueError("The Brisbane publisher column units changed")
        official = {(row["Timestamp"], row["Record number"]): row for row in reader}
    if not rows or not official:
        raise ValueError("Both Brisbane snapshots are required for source reconciliation")

    by_day = defaultdict(list)
    seen = set()
    for row in rows:
        key = (row["Timestamp"], row["Record number"])
        ref = official.get(key)
        if not ref or key in seen:
            continue
        values = {field: brisbane_value(row, field) for field in BRISBANE_FIELDS}
        if any(value is None or brisbane_value(ref, field) != value
               for field, value in values.items()):
            continue
        ts = datetime.fromisoformat(row["Timestamp"])
        by_day[ts.date().isoformat()].append((ts, row["Record number"], values))
        seen.add(key)

    days = sorted(day for day, members in by_day.items() if len(members) >= 6)
    if len(days) < 5:
        raise ValueError("Brisbane reconciliation needs at least five eligible days")
    # Leave a whole day unused between train and held-out intervals.
    test_days = set(days[-2:])
    train, heldout = [], []
    for day in days[:-3] + days[-2:]:
        target = heldout if day in test_days else train
        records = spaced(sorted(by_day[day]), 6)
        for index, (ts, record, values) in enumerate(records):
            # One observation per timestamp. The held-out set keeps the same label mix.
            field = list(BRISBANE_FIELDS)[index % len(BRISBANE_FIELDS)]
            intent, name, unit = BRISBANE_FIELDS[field]
            target.append(Example(
                id=f"colmslie:{ts.isoformat()}:{record}", source="Brisbane Colmslie",
                group=f"colmslie:{day}",
                observation=f"Colmslie buoy at {ts.isoformat(' ')}. {name} measured {values[field]:g} {unit}.",
                intent=intent,
            ))
    return train, heldout, {
        "reconciled_rows": sum(map(len, by_day.values())),
        "train_days": days[:-3], "gap_day": days[-3], "heldout_days": days[-2:],
    }


def great_lakes(root: Path) -> tuple[list[Example], list[Example]]:
    train, heldout = [], []
    for key, lake in LAKES.items():
        target = heldout if key in {"e", "o"} else train
        path = root / f"glsea-{key}.csv"
        with path.open(newline="", encoding="utf-8-sig") as stream:
            rows = csv.reader(stream)
            header = next(rows)
            idx = header.index("2023")
            records = [(int(row[0]), number(row[idx])) for row in rows
                       if row and row[0].isdecimal() and 1 <= int(row[0]) <= 365]
        eligible = [(day, value) for day, value in sorted(records) if value is not None]
        for day, value in spaced(eligible, 8):
            ts = date(2023, 1, 1) + timedelta(days=day - 1)
            target.append(Example(
                id=f"glsea:{key}:{ts}", source="NOAA Great Lakes", group=f"glsea:{key}",
                observation=f"Lake {lake}, {ts}: lake-wide daily average surface temperature {value:g} °C.",
                intent="water_temperature",
            ))
    return train, heldout


def jsonl(path: Path, rows: list[Example]) -> None:
    path.write_text("".join(row.model_dump_json() + "\n" for row in rows))


def prepare(args) -> None:
    gpm_train, gpm_heldout = gpm(args.imerg)
    bris_train, bris_heldout, reconciliation = brisbane(args.brisbane, args.brisbane_publisher)
    lakes_train, lakes_heldout = great_lakes(args.great_lakes)
    train = gpm_train + bris_train + lakes_train
    heldout = gpm_heldout + bris_heldout + lakes_heldout
    check_splits(train, heldout)
    args.output.mkdir(parents=True, exist_ok=False)
    jsonl(args.output / "train.jsonl", train)
    jsonl(args.output / "heldout.jsonl", heldout)
    sources = [args.imerg, args.brisbane, args.brisbane_publisher] + [
        args.great_lakes / f"glsea-{key}.csv" for key in LAKES
    ]
    write_json(args.output / "source_receipt.json", {
        "sources": [{"file": str(path.resolve()), "sha256": digest(path)}
                    for path in sources],
        "references": {
            "NASA IMERG": "https://doi.org/10.5067/GPM/IMERG/3B-HH/07",
            "Brisbane Colmslie": "https://www.data.qld.gov.au/dataset/brisbane-river-colmslie-site-water-quality-monitoring-buoy",
            "NOAA Great Lakes": "https://apps.glerl.noaa.gov/coastwatch/webdata/statistic/",
        },
        "brisbane": reconciliation,
        "train_by_source": dict(Counter(row.source for row in train)),
        "heldout_by_source": dict(Counter(row.source for row in heldout)),
        "train_by_intent": dict(Counter(row.intent for row in train)),
        "heldout_by_intent": dict(Counter(row.intent for row in heldout)),
        "train_sha256": digest(args.output / "train.jsonl"),
        "heldout_sha256": digest(args.output / "heldout.jsonl"),
        "limitations": [
            "The Great Lakes source is NOAA GLSEA surface temperature, separate from NASA SeaBASS.",
            "IMERG evaluation covers later intervals of one event and one native cell.",
            "Brisbane groups cover different days at the same monitoring buoy.",
            "Gold intents come from known source fields. This tests extraction and format.",
        ],
    })
    print(f"Prepared {len(train)} train and {len(heldout)} held-out observations")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--imerg", type=Path, required=True)
    parser.add_argument("--brisbane", type=Path, required=True)
    parser.add_argument("--brisbane-publisher", type=Path, required=True)
    parser.add_argument("--great-lakes", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    prepare(parser.parse_args())


if __name__ == "__main__":
    main()

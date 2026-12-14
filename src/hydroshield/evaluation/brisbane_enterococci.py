"""Audit the Brisbane City Council recreational enterococci export offline."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re


CATALOG = (
    "https://data.brisbane.qld.gov.au/explore/dataset/"
    "waterway-health-recreational-enterococci-monitoring-results/"
)
FIELDS = {"index", "site_no", "site_name", "date", "value"}
COUNT = re.compile(r"([<>])?\s*([0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)")
RESULT_TYPES = (">", "<", "exact", "NT", "NA")
Sample = tuple[str, str]


def _result_type(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("expected Council result text")
    if value in ("NT", "NA"):
        return value
    match = COUNT.fullmatch(value.strip())
    if match is None:
        raise ValueError(f"unsupported Council result format: {value!r}")
    return match[1] or "exact"


def _coverage(samples: list[Sample]) -> dict:
    dates = [day for day, _ in samples]
    kinds = Counter(kind for _, kind in samples)
    return {
        "rows": len(samples),
        "result_types": {kind: kinds[kind] for kind in RESULT_TYPES},
        "first_date": min(dates),
        "latest_date": max(dates),
        "latest_reported_result_date": max(
            (day for day, kind in samples if kind in (">", "<", "exact")), default=None
        ),
    }


def audit(source: Path) -> dict:
    raw = source.read_bytes()
    rows = json.loads(raw)
    if not isinstance(rows, list) or not rows:
        raise ValueError("expected a nonempty Council JSON export array")
    names: dict[int, str] = {}
    by_site: dict[int, list[Sample]] = defaultdict(list)
    by_day: dict[str, list[Sample]] = defaultdict(list)
    indices: set[str] = set()
    site_days: set[tuple[int, str]] = set()
    for row in rows:
        if not isinstance(row, dict) or not FIELDS.issubset(row):
            raise ValueError("missing required Council export fields")
        index, site, name, day = (row[key] for key in ("index", "site_no", "site_name", "date"))
        if not isinstance(index, str) or not index.isascii() or not index.isdecimal():
            raise ValueError("invalid Council row index")
        if type(site) is not int or site <= 0 or not isinstance(name, str) or not name.strip():
            raise ValueError(f"invalid Council site on row {index}")
        if not isinstance(day, str) or len(day) != 10 or date.fromisoformat(day).isoformat() != day:
            raise ValueError(f"expected a date without a time on row {index}")
        if names.setdefault(site, name) != name:
            raise ValueError(f"conflicting names for Council site {site}")
        if index in indices or (site, day) in site_days:
            raise ValueError(f"duplicate Council index or site-date on row {index}")
        indices.add(index)
        site_days.add((site, day))
        sample = (day, _result_type(row["value"]))
        by_site[site].append(sample)
        by_day[day].append(sample)

    latest_day = max(by_day)
    samples = [sample for day_samples in by_day.values() for sample in day_samples]
    return {
        "source": {
            "catalog": CATALOG,
            "attribution": "© Brisbane City Council 2026",
            "license": "CC BY 4.0",
            "sha256": sha256(raw).hexdigest(),
            "bytes": len(raw),
            "analyte": "intestinal enterococci",
            "unit": "CFU/100 mL",
            "source_timezone": "Australia/Brisbane",
            "time_precision": "date",
        },
        "summary": {**_coverage(samples), "sites": len(by_site), "dates": len(by_day)},
        "latest_day": _coverage(by_day[latest_day]),
        "sites": [
            {"site_no": site, "site_name": names[site], **_coverage(by_site[site])}
            for site in sorted(by_site)
        ],
        "use": "historical recreational sample coverage",
        "status_30_minute": "unavailable_date_only",
        "status_2_hour": "unavailable_date_only",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    receipt = audit(args.source)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()

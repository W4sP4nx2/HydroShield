"""Audit turbidity context around historical sensor log entries on the source clock."""

from bisect import bisect_left
from collections import Counter
import csv
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from io import BytesIO, TextIOWrapper
from math import isfinite
from pathlib import Path
from zipfile import ZipFile

from hydroshield.public_benchmark import PublicBenchmarkSource, read_staged_source


SOURCE_ID = "MENDELEY_WWY39N8P7Z_V1"
SOURCE_FOLDER = "Codes & Datasets/"
SAMPLE_INTERVAL = timedelta(minutes=5)
WINDOWS = (30, 120)


@dataclass(frozen=True)
class TurbiditySeries:
    series_id: str
    unit: str
    times: list[datetime]
    usable: list[bool]
    profile: dict


def read_turbidity(archive: ZipFile, number: int) -> TurbiditySeries:
    series_id = f"dataset_{number}"
    unit = "NTU" if number == 5 else "FNU"
    with TextIOWrapper(
        archive.open(f"{SOURCE_FOLDER}{series_id}.csv"), encoding="utf-8-sig", newline=""
    ) as stream:
        rows = csv.DictReader(stream)
        column = f"Turbidity ({unit})"
        if rows.fieldnames is None or not {"Date Time", column}.issubset(rows.fieldnames):
            raise ValueError(f"{series_id} lacks its timestamp or turbidity unit")
        samples = []
        result_counts: Counter[str] = Counter()
        for row in rows:
            stamp = datetime.strptime(row["Date Time"], "%m/%d/%Y %H:%M")
            result = row[column].strip()
            value = float(result) if result else None
            if value is None:
                status = "blank"
            elif not isfinite(value):
                status = "nonfinite"
            else:
                status = "finite" if value >= 0 else "negative"
            result_counts[status] += 1
            samples.append((stamp, status == "finite"))
    if not samples:
        raise ValueError(f"{series_id} has no observations")
    stamps = [stamp for stamp, _ in samples]
    gaps = Counter(right - left for left, right in zip(stamps, stamps[1:]))
    ordered = sorted(samples, key=lambda sample: sample[0])
    times = [stamp for stamp, _ in ordered]
    profile = {
        "rows": len(times),
        "unit": unit,
        "first_source_time": times[0].isoformat(),
        "last_source_time": times[-1].isoformat(),
        "duplicate_timestamp_rows": len(times) - len(set(times)),
        "five_minute_steps": gaps[SAMPLE_INTERVAL],
        "other_steps": sum(gaps.values()) - gaps[SAMPLE_INTERVAL],
        "largest_step_minutes": max(gaps, default=timedelta()) / timedelta(minutes=1),
        "result_counts": dict(result_counts),
    }
    return TurbiditySeries(series_id, unit, times, [ok for _, ok in ordered], profile)


def window_status(series: TurbiditySeries, clock: datetime, minutes: int) -> str:
    """Check the captured rows in the half-open interval preceding the log entry."""
    start = bisect_left(series.times, clock - timedelta(minutes=minutes))
    stop = bisect_left(series.times, clock)
    times = series.times[start:stop]
    if not times:
        return "no_sample"
    if len(set(times)) != len(times):
        return "duplicate_timestamp"
    if any(right - left != SAMPLE_INTERVAL for left, right in zip(times, times[1:])):
        return "irregular_spacing"
    if len(times) < minutes // 5 or not all(series.usable[start:stop]):
        return "incomplete"
    return "complete"


def profile_log(archive: ZipFile, system: str, series: list[TurbiditySeries]) -> dict:
    from openpyxl import load_workbook

    snapshot = BytesIO(archive.read(f"{SOURCE_FOLDER}log_{system}.xlsx"))
    workbook = load_workbook(snapshot, read_only=True, data_only=False)
    log_rows = []
    reasons: Counter[str] = Counter()
    window_counts = {str(minutes): Counter() for minutes in WINDOWS}
    complete_both_windows = 0
    try:
        sheet = workbook["EXO" if system == "YSI" else "ATI"]
        rows = sheet.iter_rows(values_only=True)
        names = next(rows)
        if names[:2] != ("Date", "Time") or "Notes" not in names:
            raise ValueError(f"unexpected {system} maintenance header")
        note_col = names.index("Notes")
        for row_id, row in enumerate(rows, 2):
            if not any(value is not None for value in row):
                continue
            entry = {"workbook_row": row_id, "contains_notes": bool(row[note_col])}
            day, hour = row[:2]
            if not isinstance(day, datetime) or not isinstance(hour, time):
                entry["status"] = "missing_date_or_time"
            else:
                clock = datetime.combine(day.date(), hour)
                entry["source_time"] = clock.isoformat()
                candidates = [
                    item for item in series if item.times[0] <= clock <= item.times[-1]
                ]
                if len(candidates) == 1:
                    candidate = candidates[0]
                    entry["status"] = "same_clock_candidate"
                    entry["series"] = candidate.series_id
                    previous = {
                        str(minutes): window_status(candidate, clock, minutes)
                        for minutes in WINDOWS
                    }
                    for minutes, result in previous.items():
                        window_counts[minutes][result] += 1
                    complete_both_windows += all(result == "complete" for result in previous.values())
                    entry["previous_windows"] = previous
                else:
                    entry["status"] = "ambiguous_series" if candidates else "outside_telemetry_span"
            reasons[entry["status"]] += 1
            log_rows.append(entry)
    finally:
        workbook.close()
    return {
        "entries": len(log_rows),
        "entries_with_notes": sum(entry["contains_notes"] for entry in log_rows),
        "status_counts": dict(reasons),
        "complete_both_windows": complete_both_windows,
        "window_counts": window_counts,
        "log_rows": log_rows,
    }


def audit_mendeley(source: PublicBenchmarkSource, data_root: Path) -> dict:
    if source.source_id != SOURCE_ID:
        raise ValueError("expected the Mendeley V1 source configuration")
    archive = read_staged_source(source, data_root)
    with ZipFile(BytesIO(archive)) as bundle:
        series = [read_turbidity(bundle, index) for index in range(1, 6)]
        logs = {
            "YSI": profile_log(bundle, "YSI", series[:4]),
            "ATI": profile_log(bundle, "ATI", series[4:]),
        }
    return {
        "source_id": source.source_id,
        "doi": source.persistent_id,
        "license": source.license_id,
        "publisher_file_id": source.exact_export_id,
        "archive_sha256": source.staged_sha256,
        "scope": "historical source-clock coverage audit",
        "clock_verified": False,
        "telemetry": {item.series_id: item.profile for item in series},
        "maintenance": logs,
    }

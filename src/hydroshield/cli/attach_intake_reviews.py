"""Attach a confirmed operating calendar and review log to an intake replay bundle."""

import argparse
import csv
import json
import sys
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from hydroshield.cli.replay_intake import write_receipt
from hydroshield.evaluation.intake_replay import evaluate_intake
from hydroshield.evaluation.intake_replay_inputs import IntakeReplayInput, Schedule

REVIEW_COLUMNS = {"review_id", "point_id", "surfaced_at", "requires_review", "case_id"}
CALENDAR_COLUMNS = {
    "local_date",
    "point_id",
    "eligibility",
    "operating_status",
    "monitoring_coverage",
    "notes",
}


def read_rows(
    path: Path, columns: set[str], *, optional: frozenset[str] = frozenset(),
) -> Iterator[tuple[int, dict[str, str]]]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        fields = reader.fieldnames or []
        supplied = set(fields)
        if not columns <= supplied or supplied - columns - optional or len(fields) != len(supplied):
            expected = f"{path.name} must have exactly these headers: {', '.join(sorted(columns))}"
            if optional:
                expected += f"; optional headers: {', '.join(sorted(optional))}"
            raise ValueError(expected)
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(
                    f"{path.name}, line {reader.line_num} has the wrong number of fields"
                )
            cleaned = {name: value.strip() for name, value in row.items()}
            if any(cleaned.values()):
                yield reader.line_num, cleaned


def read_calendar(path: Path, point_id: str, expected: set[date]) -> list[str]:
    day_status: dict[date, str] = {}
    for line, row in read_rows(path, CALENDAR_COLUMNS):
        location = f"{path.name}, line {line}"
        try:
            day = date.fromisoformat(row["local_date"])
        except ValueError:
            raise ValueError(f"{location}: local_date must be YYYY-MM-DD") from None
        if day.isoformat() != row["local_date"]:
            raise ValueError(f"{location}: local_date must be YYYY-MM-DD")
        if row["point_id"] != point_id:
            raise ValueError(f"{location}: point_id must match the replay bundle")
        if day in day_status:
            raise ValueError(f"{location}: duplicate calendar date {day}")
        status = row["eligibility"].lower()
        if status not in {"eligible", "ineligible"}:
            raise ValueError(
                f"{location}: confirm eligibility as eligible or ineligible"
            )
        day_status[day] = status
    if day_status.keys() != expected:
        missing = ", ".join(map(str, sorted(expected - day_status.keys()))) or "none"
        extra = ", ".join(map(str, sorted(day_status.keys() - expected))) or "none"
        raise ValueError(
            f"Calendar must cover every local date in the replay schedule (missing: {missing}; extra: {extra})"
        )
    return [
        day.isoformat()
        for day, status in sorted(day_status.items())
        if status == "eligible"
    ]


def read_reviews(path: Path) -> list[dict]:
    reviews = []
    for line, row in read_rows(path, REVIEW_COLUMNS):
        verdict = row["requires_review"].lower()
        if verdict not in {"true", "false"}:
            raise ValueError(
                f"{path.name}, line {line}: requires_review must be true or false"
            )
        reviews.append(
            {
                **row,
                "requires_review": verdict == "true",
                "case_id": row["case_id"] or None,
            }
        )
    return reviews


def add_review_csv_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--calendar", type=Path, required=True)
    parser.add_argument("--calendar-revision", required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--reviews", type=Path, help="complete, adjudicated review log CSV"
    )
    group.add_argument(
        "--reviews-unavailable",
        action="store_true",
        help="review log is missing or incomplete",
    )
    parser.add_argument("--reviews-revision")


def attach_reviews(
    bundle: dict,
    *,
    calendar: Path,
    calendar_revision: str,
    reviews: Path | None,
    reviews_revision: str | None,
) -> dict:
    if bool(reviews) != bool(reviews_revision and reviews_revision.strip()):
        raise ValueError("provide --reviews-revision with --reviews")
    if not isinstance(bundle, dict) or not isinstance(
        bundle.get("source_revisions"), dict
    ):
        raise ValueError("base JSON must be an intake object with source_revisions")
    point = bundle.get("point_id")
    if not isinstance(point, str) or not point.strip():
        raise ValueError("base JSON must identify the sampling point")
    schedule = Schedule.model_validate(bundle.get("schedule"))
    zone = ZoneInfo(bundle["local_timezone"])
    first = schedule.start.astimezone(zone).date()
    last = (schedule.end - schedule.step).astimezone(zone).date()
    expected = {
        first + timedelta(days=index) for index in range((last - first).days + 1)
    }
    days = read_calendar(calendar, point.strip(), expected)
    revisions = {**bundle["source_revisions"], "calendar": calendar_revision}
    if reviews is None:
        revisions.pop("reviews", None)
        adjudicated = None
    else:
        revisions["reviews"] = reviews_revision
        adjudicated = read_reviews(reviews)
    return {
        **bundle,
        "eligible_local_days": days,
        "adjudicated_reviews": adjudicated,
        "source_revisions": revisions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "base_json",
        type=Path,
        help="normalized replay bundle with sensor, rule, event and acknowledgement inputs",
    )
    add_review_csv_arguments(parser)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if bool(args.reviews) != bool(
        args.reviews_revision and args.reviews_revision.strip()
    ):
        parser.error("provide --reviews-revision with --reviews")
    try:
        bundle = attach_reviews(
            json.loads(args.base_json.read_text(encoding="utf-8-sig")),
            calendar=args.calendar,
            calendar_revision=args.calendar_revision,
            reviews=args.reviews,
            reviews_revision=args.reviews_revision,
        )
        evaluate_intake(IntakeReplayInput.model_validate(bundle))
        write_receipt(args.output, bundle)
    except (
        OSError,
        csv.Error,
        ValueError,
        KeyError,
        TypeError,
        ZoneInfoNotFoundError,
        OverflowError,
    ) as exc:
        print(f"CSV conversion stopped. {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Build and replay an intake bundle from six CSVs and write a benchmark summary."""

import argparse
import csv
import os
import re
import sys
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

from hydroshield.cli.attach_intake_reviews import (
    add_review_csv_arguments,
    attach_reviews,
)
from hydroshield.cli.build_intake_base import build_base
from hydroshield.evaluation.intake_replay import evaluate_intake
from hydroshield.evaluation.intake_replay_inputs import IntakeReplayInput


def display(value: int | float | None, spec: str = "", suffix: str = "") -> str:
    return "Unavailable" if value is None else f"{value:{spec}}{suffix}"


def benchmark_summary(study: IntakeReplayInput, result: dict, digest: str) -> str:
    synthetic = study.data_class == "synthetic_fixture"
    label = "Synthetic fixture" if synthetic else "Historical intake replay"
    site = re.sub(r"([^\w .'-])", r"\\\1", " ".join(study.site_name.split()))
    zone = ZoneInfo(study.local_timezone)
    first_day = study.schedule.start.astimezone(zone).date()
    last_day = (study.schedule.end - study.schedule.step).astimezone(zone).date()
    sensor = result["sensor_replay"]
    usable = sensor["slot_counts"].get("usable", 0)
    arrivals = result["input_arrival"]
    cohort = result["cohort"]
    ack = result["acknowledgement"]
    observed = ack["observed_case_summary"]
    reviews = result["historical_review_workload"]["metrics"] or {}

    detection = display(cohort["event_detection_fraction_among_evaluable_cases"], ".1%")
    if cohort["verified_cases_with_evaluable_sensor_windows"]:
        detection += f" ({cohort['detected_verified_cases']}/{cohort['verified_cases_with_evaluable_sensor_windows']})"
    coverage = display(ack["coverage"], ".1%")
    if ack["coverage"] is not None:
        coverage += (
            f" ({observed['acknowledged_cases']}/{ack['resolved_mature_cases']})"
        )
    rows = [
        ("Eligible local station-days", len(study.eligible_local_days)),
        (
            "Scheduled readings usable",
            f"{usable:,}/{sensor['scheduled_slots']:,} ({sensor['usable_slot_fraction']:.1%})",
        ),
        (
            "Reading rows with a recorded feed arrival",
            f"{arrivals['reading_rows_with_arrival']}/{sensor['raw_reading_rows']}",
        ),
        (
            "Qualified cases with inputs proven available by cutoff",
            arrivals["qualified_cases_available_by_cutoff"],
        ),
        ("Qualified cases with unknown input arrival", arrivals["qualified_cases_unverified"]),
        (
            "Qualified cases whose inputs arrived after cutoff",
            arrivals["qualified_cases_arriving_after_cutoff"],
        ),
        ("Incomplete rule windows", sensor["window_counts"].get("incomplete", 0)),
        ("Rule candidate episodes", sensor["candidate_episode_count"]),
        ("Verified events", cohort["verified_case_count"]),
        (
            "Verified events with evaluable sensor windows",
            cohort["verified_cases_with_evaluable_sensor_windows"],
        ),
        ("Verified events detected among evaluable events", detection),
        ("Cases with unresolved qualification", ack["unresolved_qualification_cases"]),
        ("Cases with pending follow-up", ack["pending_followup_cases"]),
        (
            "Mature cases with unknown acknowledgement",
            ack["mature_cases_with_unknown_acknowledgement"],
        ),
        ("Mature cases acknowledged late", observed["late_acknowledgement_cases"]),
        (
            "Mature cases with a complete log and no acknowledgement",
            observed["no_acknowledgement_record_cases"],
        ),
        (
            f"Acknowledgement coverage within {study.acknowledgement_window_minutes} minutes",
            coverage,
        ),
        ("On-time acknowledgements used for latency", observed["acknowledged_cases"]),
        (
            "Median on-time acknowledgement delay",
            display(observed["median_acknowledgement_minutes"], ".2f", " min"),
        ),
        (
            "p90 on-time acknowledgement delay",
            display(observed["p90_acknowledgement_minutes"], ".2f", " min"),
        ),
        (
            "Slowest on-time acknowledgements",
            ", ".join(
                display(delay, ".2f", " min")
                for delay in observed["slowest_acknowledgement_minutes"]
            )
            or "Unavailable",
        ),
        (
            "Verified cases mature for review assessment",
            display(reviews.get("mature_review_cases")),
        ),
        (
            "Missed verified events in the mature review cohort",
            display(reviews.get("missed_event_count")),
        ),
        ("Total review episodes", display(reviews.get("unique_review_episodes"))),
        ("False review episodes", display(reviews.get("false_review_episodes"))),
        (
            "False reviews per eligible station-day",
            display(reviews.get("false_reviews_per_station_day"), ".3f"),
        ),
        (
            "Total reviews per eligible station-day",
            display(reviews.get("reviews_per_station_day"), ".3f"),
        ),
    ]
    lines = [
        "# Intake replay benchmark",
        "",
        f"**{label}.** {site}, {first_day} through {last_day} ({study.local_timezone}).",
        "",
        "| Benchmark | Result |",
        "| --- | ---: |",
        *(f"| {name} | {value} |" for name, value in rows),
        "",
        "Latency uses source-time qualification and the first authenticated acknowledgement within the horizon. "
        "Feed arrival is measured separately. Review burden uses adjudicated episodes and the independently registered local calendar.",
    ]
    if not reviews:
        lines += [
            "",
            "Review workload and missed-event counts require a complete adjudicated review export.",
        ]
    if ack["coverage"] is None and (
        ack["unresolved_qualification_cases"]
        or ack["mature_cases_with_unknown_acknowledgement"]
    ):
        lines += [
            "",
            "Unresolved case clocks or acknowledgement records leave complete-cohort coverage unavailable.",
        ]
    lines += ["", f"Validated replay bundle SHA-256 `{digest}`", ""]
    return "\n".join(lines)


def save_outputs(outputs: list[tuple[Path, str]]) -> None:
    if len({path.resolve() for path, _ in outputs}) != len(outputs):
        raise ValueError("benchmark and bundle must use different output paths")
    with ExitStack() as stack:
        staged = []
        for path, data in outputs:
            temp = stack.enter_context(
                NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8")
            )
            temp.write(data)
            temp.flush()
            staged.append((Path(temp.name), path))
        linked = []
        try:
            for source, target in staged:
                os.link(source, target)
                linked.append((source, target))
        except OSError:
            for source, target in linked:
                if target.exists() and os.path.samestat(
                    source.stat(), target.stat(follow_symlinks=False)
                ):
                    target.unlink()
            raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--readings", required=True, type=Path)
    parser.add_argument("--rule", required=True, type=Path)
    parser.add_argument("--events", required=True, type=Path)
    parser.add_argument("--acknowledgements", required=True, type=Path)
    add_review_csv_arguments(parser)
    parser.add_argument(
        "--summary", type=Path, help="new Markdown summary path, defaults to outputs/"
    )
    parser.add_argument(
        "--bundle-output",
        type=Path,
        help="optional new path for the detailed replay JSON",
    )
    args = parser.parse_args(argv)
    try:
        base = build_base(
            readings=args.readings,
            rule=args.rule,
            events=args.events,
            acknowledgements=args.acknowledgements,
        )
        study = IntakeReplayInput.model_validate(
            attach_reviews(
                base.model_dump(mode="json"),
                calendar=args.calendar,
                calendar_revision=args.calendar_revision,
                reviews=args.reviews,
                reviews_revision=args.reviews_revision,
            )
        )
        result = evaluate_intake(study)
        data = study.model_dump_json(indent=2) + "\n"
        digest = sha256(data.encode("utf-8")).hexdigest()
        suffix = "-synthetic" if study.data_class == "synthetic_fixture" else ""
        summary = args.summary or Path(f"outputs/Mt-Crosby-replay-benchmark{suffix}.md")
        outputs = [(args.bundle_output, data)] if args.bundle_output is not None else []
        outputs.append((summary, benchmark_summary(study, result, digest)))
        save_outputs(outputs)
    except (OSError, csv.Error, ValueError, KeyError, OverflowError) as exc:
        print(f"Intake replay stopped. {exc}", file=sys.stderr)
        return 2
    print(f"Saved benchmark summary to {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

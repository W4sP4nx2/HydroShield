"""Build a validated base intake replay JSON from four normalized CSV extracts."""

import argparse
import csv
import sys
from collections.abc import Callable
from pathlib import Path

from hydroshield.cli.attach_intake_reviews import read_rows
from hydroshield.cli.replay_intake import write_receipt
from hydroshield.evaluation.intake_replay_inputs import (
    AcknowledgementLogEntry,
    IntakeReplayBase,
    Reading,
    Record,
    VerifiedEvent,
)

STUDY_COLUMNS = (
    "data_class",
    "site_name",
    "point_id",
    "authorization_reference",
    "local_timezone",
    "acknowledgement_window_minutes",
    "observation_end",
)
RULE_COLUMNS = (
    *STUDY_COLUMNS,
    "schedule_start",
    "schedule_end",
    "interval_seconds",
    "rule_revision",
    "effective_from",
    "effective_until",
    "unit",
    "threshold",
    "comparison",
    "consecutive_readings",
    "minimum_duration_seconds",
    "readings_revision",
    "events_revision",
    "acknowledgements_revision",
)


def read_settings(path: Path) -> dict:
    rows = list(read_rows(path, set(RULE_COLUMNS)))
    if len(rows) != 1:
        raise ValueError(f"{path.name} must have one populated rule and study row")
    line, row = rows[0]
    number_fields = (
        "interval_seconds",
        "consecutive_readings",
        "minimum_duration_seconds",
        "acknowledgement_window_minutes",
    )
    numbers = {}
    for name in number_fields:
        try:
            numbers[name] = int(row[name])
        except ValueError:
            raise ValueError(
                f"{path.name}, line {line}: {name} must be an integer"
            ) from None
    return {
        **{name: row[name] for name in STUDY_COLUMNS},
        "schema_version": 1,
        "source_revisions": {
            "rule": row["rule_revision"],
            "readings": row["readings_revision"],
            "events": row["events_revision"],
            "acknowledgements": row["acknowledgements_revision"],
        },
        "schedule": {
            "start": row["schedule_start"],
            "end": row["schedule_end"],
            "interval_seconds": numbers["interval_seconds"],
        },
        "rule": {
            "revision": row["rule_revision"],
            "effective_from": row["effective_from"],
            "effective_until": row["effective_until"] or None,
            "unit": row["unit"],
            "threshold": row["threshold"],
            "comparison": row["comparison"],
            "consecutive_readings": numbers["consecutive_readings"],
            "minimum_duration_seconds": numbers["minimum_duration_seconds"],
        },
        "acknowledgement_window_minutes": numbers["acknowledgement_window_minutes"],
    }


def reading_values(row: dict[str, str]) -> dict:
    return {**row, "value": row["value"] or None, "ingested_at": row.get("ingested_at") or None}


def acknowledgement_values(row: dict[str, str]) -> dict:
    authenticated = row["authenticated"].lower()
    if authenticated not in {"true", "false"}:
        raise ValueError("authenticated must be true or false")
    return {**row, "authenticated": authenticated == "true"}


def read_records(
    path: Path, model: type[Record], normalize: Callable[[dict[str, str]], dict] = dict
) -> list[Record]:
    result = []
    required = {name for name, field in model.model_fields.items() if field.is_required()}
    optional = frozenset(model.model_fields.keys() - required)
    for line, row in read_rows(path, required, optional=optional):
        try:
            record = model.model_validate(normalize(row))
        except ValueError as exc:
            raise ValueError(f"{path.name}, line {line}: {exc}") from exc
        result.append(record)
    return result


def build_base(
    *, readings: Path, rule: Path, events: Path, acknowledgements: Path
) -> IntakeReplayBase:
    return IntakeReplayBase.model_validate(
        {
            **read_settings(rule),
            "readings": read_records(readings, Reading, reading_values),
            "verified_events": read_records(events, VerifiedEvent),
            "acknowledgement_entries": read_records(
                acknowledgements, AcknowledgementLogEntry, acknowledgement_values
            ),
        }
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--readings", required=True, type=Path)
    parser.add_argument("--rule", required=True, type=Path)
    parser.add_argument("--events", required=True, type=Path)
    parser.add_argument("--acknowledgements", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        base = build_base(
            readings=args.readings,
            rule=args.rule,
            events=args.events,
            acknowledgements=args.acknowledgements,
        )
        write_receipt(args.output, base.model_dump(mode="json"))
    except (OSError, csv.Error, ValueError, OverflowError) as exc:
        print(f"Base JSON conversion stopped. {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

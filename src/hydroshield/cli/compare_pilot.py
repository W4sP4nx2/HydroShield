"""Compare locally saved HydroShield v1.2 reports for the same pilot cohort."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from hydroshield.evaluation.pilot_comparison import (
    FixedHorizonReport,
    compare_pilot_reports,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="baseline metrics response JSON")
    parser.add_argument("pilot", type=Path, help="pilot metrics response JSON")
    parser.add_argument(
        "--data-basis", choices=("synthetic_fixture", "study_receipts"), default=None,
        help="label the source of the reports without granting study authority",
    )
    args = parser.parse_args()
    try:
        baseline = FixedHorizonReport.model_validate_json(args.baseline.read_bytes())
        pilot = FixedHorizonReport.model_validate_json(args.pilot.read_bytes())
        result = compare_pilot_reports(baseline, pilot)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps({"data_basis": args.data_basis, **result}, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

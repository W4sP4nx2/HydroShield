"""Compare baseline and HydroShield replay bundles for the same intake cohort."""

import argparse
import sys
from hashlib import sha256
from pathlib import Path

from hydroshield.cli.replay_intake import write_receipt
from hydroshield.evaluation.intake_comparison import compare_intake_workflows
from hydroshield.evaluation.intake_replay_inputs import IntakeReplayInput


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "baseline",
        type=Path,
        help="validated replay JSON with incumbent workflow outcomes",
    )
    parser.add_argument(
        "hydroshield",
        type=Path,
        help="validated replay JSON with HydroShield workflow outcomes",
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="new comparison receipt path"
    )
    args = parser.parse_args(argv)
    try:
        baseline, hydroshield = (
            args.baseline.read_bytes(),
            args.hydroshield.read_bytes(),
        )
        report = compare_intake_workflows(
            IntakeReplayInput.model_validate_json(baseline),
            IntakeReplayInput.model_validate_json(hydroshield),
        )
        write_receipt(
            args.output,
            {
                **report,
                "bundle_sha256": {
                    "existing_workflow": sha256(baseline).hexdigest(),
                    "hydroshield": sha256(hydroshield).hexdigest(),
                },
            },
        )
    except (OSError, ValueError, OverflowError) as exc:
        print(f"Matched intake comparison stopped. {exc}", file=sys.stderr)
        return 2
    print(f"Saved {report['decision']} comparison to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

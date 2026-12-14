from __future__ import annotations

import argparse
import json
from pathlib import Path

from hydroshield.pipelines.refreeze_mastr_bundle import refreeze_reviewed_bundle
from hydroshield.reviewed_bundle import (
    package_reviewed_bundle,
    validate_data_archive_destination,
    write_data_archive_receipt,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Apply a completed human duplicate review and build a new "
            "fail-closed MaSTr1325 data bundle"
        )
    )
    parser.add_argument("--base-bundle", type=Path, required=True)
    parser.add_argument("--review-csv", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--decision", type=Path, required=True)
    parser.add_argument("--duplicate-review-receipt", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--output-bundle", type=Path, required=True)
    parser.add_argument("--output-archive", type=Path, required=True)
    parser.add_argument("--archive-receipt", type=Path, required=True)
    args = parser.parse_args()

    for output in (args.output_bundle, args.output_archive, args.archive_receipt):
        if output.exists():
            raise FileExistsError(f"output already exists: {output}")

    validate_data_archive_destination(
        bundle_root=args.output_bundle, output_path=args.output_archive
    )
    refreeze = refreeze_reviewed_bundle(
        base_bundle_root=args.base_bundle,
        review_csv=args.review_csv,
        summary_path=args.summary,
        decision_path=args.decision,
        duplicate_review_receipt_path=args.duplicate_review_receipt,
        contract_path=args.contract,
        output_root=args.output_bundle,
    )
    archive = package_reviewed_bundle(
        bundle_root=args.output_bundle,
        output_path=args.output_archive,
    )
    write_data_archive_receipt(archive, args.archive_receipt)
    print(
        json.dumps(
            {
                "refreeze": refreeze.model_dump(mode="json"),
                "archive": archive.model_dump(mode="json"),
                "archive_receipt": str(args.archive_receipt),
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()

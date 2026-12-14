from __future__ import annotations

import argparse
import json
from pathlib import Path

from hydroshield.vision_data_gap import (
    audit_vision_data_gaps,
    write_vision_data_gap_receipt,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Audit segmentation data coverage without training a model"
    )
    parser.add_argument("--eda-report", type=Path, required=True)
    parser.add_argument("--sample-metrics", type=Path, required=True)
    parser.add_argument("--duplicate-summary", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    receipt = audit_vision_data_gaps(
        eda_report_path=args.eda_report,
        sample_metrics_path=args.sample_metrics,
        duplicate_review_summary_path=args.duplicate_summary,
    )
    if args.output is not None:
        write_vision_data_gap_receipt(receipt, args.output)
    print(json.dumps(receipt.model_dump(mode="json"), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

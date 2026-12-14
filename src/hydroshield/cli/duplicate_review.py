from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from hydroshield.duplicate_review import (
    build_accessible_review_index,
    build_duplicate_review_recommendation_draft,
    build_duplicate_review_template,
    finalize_duplicate_review,
    validate_duplicate_review_decision,
    write_duplicate_review_receipt,
    write_json_without_overwrite,
)
from hydroshield.duplicate_review_worksheet import (
    build_accessible_decision_worksheet,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prepare or validate the human MaSTr duplicate-review gate"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    template = subparsers.add_parser("template")
    template.add_argument("--review-csv", type=Path, required=True)
    template.add_argument("--summary", type=Path, required=True)
    template.add_argument("--output", type=Path, required=True)

    finalize = subparsers.add_parser("finalize")
    finalize.add_argument("--review-csv", type=Path, required=True)
    finalize.add_argument("--summary", type=Path, required=True)
    finalize.add_argument("--decision", type=Path, required=True)
    finalize.add_argument("--output", type=Path, required=True)

    validate = subparsers.add_parser("validate")
    validate.add_argument("--review-csv", type=Path, required=True)
    validate.add_argument("--summary", type=Path, required=True)
    validate.add_argument("--decision", type=Path, required=True)

    accessible = subparsers.add_parser("accessibility-index")
    accessible.add_argument("--review-csv", type=Path, required=True)
    accessible.add_argument("--summary", type=Path, required=True)
    accessible.add_argument("--output", type=Path, required=True)

    worksheet = subparsers.add_parser("reviewer-worksheet")
    worksheet.add_argument("--review-csv", type=Path, required=True)
    worksheet.add_argument("--summary", type=Path, required=True)
    worksheet.add_argument("--output", type=Path, required=True)

    draft = subparsers.add_parser("recommendation-draft")
    draft.add_argument("--review-csv", type=Path, required=True)
    draft.add_argument("--summary", type=Path, required=True)
    draft.add_argument("--recommendation", type=Path, required=True)
    draft.add_argument("--output", type=Path, required=True)

    args = parser.parse_args()
    if args.command == "template":
        payload = build_duplicate_review_template(
            review_csv=args.review_csv,
            summary_path=args.summary,
        )
        write_json_without_overwrite(payload, args.output)
    elif args.command == "recommendation-draft":
        payload = build_duplicate_review_recommendation_draft(
            review_csv=args.review_csv,
            summary_path=args.summary,
            recommendation_path=args.recommendation,
        )
        write_json_without_overwrite(payload, args.output)
    elif args.command == "accessibility-index":
        receipt = build_accessible_review_index(
            review_csv=args.review_csv,
            summary_path=args.summary,
            output_path=args.output,
        )
        payload = receipt.model_dump(mode="json")
    elif args.command == "reviewer-worksheet":
        receipt = build_accessible_decision_worksheet(
            review_csv=args.review_csv,
            summary_path=args.summary,
            output_path=args.output,
        )
        payload = receipt.model_dump(mode="json")
    elif args.command == "finalize":
        receipt = finalize_duplicate_review(
            review_csv=args.review_csv,
            summary_path=args.summary,
            decision_path=args.decision,
        )
        write_duplicate_review_receipt(receipt, args.output)
        payload = receipt.model_dump(mode="json")
    else:
        try:
            validation = validate_duplicate_review_decision(
                review_csv=args.review_csv,
                summary_path=args.summary,
                decision_path=args.decision,
            )
        except ValidationError as exc:
            errors = [
                {
                    "field": ".".join(str(part) for part in error["loc"]),
                    "message": error["msg"],
                    "type": error["type"],
                }
                for error in exc.errors(include_url=False, include_input=False)
            ]
            print(
                json.dumps(
                    {
                        "valid": False,
                        "receipt_issued": False,
                        "training_permitted": False,
                        "error_type": "ValidationError",
                        "error_count": len(errors),
                        "errors": errors,
                        "message": (
                            "Decision validation failed. Correct every listed "
                            "field and run validate again."
                        ),
                    },
                    indent=2,
                    sort_keys=True,
                ),
                file=sys.stderr,
            )
            raise SystemExit(2) from None
        except (OSError, ValueError) as exc:
            print(
                json.dumps(
                    {
                        "valid": False,
                        "receipt_issued": False,
                        "training_permitted": False,
                        "error_type": type(exc).__name__,
                        "message": str(exc),
                    },
                    indent=2,
                    sort_keys=True,
                ),
                file=sys.stderr,
            )
            raise SystemExit(2) from None
        payload = validation.model_dump(mode="json")
    print(json.dumps(payload, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

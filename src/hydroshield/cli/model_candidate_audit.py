from __future__ import annotations

import argparse
import json
from pathlib import Path

from hydroshield.model_candidate_audit import (
    audit_model_candidate,
    write_model_candidate_audit,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Audit an external segmentation candidate without promoting it"
    )
    parser.add_argument("--external-root", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    receipt = audit_model_candidate(args.external_root)
    if args.output is not None:
        write_model_candidate_audit(receipt, args.output)
    print(json.dumps(receipt.model_dump(mode="json"), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

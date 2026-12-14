from __future__ import annotations

import argparse
import json
from pathlib import Path

from hydroshield.colab_handoff import reconcile_colab_inputs, write_colab_handoff
from hydroshield.colab_handoff import (
    build_colab_input_registry,
    write_colab_input_registry,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Reconcile local Colab inputs without mutating controlled evidence"
    )
    parser.add_argument("--project-archive", type=Path, required=True)
    parser.add_argument("--controlled-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--candidate-registry-output",
        type=Path,
        help=(
            "Optional new, non-overwriting COLAB_INPUTS candidate bound to "
            "the current project, data and authorization files"
        ),
    )
    args = parser.parse_args()
    receipt = reconcile_colab_inputs(
        project_archive=args.project_archive,
        controlled_root=args.controlled_root,
    )
    write_colab_handoff(receipt, args.output)
    if args.candidate_registry_output is not None:
        colab_root = args.controlled_root / "colab"
        registry = build_colab_input_registry(
            project_archive=args.project_archive,
            data_archive=colab_root / "HydroShield-segmentation-data.zip",
            authorization_receipt=colab_root / "RUN_AUTHORIZATION.json",
        )
        write_colab_input_registry(registry, args.candidate_registry_output)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "authorization_valid": receipt.authorization_valid,
                "all_current_hashes_match": receipt.all_current_hashes_match,
                "training_permitted": receipt.training_permitted,
                "candidate_registry": (
                    str(args.candidate_registry_output)
                    if args.candidate_registry_output is not None
                    else None
                ),
            },
            sort_keys=True,
        )
    )

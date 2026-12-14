from __future__ import annotations

import argparse
import json
from pathlib import Path

from hydroshield.public_benchmark import (
    assess_public_benchmark_readiness,
    load_public_benchmark_program,
    write_public_benchmark_receipt,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Assess the fail-closed public benchmark rehearsal contract"
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--data-root", type=Path)
    parser.add_argument("--audit-mendeley", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.audit_mendeley:
        if args.data_root is None:
            parser.error("--audit-mendeley requires --data-root")
        from hydroshield.evaluation.mendeley_telemetry import SOURCE_ID, audit_mendeley

        program = load_public_benchmark_program(args.config)
        source = next(item for item in program.sources if item.source_id == SOURCE_ID)
        payload = audit_mendeley(source, args.data_root)
        result = json.dumps(payload, indent=2, sort_keys=True) + "\n"
        if args.output is not None:
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(result)
        else:
            print(result, end="")
        return
    receipt = assess_public_benchmark_readiness(args.config, args.data_root)
    if args.output is not None:
        write_public_benchmark_receipt(receipt, args.output)
    print(json.dumps(receipt.model_dump(mode="json"), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

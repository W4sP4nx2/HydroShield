"""Run the pinned OpenRouter fact-order comparison on built-in synthetic cases."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path

from hydroshield.cli.openrouter_smoke import BASE_URL, DEFAULT_MODEL, DEFAULT_PROVIDER
from hydroshield.evaluation.fact_order_eval import evaluate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, required=True, help="Path for a new eval receipt"
    )
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--provider", default=DEFAULT_PROVIDER)
    args = parser.parse_args()
    key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not key:
        parser.error("Set OPENROUTER_API_KEY before running a live eval")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.output.exists():
        parser.error("Choose a fresh output path to preserve prior measurements")

    try:
        from openai import OpenAI
    except ImportError:
        parser.error("Install the optional OpenAI Python SDK before running a live eval")

    started = datetime.now(timezone.utc)
    with OpenAI(base_url=BASE_URL, api_key=key, timeout=12, max_retries=0) as client:
        receipt = evaluate(client, args.model, args.provider)
    receipt["started_at_utc"] = started.isoformat()
    receipt["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps(receipt["results"], indent=2))
    return 0 if receipt["results"]["openrouter_accepted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

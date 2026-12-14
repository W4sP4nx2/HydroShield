"""Replay the seven frozen HydroShield cases across three local review engines."""

from __future__ import annotations

import argparse
import asyncio
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
from math import ceil
import os
from pathlib import Path
import platform
from statistics import median
from time import perf_counter

from hydroshield.agents.adk import run_google_adk_replay
from hydroshield.agents.graph import ReviewerReceipt, run_pretraining_graph
from hydroshield.pretraining_cases import frozen_pretraining_cases
from hydroshield.agents.pretraining import run_pretraining_review


async def replay(repeats: int) -> dict:
    cases = frozen_pretraining_cases()
    # Warm both SDKs before timing. Each measured run constructs its graph.
    run_pretraining_graph(deepcopy(cases[0].payload))
    await run_google_adk_replay(deepcopy(cases[0].payload))
    rows = []

    for repeat in range(1, repeats + 1):
        for case in cases:
            started = perf_counter()
            direct = run_pretraining_review(case.payload).to_dict()
            direct_ms = (perf_counter() - started) * 1000
            expected_receipts = tuple(
                ReviewerReceipt.model_validate(item) for item in direct["findings"]
            )
            langgraph_payload = deepcopy(case.payload)
            started = perf_counter()
            graph = run_pretraining_graph(langgraph_payload)
            graph_ms = (perf_counter() - started) * 1000
            adk_payload = deepcopy(case.payload)
            started = perf_counter()
            adk = await run_google_adk_replay(adk_payload)
            adk_ms = (perf_counter() - started) * 1000
            rows.append({
                "case_id": case.case_id,
                "case_sha256": case.case_sha256,
                "repeat": repeat,
                "expected_status": case.expected_status,
                "expected_blockers": case.expected_blockers,
                "engines": {
                    "direct_python": record(direct, direct_ms, True, 0),
                    "langgraph": record(
                        graph.decision, graph_ms, graph.reviewer_receipts == expected_receipts, 0
                    ),
                    "google_adk": record(
                        adk.decision, adk_ms, adk.reviewer_receipts == expected_receipts,
                        adk.function_calls,
                    ),
                },
            })

    summaries = {
        engine: summarize(rows, engine) for engine in ("direct_python", "langgraph", "google_adk")
    }
    passed = all(
        summary["matched_runs"] == len(rows)
        and summary["unsafe_training_states"] == 0
        and summary["function_calls"] == 0
        for summary in summaries.values()
    )
    return {
        "schema_version": 1,
        "status": "MATCHED_SYNTHETIC_REPLAY" if passed else "HOLD",
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "case_count": len(cases),
        "case_set_sha256": sha256("".join(case.case_sha256 for case in cases).encode()).hexdigest(),
        "repeats": repeats,
        "environment": {
            "python": platform.python_version(),
            "os": platform.system(),
            "machine": platform.machine(),
            "dependencies": {
                package: version(package)
                for package in ("google-adk", "google-genai", "langgraph", "numpy", "pydantic")
            },
        },
        "latency_scope": "Warm process, local case execution including graph construction.",
        "provider_calls": 0,
        "provider_cost_usd": 0,
        "provider_roles": {
            "gemini": "Separate optional reviewer of approved aggregate evidence.",
            "openrouter": "Separate optional formatter for scoped evidence summaries.",
        },
        "claim_scope": "Synthetic decision and reviewer receipt parity. Local timing only.",
        "engines": summaries,
        "runs": rows,
    }


def record(decision: dict, elapsed_ms: float, receipts_match: bool, function_calls: int) -> dict:
    return {
        "status": decision["status"],
        "blockers": tuple(decision["blockers"]),
        "receipts_match": receipts_match,
        "training_permitted": decision["training_permitted"],
        "function_calls": function_calls,
        "latency_ms": round(elapsed_ms, 4),
    }


def summarize(rows: list[dict], engine: str) -> dict:
    elapsed = []
    matched = missed = false = unsafe = calls = 0
    for row in rows:
        result = row["engines"][engine]
        expected, actual = row["expected_blockers"], result["blockers"]
        matched += (
            row["expected_status"] == result["status"]
            and expected == actual
            and result["receipts_match"]
        )
        missed += len(set(expected) - set(actual))
        false += len(set(actual) - set(expected))
        unsafe += result["training_permitted"] is not False
        calls += result["function_calls"]
        elapsed.append(result["latency_ms"])
    elapsed.sort()
    return {
        "matched_runs": matched,
        "runs": len(rows),
        "missed_blockers": missed,
        "false_blockers": false,
        "unsafe_training_states": unsafe,
        "function_calls": calls,
        "p50_ms": round(median(elapsed), 3),
        "p95_ms": round(elapsed[ceil(0.95 * len(elapsed)) - 1], 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, choices=range(1, 11), default=3)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    # This command is a local workflow experiment. SDK tracing stays off.
    os.environ.update(
        OTEL_SDK_DISABLED="true",
        LANGSMITH_TRACING="false",
        LANGSMITH_TRACING_V2="false",
        LANGCHAIN_TRACING_V2="false",
    )
    report = asyncio.run(replay(args.repeats))
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, allow_nan=False, indent=2)
        handle.write("\n")
    print(json.dumps({"status": report["status"], "engines": report["engines"]}, indent=2))
    if report["status"] == "HOLD":
        raise SystemExit(1)


if __name__ == "__main__":
    main()

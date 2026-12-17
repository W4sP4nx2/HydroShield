"""Run today's review flow in plain Python, LangGraph and Google ADK, and compare outcomes and speed.

Without options it uses fixed stand-in models, needs no key and sends nothing. The time is then the engine's own overhead.
--write  update the table on the dashboard (frontend/demo/framework-receipt.js) and in docs/AGENT_ENGINES.md
--live   also run the six product cases once in each engine with the AI key from your local .env file or environment

Google ADK is not part of the product, so it needs its own environment. docs/AGENT_ENGINES.md has the commands.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import tempfile
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import sleep

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
os.environ.update(OTEL_SDK_DISABLED="true", LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false")  # Nothing goes to a tracing service.

from backend.agents.settings import read_settings  # noqa: E402
from backend.evals.comparison import compare, live  # noqa: E402

PAGE, DOC = ROOT / "frontend/demo/framework-receipt.js", ROOT / "docs/AGENT_ENGINES.md"
START, END = "<!-- table: start -->", "<!-- table: end -->"


def versions() -> dict[str, str]:
    found = {}
    for name in ("langgraph", "google-adk", "pydantic"):
        try:
            found[name] = version(name)
        except PackageNotFoundError:
            pass
    return found


def table(report: dict) -> str:
    lines = ["| Engine | Matching runs | Missed / false holds | Broken handoffs let through | Monitor notes sent / expected | Stops for a person | p50 | p95 |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for item in report["engines"].values():
        if item["status"] != "RUN":
            lines.append(f"| {item['label']} | Not run. {item['reason']} | | | | | | |")
            continue
        lines.append(
            f"| {item['label']} | {item['matched_runs']} / {item['runs']} | {item['missed_blockers']} / {item['false_blockers']} "
            f"| {item['broken_handoffs_let_through']} of {item['broken_handoffs']} | {item['notes_fired']} / {item['notes_expected']} "
            f"| {item['person_reached']} / {item['person_expected']} | {item['p50_ms']:.1f} ms | {item['p95_ms']:.1f} ms |")
    return "\n".join(lines)


def write(report: dict) -> None:
    PAGE.write_text("// Written by scripts/compare_agent_engines.py. Synthetic cases and fixed stand-in models.\nconst FRAMEWORK_REPLAY_RECEIPT = "
                    + json.dumps(report, indent=2) + ";\n", encoding="utf-8")
    text = DOC.read_text(encoding="utf-8")
    note = (f"Measured on {report['recorded_at_utc'][:10]}, {report['machine']}, with {', '.join(f'{name} {number}' for name, number in report['versions'].items())}. "
            f"{report['review_cases']} review cases × {report['repeats']} repeats, and {report['handoff_scenarios']} handoff scenarios. "
            f"LangGraph without saving its steps to disk: p50 {report['langgraph_in_memory_p50_ms']:.1f} ms.")
    DOC.write_text(f"{text.split(START)[0]}{START}\n{table(report)}\n\n{note}\n{END}{text.split(END)[1]}", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repeats", type=int, choices=range(1, 21), default=5)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--pause", type=float, default=15, help="seconds between live cases, for free keys")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        report = compare(Path(folder), options.repeats)
        report.pop("details")
        report.update(recorded_at_utc=datetime.now(UTC).isoformat(timespec="seconds"), machine=f"{platform.system()} {platform.machine()}", versions=versions())
        print(table(report))
        print(f"\n{report['status']}. LangGraph without saving its steps: p50 {report['langgraph_in_memory_p50_ms']:.1f} ms.")
        if options.write:
            if report["status"] != "MATCHED":
                raise SystemExit("The page and the document were not changed, because an engine did not match or did not run.")
            write(report)
        if options.live:
            if not (chosen := read_settings().chosen()):
                raise SystemExit("No AI key is set. Put one in your local .env file yourself, then run this again.")
            print(f"\nLive, with your {chosen[0]} key:")
            for item in live(Path(folder), chosen[1], lambda: sleep(options.pause))["engines"].values():
                print(f"{item['label']}: AI answered {item['ai_answered']} of {item['cases']}, missed / false holds {item['missed_blockers']} / "
                      f"{item['false_blockers']}, AI p50 {item['ai_p50_ms']} ms, everything else p50 {item['rest_p50_ms']} ms, "
                      f"failed checks: {', '.join(item['failed_checks']) or 'none'}")
    if report["status"] == "HOLD":
        raise SystemExit(1)


if __name__ == "__main__":
    main()

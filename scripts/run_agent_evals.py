"""Run the eval cases through the real review flow.

Without options: fixed rules only, no key, no network.
--live   ask for a key with a hidden prompt, run the AI agents and have an AI judge score each answer
--align  ask for a key, judge the local runs that a person labelled, and compare the two

Usage: PYTHONPATH=src:. .venv/bin/python scripts/run_agent_evals.py [--live | --align]
The key is kept in memory only. Scores go to runs/evals/.
"""

from __future__ import annotations

import argparse
import getpass
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from time import sleep

from pydantic import SecretStr

from backend.agents.crew import AgentInputError, Crew
from backend.agents.flow import Flow, RunContext, RunNotFound
from backend.agents.knowledge import Knowledge
from backend.agents.openrouter import ProviderError
from backend.agents.providers import KEY_HELP, Providers
from backend.agents.store import open_store
from backend.evals import checks
from backend.evals.cases import load, sources
from backend.evals.judge import alignment, judge


def ask_key(router: Providers) -> str:
    key = SecretStr(getpass.getpass("Paste your OpenRouter, Gemini or DeepSeek key (hidden): ").strip())
    if router.find(key) is None:
        raise SystemExit(KEY_HELP)
    try:
        router.check_key(key)
    except ProviderError as error:
        raise SystemExit(str(error)) from None
    return key


def body(flow: Flow, trace_id: str) -> dict:
    return next(json.loads(row.body) for row in flow.store.rows("run") if row.item_key == trace_id)


def save(report: dict) -> None:
    folder = Path("runs/evals")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(f"Saved to {path}")


def run_cases(router: Providers, key: SecretStr | None, pause: float = 0) -> dict:
    cases = load()
    rows = []
    with tempfile.TemporaryDirectory() as folder:  # Eval runs never mix with your own record log.
        flow = Flow(Crew(router, cases=lambda: sources(cases)), open_store(Path(folder)), Knowledge())
        for case in cases:
            sleep(pause)
            row: dict = {"id": case.id, "title": case.title}
            try:
                result = flow.start(case.scene or case.id, RunContext("eval", key, case.question))
                run = body(flow, result["review_id"])
                row.update(mode=result["mode"], effort=result["effort"], tokens=run["tokens"],
                           failed=checks.failures(case, result, run, keyed=bool(key)))
                if result["mode"] == "RULES_FALLBACK":
                    row["notice"] = result["notice"]
                row["calls"] = [{name: item[name] for name in ("agent", "model", "latency_ms", "tokens")} for item in result["usage"]]
                if key:
                    sleep(pause)
                    row["judge"] = judge(router, key, result, [step["block"] for step in run["steps"]])
            except (AgentInputError, ProviderError) as error:
                row.setdefault("failed", [])
                row["not_run"] = str(error)
            rows.append(row)
            score = row.get("judge")
            state = "SKIP" if "not_run" in row and "mode" not in row else "FAIL" if row["failed"] else "ok"
            print(f"{case.id}  {state:4}  {row.get('mode', ''):14} {row.get('effort', ''):6} {row.get('tokens', 0):6}  "
                  f"{'judge ' + ('pass' if score['passed'] else 'fail') if score else '':10}  {case.title}"
                  f"{'  <- ' + ', '.join(row['failed']) if row['failed'] else ''}{'  <- ' + row['not_run'] if 'not_run' in row else ''}")
    judged = [row["judge"] for row in rows if "judge" in row]
    return {"kind": "cases", "live": bool(key), "cases": rows, "passed": sum("mode" in row and not row["failed"] for row in rows),
            "judge_passed": sum(item["passed"] for item in judged) if judged else None}


def align(router: Providers, key: SecretStr) -> dict:
    flow = Flow(Crew(router), open_store(Path("tmp/agents")), Knowledge())
    labels = {item["trace_id"]: item for item in (json.loads(row.body) for row in flow.store.rows("label", "local"))}
    pairs, rows = [], []
    for trace_id, label in labels.items():
        try:
            result = flow.saved_result(trace_id, "local")
        except RunNotFound:
            continue  # Older than a week: only its trace is left.
        verdict = judge(router, key, result, [step["block"] for step in body(flow, trace_id)["steps"]])
        pairs.append((label["label"] == "GOOD", verdict["passed"]))
        rows.append({"trace_id": trace_id, "person": label["label"], "reason": label["reason"], "judge": verdict})
    report = {"kind": "alignment", **alignment(pairs), "labels": rows}
    print(json.dumps({name: value for name, value in report.items() if name != "labels"}, indent=1))
    if len(pairs) < 25:
        print(f"Only {len(pairs)} labelled runs. Label at least 25, good and bad, before you trust the judge.")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--live", action="store_true")
    choice.add_argument("--align", action="store_true")
    options = parser.parse_args()
    router = Providers()
    key = ask_key(router) if options.live or options.align else None
    report = align(router, key) if options.align and key else run_cases(router, key)
    save(report)
    if any(row.get("failed") for row in report.get("cases", [])):
        raise SystemExit(1)


if __name__ == "__main__":
    main()

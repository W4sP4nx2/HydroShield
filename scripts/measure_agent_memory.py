"""Measure the agent service's memory while it runs every case. macOS or Linux. No AI provider is called.

Usage: PYTHONPATH=src:. .venv/bin/python scripts/measure_agent_memory.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

CASES = ("INTAKE-01", "INTAKE-02", "SAT-01", "SAT-02")


def memory_mb() -> float:
    """Private memory of this process: what it would give back if it stopped."""
    if sys.platform == "darwin":
        text = subprocess.run(["/usr/bin/footprint", "-p", str(os.getpid())], capture_output=True, text=True, check=True).stdout
        value, unit = re.search(r"Footprint: ([\d.]+) (KB|MB|GB)", text).groups()
        return round(float(value) * {"KB": 1 / 1024, "MB": 1, "GB": 1024}[unit], 1)
    text = Path("/proc/self/smaps_rollup").read_text(encoding="utf-8")
    return round(sum(int(n) for n in re.findall(r"^Private_\w+:\s+(\d+) kB", text, re.M)) / 1024, 1)


def main() -> None:
    os.environ.pop("OPENROUTER_API_KEY", None)
    from backend.agents.app import create_app

    with tempfile.TemporaryDirectory() as folder:
        client = create_app(state_dir=Path(folder)).test_client()
        result = {"started_mb": memory_mb()}
        client.get("/ready")
        result["model_and_search_loaded_mb"] = memory_mb()
        times = {}
        for case in CASES:
            started = perf_counter()
            assert client.post("/api/review", json={"case_id": case, "question": ""}).status_code == 200
            times[case] = round((perf_counter() - started) * 1000)
        result.update(after_all_cases_mb=memory_mb(), first_run_ms=times)
        for _ in range(20):
            for case in CASES:
                client.post("/api/review", json={"case_id": case, "question": ""})
            client.post("/api/hydro/chat", json={"message": "What is the turbidity policy?"})
            client.get("/api/contracts")
        result["after_20_more_rounds_mb"] = memory_mb()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

"""Run the deterministic suite and write a compact thesis evidence receipt."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "docs" / "research" / "evidence" / "implementation_test_receipt.json"
COLLECTED_LINE = re.compile(r"^(tests/[^:]+):\s+(\d+)$")


def _run(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytest", *arguments],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


def main() -> None:
    collected = _run(["--collect-only", "-q"])
    if collected.returncode != 0:
        raise SystemExit(collected.stdout + collected.stderr)

    modules: dict[str, int] = {}
    for line in collected.stdout.splitlines():
        match = COLLECTED_LINE.match(line.strip())
        if match:
            modules[match.group(1)] = int(match.group(2))
    if not modules:
        raise RuntimeError("pytest collection produced no auditable module counts")

    test_count = sum(modules.values())
    with tempfile.TemporaryDirectory(prefix="hydroshield-test-receipt-") as tmp:
        junit = Path(tmp) / "pytest.xml"
        executed = _run(
            ["--disable-warnings", "-q", f"--junitxml={junit}"]
        )
        if executed.returncode != 0:
            raise SystemExit(executed.stdout + executed.stderr)
        root = ET.parse(junit).getroot()
        suite = root if root.tag == "testsuite" else root.find("testsuite")
        if suite is None:
            raise RuntimeError("pytest JUnit report has no test suite")
        executed_count = int(suite.attrib.get("tests", "0"))
        failures = int(suite.attrib.get("failures", "0"))
        errors = int(suite.attrib.get("errors", "0"))
        skipped = int(suite.attrib.get("skipped", "0"))
    if executed_count != test_count:
        raise RuntimeError(
            "pytest collection and execution counts do not match: "
            f"{test_count} collected, {executed_count} executed"
        )
    passed = executed_count - failures - errors - skipped
    receipt = {
        "schema_version": "1.0",
        "verified_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "collection_command": f"{sys.executable} -m pytest --collect-only -q",
        "verification_command": f"{sys.executable} -m pytest --disable-warnings -q",
        "test_modules": len(modules),
        "tests_collected": test_count,
        "tests_passed": passed,
        "tests_skipped": skipped,
        "tests_failed": failures,
        "tests_errors": errors,
        "module_counts": modules,
        "evidence_scope": "Deterministic local behavior on fixtures, public examples, and contract failure paths.",
        "claim_ceiling": [
            "No target-utility authorization or source-semantic validation is implied.",
            "No trained target model, target-site accuracy, whole-path edge performance, or field effect is implied.",
        ],
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    receipt["source_sha256"] = sha256(OUTPUT.read_bytes()).hexdigest()
    receipt["transformation"] = "The interpreter path was normalized for the public fixture. Counts and timestamp are unchanged."
    for key in ("collection_command", "verification_command"):
        receipt[key] = receipt[key].replace(sys.executable, "python", 1)
    OUTPUT.with_suffix(".public.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(
        f"wrote {OUTPUT.relative_to(ROOT)}: {passed} passed, "
        f"{skipped} skipped in {len(modules)} modules"
    )


if __name__ == "__main__":
    main()

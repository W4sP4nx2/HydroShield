"""The real-AI test stops at a provider's limit, always removes the key and never saves it."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import ai_matrix  # noqa: E402


def test_a_used_up_key_stops_the_provider_and_is_removed(monkeypatch):
    calls = []

    class Boss:
        def __init__(self, role):
            pass

        def call(self, path, body=None, method="POST"):
            calls.append((method, path))
            return 200, {}

    failed = {"ok": False, "mode": "RULES_FALLBACK", "failures": [{"block": "triage", "category": "QUOTA", "provider_status": 402}]}
    monkeypatch.setattr(ai_matrix, "Visitor", Boss)
    monkeypatch.setattr(ai_matrix, "run_case", lambda boss, case_id: failed)
    report = ai_matrix.run_provider("openrouter", "not-a-real-key")
    assert report["stopped"] == "QUOTA at SAT-01" and len(report["cases"]) == 1 and not report["hydro"]
    assert calls[-1] == ("DELETE", "key") and "not-a-real-key" not in str(report)


def test_a_total_cost_needs_every_cost():
    assert ai_matrix.cost([0.001, 0.002]) == 0.003
    assert ai_matrix.cost([0.001, None]) is None and ai_matrix.cost([]) is None

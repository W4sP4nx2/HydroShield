"""The real-AI test stops at a provider's limit, always removes the key and never saves it."""

import json
import os
import pty
import select
import sys
from contextlib import nullcontext
from pathlib import Path
from time import monotonic

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import ai_matrix  # noqa: E402
from backend.agents import gemini, groq, openrouter  # noqa: E402

ROOT = Path(__file__).parents[1]
FAKE = "gsk_" + "a1" * 20  # Not a real key.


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
    report = ai_matrix.run_provider("openrouter", "not-a-real-key", ai_matrix.steps_for(None, False))
    assert report["stopped"] == "QUOTA at SAT-01" and len(report["cases"]) == 1 and not report["hydro"]
    assert calls[-1] == ("DELETE", "key") and "not-a-real-key" not in str(report)


def test_a_total_cost_needs_every_cost():
    assert ai_matrix.cost([0.001, 0.002]) == 0.003
    assert ai_matrix.cost([0.001, None]) is None and ai_matrix.cost([]) is None


def test_a_short_rerun_takes_only_what_is_missing_and_keeps_the_rest():
    good, bad = {"mode": "AI_ASSISTED", "failures": []}, {"mode": "AI_ASSISTED", "failures": [{"category": "QUOTA"}]}
    earlier = {"started_at_utc": "T1", "cases": [{"case": "INTAKE-01", **good}, {"case": "WATER-01", **bad}], "hydro": []}
    steps = ai_matrix.steps_for(earlier, True)
    assert steps[:5] == ["SAT-01", "SAT-02", "en", "pt-BR", "th"] and "INTAKE-01" not in steps and "WATER-01" in steps
    new = ai_matrix.joined(earlier, {"started_at_utc": "T2", "cases": [{"case": "WATER-01", **good}], "images": [], "hydro": [{"language": "en", **good}]})
    assert [row["case"] for row in new["cases"]] == ["INTAKE-01", "WATER-01"] and new["cases"][1]["failures"] == []
    assert new["first_started_at_utc"] == "T1" and ai_matrix.steps_for(new, True) == ["SAT-01", "SAT-02", "pt-BR", "th", "INTAKE-02", "FLOOD-01"]


DRIVER = """
import sys, time
sys.path.insert(0, "scripts")
import ai_matrix
from pathlib import Path
from types import SimpleNamespace
ai_matrix.REPORT = Path(sys.argv.pop())
ai_matrix.httpx = SimpleNamespace(get=lambda *a, **k: time.sleep(0.5) or SimpleNamespace(status_code=200), HTTPError=OSError)
def run(name, key, steps):
    assert key.startswith("gsk_a1")
    print("RUNNING", flush=True)
    time.sleep(0.8)
    return {"provider": "Groq", "cases": [{"case": "SAT-01", "note": key}], "images": [], "hydro": [], "stopped": None}
ai_matrix.run_provider = run
ai_matrix.main()
print("ENDED", flush=True)
"""


def test_nothing_that_is_typed_reaches_the_screen_or_a_file(tmp_path):
    """A key is pasted too early, half, into the prompt and again during the test. It must show nowhere."""
    report = tmp_path / "result.json"
    child, screen = pty.fork()
    if child == 0:
        os.chdir(ROOT)
        os.execv("/bin/sh", ["sh", "-c", 'stty -echo; echo QUIET; exec "$@"', "sh", sys.executable, "-c", DRIVER, "--provider", "groq", str(report)])
    shown, sent, end = "", set(), monotonic() + 40
    plan = [("QUIET", FAKE + "\n", 1), ("then press Enter", FAKE[:12] + "\n", 1), ("then press Enter", FAKE + "\n", 2), ("RUNNING", FAKE + "\n", 1)]
    while "ENDED" not in shown and monotonic() < end:
        if select.select([screen], [], [], 0.1)[0]:
            try:
                shown += os.read(screen, 4096).decode()
            except OSError:
                break
        for number, (mark, text, times) in enumerate(plan):
            if number not in sent and shown.count(mark) >= times:
                sent.add(number)
                os.write(screen, text.encode())
    os.close(screen)
    os.waitpid(child, 0)
    assert len(sent) == 4 and "ENDED" in shown and "not a complete Groq key" in shown
    assert FAKE[:12] not in shown and "gsk_" not in shown
    assert "gsk_" not in report.read_text() and json.loads(report.read_text())["providers"][0]["cases"][0]["note"] == "[key removed]"


def test_the_launcher_hides_typing_before_anything_else_and_asks_nothing_itself():
    code = (ROOT / "scripts/ai_matrix.sh").read_text(encoding="utf-8")
    lines = [line for line in code.splitlines() if line and not line.startswith("#")]
    assert lines[0].startswith("stty -echo") and "read " not in code
    source = (ROOT / "scripts/ai_matrix.py").read_text(encoding="utf-8")
    assert source.count("getpass(") == 1 and "input(" not in source


def test_without_a_terminal_it_does_not_ask(monkeypatch):
    monkeypatch.setattr(sys, "stdin", open(os.devnull))
    with pytest.raises(SystemExit), ai_matrix.silent():
        pass


def test_groq_says_when_its_daily_limit_ends():
    reply = httpx.Response(429, headers={"x-ratelimit-remaining-requests": "0", "retry-after": "610"})
    assert groq.explain(reply) == ("DAILY_QUOTA", "This Groq key has used its requests for today. Try again in 11 minutes.")


def test_a_complete_key_means_the_same_as_in_the_product():
    for name, client in (("openrouter", openrouter), ("gemini", gemini), ("groq", groq)):
        assert ai_matrix.KEYS[name].pattern == client.KEY_FORMAT.pattern
    assert ai_matrix.KEY.sub("x", FAKE[:12]) == "x"


def test_a_refused_key_changes_no_saved_result(monkeypatch, tmp_path):
    report = tmp_path / "result.json"
    report.write_text('{"providers": []}')
    monkeypatch.setattr(ai_matrix, "REPORT", report)
    monkeypatch.setattr(ai_matrix, "silent", nullcontext)
    monkeypatch.setattr(ai_matrix, "ask_key", lambda name: FAKE)
    monkeypatch.setattr(ai_matrix.httpx, "get", lambda *a, **k: httpx.Response(200))
    monkeypatch.setattr(ai_matrix, "run_provider", lambda *a: {"cases": [], "images": [], "hydro": [], "stopped": f"Not valid: {FAKE}"})
    monkeypatch.setattr(sys, "argv", ["ai_matrix.py", "--provider", "groq"])
    with pytest.raises(SystemExit) as stop:
        ai_matrix.main()
    assert "Not valid" in str(stop.value) and "gsk_" not in str(stop.value) and report.read_text() == '{"providers": []}'


def test_overview_shows_the_saved_result_and_counts_only_finished_answers():
    row = {"ok": True, "mode": "AI_ASSISTED"}
    found = [{"provider": "Groq", "started_at_utc": "2026-12-17T11:30", "stopped": "QUOTA at WATER-01",
              "cases": [row, {**row, "ok": False}, {**row, "mode": "RULES_FALLBACK"}]}]
    assert ai_matrix.receipt(found) == {"cases": 6, "providers": [{"provider": "Groq", "date": "2026-12-17", "limited": True, "finished": 1}]}
    saved = (ROOT / "frontend/demo/ai-test-receipt.js").read_text(encoding="utf-8")
    assert saved.startswith("// Written by scripts/ai_matrix.py --write from a real run.") and '"finished"' in saved

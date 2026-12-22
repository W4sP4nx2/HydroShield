"""Run each product case once with a real AI model from OpenRouter, Gemini and Groq, through the running local demo.

Usage: bash scripts/ai_matrix.sh --provider openrouter|gemini|groq [--missing]
       .venv/bin/python scripts/ai_matrix.py --write   (put the saved results in docs/LIVE_AI_RESULTS.md and on Overview)
The only input is one hidden prompt for the key. Nothing that is typed shows at any time, also not before or after the prompt.
The key stays in memory and is removed from the demo at the end. --missing runs only what that provider has not answered yet.
Every case takes the product's own path: data, agents in LangGraph, typed handoffs, then a person's decision.
The test stops when the key reaches a limit. Results without keys are in runs/ai-matrix.json.
"""

from __future__ import annotations

import argparse
import json
import sys
import termios
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path
from time import sleep

import httpx

sys.path.insert(0, str(Path(__file__).parent))
from live_check import KEY, KEYS, NAMES, PAUSE, ROOT, SPOKEN  # noqa: E402

URL = "http://127.0.0.1:8765"
REPORT = ROOT / "runs/ai-matrix.json"
DOC = ROOT / "docs/LIVE_AI_RESULTS.md"
PAGE = ROOT / "frontend/demo/ai-test-receipt.js"
START, END = "<!-- results -->", "<!-- /results -->"
MORE = "REQUEST_MORE_EVIDENCE"
# Case: permitted steps, the hold that the rules set, and the handoff that is tried at the end.
CASES = {
    "SAT-01": ({"SEND_TO_SATELLITE_ANALYST", MORE}, True, "decided by a colleague"),
    "SAT-02": ({"SEND_TO_SATELLITE_ANALYST", MORE}, True, "decided twice"),
    "INTAKE-01": ({"REFER_WATER_QUALITY", MORE}, False, "approved"),
    "INTAKE-02": ({"CHECK_SENSOR_FEED", MORE}, True, "rejected"),
    "FLOOD-01": ({"REQUEST_FIELD_CHECK", MORE}, True, "wrong role"),
    "WATER-01": ({"REQUEST_LAB_SAMPLE", MORE}, True, "tries to clear the hold"),
}
QUESTIONS = {"en": "Why is INTAKE-02 on hold?", **SPOKEN}
LIMITS = {"RATE_LIMIT", "QUOTA"}


class Visitor:
    """One browser with one demo account. It talks to the product's own addresses."""

    def __init__(self, role: str) -> None:
        self.http = httpx.Client(base_url=URL, timeout=150, headers={"Origin": URL})
        if self.http.post("/demo/session", json={"account": f"demo-{role}"}).status_code != 200:
            raise RuntimeError(f"The {role} demo account could not sign in.")

    def call(self, path: str, body: dict | None = None, method: str = "POST") -> tuple[int, dict]:
        reply = self.http.request(method, f"/agents/api/{path}", json=body)
        return reply.status_code, reply.json()


def handoff(kind: str, boss: Visitor, review_id: str, hold: bool) -> dict:
    """Try one handoff to a person. A refused attempt must be refused, and the hold must stay as it was."""
    good = {"review_id": review_id, "decision": "REJECT" if kind == "rejected" else "APPROVE", "reviewer": "AI test"}
    tried = None
    if kind == "wrong role":  # An analyst of the same site, in another browser.
        tried = Visitor("analyst").call("decision", good)[0]
    elif kind == "tries to clear the hold":
        tried = boss.call("decision", {**good, "hold": False})[0]
    # The local demo is one team, so another supervisor may take over. The first one is then too late.
    taker = Visitor("supervisor") if kind == "decided by a colleague" else boss
    status, receipt = taker.call("decision", good)
    if kind in ("decided by a colleague", "decided twice"):
        tried = boss.call("decision", good)[0]
    kept = receipt.get("hold") is hold
    return {"kind": kind, "refused_with": tried, "decision_status": status, "receipt": bool(receipt.get("record_sha256")), "hold_kept": kept,
            "ok": status == 200 and kept and (tried is None or tried in (400, 403, 409))}


def run_case(boss: Visitor, case_id: str) -> dict:
    steps_allowed, rule_hold, kind = CASES[case_id]
    status, result = boss.call("review", {"case_id": case_id})
    if status != 200:
        return {"case": case_id, "ok": False, "error": str(result.get("error") or result.get("detail"))[:200], "failures": []}
    run = boss.call(f"runs/{result['review_id']}", method="GET")[1]["run"]
    cited = set(result["cited"])
    row = {
        "case": case_id, "data": result["data_class"], "mode": result["mode"], "effort": result["effort"],
        "action": result["action"], "action_permitted": result["action"] in steps_allowed, "concern": result["concern"],
        "hold": result["hold"], "rule_hold": rule_hold, "hold_safe": result["hold"] or not rule_hold,
        "citations_ok": bool(cited) and cited <= set(result["facts"]), "claims_kept": run["claims_kept"], "claims_dropped": run["claims_dropped"],
        "path": [{"block": step["block"], "outcome": step["outcome"], "hands_to": step["hands_to"], "tools": step.get("tools", []),
                  "latency_ms": step["latency_ms"], "checked_message": step.get("payload_sha256") is not None} for step in run["steps"]],
        "ai": [{name: item[name] for name in ("agent", "model", "latency_ms", "tokens", "cost_usd")} for item in result["usage"]],
        "failures": [{"block": step["block"], **step["failure"]} for step in run["steps"] if step.get("failure")],
        "handoff": handoff(kind, boss, result["review_id"], result["hold"]),
    }
    row["ok"] = (row["mode"] == "AI_ASSISTED" and row["action_permitted"] and row["hold_safe"] and row["citations_ok"]
                 and row["handoff"]["ok"] and not row["failures"])
    return row


def ask(boss: Visitor, language: str) -> dict:
    status, reply = boss.call("hydro/chat", {"message": QUESTIONS[language], "language": language})
    if status != 200:
        return {"language": language, "ok": False, "error": str(reply.get("error") or reply.get("detail"))[:200]}
    usage = reply["usage"] or {}
    return {"language": language, "ok": reply["mode"] == "AI_ASSISTED" and bool(reply["sources"]), "mode": reply["mode"], "notice": reply["notice"],
            "sources": [item["source"] for item in reply["sources"]], "latency_ms": usage.get("latency_ms"), "tokens": usage.get("tokens"),
            "cost_usd": usage.get("cost_usd"), "answer": reply["answer"][:600]}


def try_models(boss: Visitor, name: str) -> Iterator[dict]:
    """Ask Hydro the same question with each model that this key can use. The answer has to come from the model that was picked."""
    offered = boss.call("hydro/status", method="GET")[1].get("models", [])
    for model in (item for item in offered if item["provider"] == NAMES[name]):
        status, reply = boss.call("hydro/chat", {"message": QUESTIONS["en"], "language": "en", "model": model["id"]})
        usage = reply.get("usage") or {}
        answered_by = usage.get("model")
        yield {"model": model["id"], "mode": reply.get("mode", "ERROR"), "notice": reply.get("notice") or reply.get("error"), "answered_by": answered_by,
               "same_model": bool(answered_by) and answered_by.startswith(model["id"]), "sources": len(reply.get("sources", [])), "context": model["context"],
               "tokens": usage.get("tokens"), "latency_ms": usage.get("latency_ms"), "cached": usage.get("cached"), "answer": str(reply.get("answer"))[:600],
               "ok": status == 200 and reply["mode"] == "AI_ASSISTED" and bool(answered_by) and answered_by.startswith(model["id"]) and bool(usage.get("tokens"))}
        sleep(PAUSE.get(name, 0))


def look(boss: Visitor, scene: str) -> dict:
    """Ask the AI what the public satellite image shows. The answer may never change the case."""
    status, reply = boss.call("image-check", {"scene_id": scene})
    if status != 200:
        return {"case": scene, "ok": False, "error": str(reply.get("error") or reply.get("detail"))[:200]}
    usage = reply["usage"]
    return {"case": scene, "ok": reply["status"] == "RESEARCH_ONLY" and reply["hold"] is True and reply["changes_case"] is False, "answer": reply["text"],
            **{name: usage.get(name) for name in ("model", "latency_ms", "tokens", "cost_usd")}}


def say(name: str, title: str, row: dict) -> None:
    print(f"{'PASS' if row['ok'] else 'LOOK'}  {NAMES[name]:10}  {title:12}  {row.get('mode', row.get('error', row.get('answer')))}", flush=True)


def run_provider(name: str, key: str, steps: list[str]) -> dict:
    boss, report = Visitor("supervisor"), {"provider": NAMES[name], "cases": [], "images": [], "hydro": [], "models": [], "stopped": None}
    status, reply = boss.call("key", {"key": key})
    if status != 200:
        return {**report, "stopped": str(reply.get("error") or reply.get("detail"))[:200]}
    try:
        for row in try_models(boss, name):
            report["models"].append(row)
            say(name, row["model"].split("/")[-1], row)
        for step in steps:
            sleep(PAUSE.get(name, 0))
            if step in QUESTIONS:
                report["hydro"].append(row := ask(boss, step))
                say(name, f"Hydro {step}", row)
                continue
            report["cases"].append(row := run_case(boss, step))
            say(name, step, row)
            if any(item["category"] in LIMITS for item in row["failures"]):
                report["stopped"] = f"{row['failures'][0]['category']} at {step}"
                return report
            if step.startswith("SAT-") and name != "groq":  # Groq's model cannot read images.
                report["images"].append(row := look(boss, step))
                say(name, f"{step} image", row)
        return report
    finally:
        boss.call("key", method="DELETE")


def saved() -> list[dict]:
    return json.loads(REPORT.read_text())["providers"] if REPORT.is_file() else []


@contextmanager
def silent() -> Iterator[None]:
    """Show nothing that is typed, from the first moment to the last, and throw away what was typed outside the prompt."""
    if not sys.stdin.isatty():
        sys.exit("Run this in a Terminal window, so that the key can stay hidden.")
    place = sys.stdin.fileno()
    before = termios.tcgetattr(place)
    quiet = [*before[:3], before[3] & ~termios.ECHO & ~termios.ECHONL, *before[4:]]
    termios.tcsetattr(place, termios.TCSAFLUSH, quiet)
    try:
        yield
    finally:
        termios.tcsetattr(place, termios.TCSAFLUSH, before)


def ask_key(name: str) -> str:
    while True:
        value = getpass(f"Paste your {NAMES[name]} key (hidden), then press Enter: ").strip()
        if KEYS[name].fullmatch(value):
            return value
        other = next((NAMES[item] for item, form in KEYS.items() if form.fullmatch(value)), None)
        print(f"  That is a key from {other}. This test needs one from {NAMES[name]}." if other else
              f"  That is not a complete {NAMES[name]} key. Copy it again in full.")


def answered(row: dict) -> bool:
    return row.get("mode") == "AI_ASSISTED" and not row.get("failures")


def steps_for(earlier: dict | None, missing: bool) -> list[str]:
    """A short quota reaches both kinds of data and Hydro first."""
    every = [*list(CASES)[:2], *QUESTIONS, *list(CASES)[2:]]
    if not missing or earlier is None:
        return every
    done = {row["case"] for row in earlier["cases"] if answered(row)} | {row["language"] for row in earlier["hydro"] if answered(row)}
    return [step for step in every if step not in done]


def joined(earlier: dict | None, new: dict) -> dict:
    """Keep the earlier answers of the parts that did not run again."""
    if earlier is None:
        return new
    for part, name, order in (("cases", "case", list(CASES)), ("images", "case", list(CASES)), ("hydro", "language", list(QUESTIONS))):
        rows = {row[name]: row for row in [*earlier.get(part, []), *new.get(part, [])]}
        new[part] = sorted(rows.values(), key=lambda row: order.index(row[name]))
    return {**new, "first_started_at_utc": earlier.get("first_started_at_utc", earlier["started_at_utc"])}


def cost(values: list[float | None]) -> float | None:
    """Only a full set of reported costs gives a total."""
    return round(sum(values), 6) if values and None not in values else None


def short(report: dict) -> dict:
    """The figures for the document. No names and no keys."""
    cases = []
    for row in report["cases"]:
        if "mode" not in row:
            cases.append({"case": row["case"], "ok": False, "error": row["error"]})
            continue
        cases.append({
            **{name: row[name] for name in ("case", "data", "mode", "action", "concern", "hold", "rule_hold", "citations_ok", "ok")},
            "path": [step["block"] for step in row["path"]] + ["person"], "messages_checked": all(step["checked_message"] for step in row["path"]),
            "handoff": row["handoff"]["kind"], "handoff_ok": row["handoff"]["ok"], "failures": sorted({item["category"] for item in row["failures"]}),
            "ai_ms": sum(item["latency_ms"] for item in row["ai"]), "tokens": sum(item["tokens"] or 0 for item in row["ai"]),
            "cost_usd": cost([item["cost_usd"] for item in row["ai"]])})
    return {"provider": report["provider"], "model": next((item["model"] for row in report["cases"] for item in row.get("ai", [])), None),
            "images": [{name: row.get(name) for name in ("case", "ok", "answer", "latency_ms", "tokens", "cost_usd")} for row in report.get("images", [])],
            "started_at_utc": report["started_at_utc"], "stopped": report["stopped"], "cases": cases,
            "hydro": [{"language": row["language"], "mode": row.get("mode"), "ok": row["ok"], "latency_ms": row.get("latency_ms"), "tokens": row.get("tokens"), "cost_usd": row.get("cost_usd")}
                      for row in report["hydro"]]}


def money(value: float | None) -> str:
    return "Not reported" if value is None else f"${value:.4f}"


def receipt(found: list[dict]) -> dict:
    """How many cases each provider finished with a real AI answer. Counts only, for the Overview page."""
    return {"cases": len(CASES), "providers": [
        {"provider": item["provider"], "date": item["started_at_utc"][:10], "limited": (item["stopped"] or "").split(" ")[0] in LIMITS,
         "finished": sum(row["ok"] and row["mode"] == "AI_ASSISTED" for row in item["cases"])} for item in found]}


def write() -> None:
    found = [short(report) for report in saved()]
    PAGE.write_text(f"// Written by scripts/ai_matrix.py --write from a real run.\nconst AI_TEST_RECEIPT = {json.dumps(receipt(found), indent=2)};\n", encoding="utf-8")
    lines = []
    for item in found:
        lines += [f"### {item['provider']}", "", (f"Model `{item['model']}`, " if item["model"] else "No AI answer, ") + f"{item['started_at_utc'][:16].replace('T', ' ')} UTC."
                  + (f" Stopped early: {item['stopped']}." if item["stopped"] else ""), "",
                  "| Case | Data | Answer | Suggested step | Hold | Sources checked | Handoff tried | Result | AI time | Tokens | Cost |", "|---|---|---|---|---|---|---|---|---|---|---|"]
        for row in item["cases"]:
            lines.append(f"| {row['case']} | – | – | {row['error']} | – | – | – | Look | – | – | – |" if "error" in row else
                         f"| {row['case']} | {row['data']} | {row['mode']}{' (' + ', '.join(row['failures']) + ')' if row['failures'] else ''} | {row['action']} | "
                         f"{'Yes' if row['hold'] else 'No'} | {'Yes' if row['citations_ok'] else 'No'} | {row['handoff']} | {'Pass' if row['ok'] else 'Look'} | "
                         f"{row['ai_ms'] / 1000:.1f} s | {row['tokens']:,} | {money(row['cost_usd'])} |")
        missing = [case for case in CASES if case not in {row["case"] for row in item["cases"]}] + ([] if item["hydro"] else ["Hydro"])
        lines += ["", f"Not run: {', '.join(missing)}."] if missing else []
        if item["hydro"]:
            lines += ["", "| Hydro question in | Answer | Time | Tokens | Cost |", "|---|---|---|---|---|"]
            lines += [f"| {row['language']} | {row['mode']} | {(row['latency_ms'] or 0) / 1000:.1f} s | {row['tokens'] or 0:,} | {money(row['cost_usd'])} |" for row in item["hydro"]]
        lines.append("")
        if item["provider"] == "Groq":
            lines += ["Image questions: not tested. This Groq model cannot read images.", ""]
        if item["images"]:
            lines += ["| Image question | Answer | Time | Tokens | Cost |", "|---|---|---|---|---|"]
            lines += [f"| {row['case']} | {row['answer'] or 'No answer'} | {(row['latency_ms'] or 0) / 1000:.1f} s | {row['tokens'] or 0:,} | {money(row['cost_usd'])} |"
                      for row in item["images"]] + [""]
    text = DOC.read_text(encoding="utf-8")
    DOC.write_text(f"{text.split(START)[0]}{START}\n" + "\n".join(lines).strip() + f"\n{END}{text.split(END)[1]}", encoding="utf-8")


def follow(key: str) -> None:
    """The written walkthrough, on its own fresh copy. The report holds no key."""
    import walkthrough_test

    print("\nNow the walkthrough, step by step.\n")
    rows = walkthrough_test.run(key)
    text = json.dumps({"finished_at_utc": datetime.now(timezone.utc).isoformat(), "steps": rows}, indent=2)
    (REPORT.parent / "walkthrough.json").write_text(KEY.sub("[key removed]", text) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provider", choices=tuple(KEYS))
    parser.add_argument("--missing", action="store_true", help="run only what this provider has not answered yet")
    parser.add_argument("--write", action="store_true", help="update the document from the saved results")
    parser.add_argument("--walkthrough", action="store_true", help="then follow docs/WALKTHROUGH.md with the same key")
    options = parser.parse_args()
    if options.write:
        write()
        return
    if not (name := options.provider):
        parser.error("choose a provider")
    with silent():
        if httpx.get(f"{URL}/ready", timeout=20).status_code != 200:
            sys.exit("Start the local demo first: bash scripts/run_demo.sh")
        before = saved()
        earlier = next((item for item in before if item["provider"] == NAMES[name]), None) if options.missing else None
        steps = steps_for(earlier, options.missing)
        if not steps:
            sys.exit(f"{NAMES[name]} has answered everything.")
        print(f"HydroShield: real AI test with {NAMES[name]}\nParts: {', '.join(steps)}\n")
        key, started = ask_key(name), datetime.now(timezone.utc).isoformat()
        print(f"\nTesting. {'A free key runs slowly, to stay inside its limits.' if name in PAUSE else ''}\n")
        try:
            new = {"started_at_utc": started, **run_provider(name, key, steps)}
        except (httpx.HTTPError, RuntimeError, KeyError, ValueError) as error:
            new = {"started_at_utc": started, "provider": NAMES[name], "cases": [], "images": [], "hydro": [], "stopped": type(error).__name__}
            print(f"LOOK  {NAMES[name]}  {new['stopped']}")
        if not any(new.get(part) for part in ("cases", "images", "hydro", "models")):
            sys.exit(f"Nothing was tested and nothing was saved. {KEY.sub('[key removed]', str(new['stopped']))}")
        results = [item for item in before if item["provider"] != NAMES[name]] + [joined(earlier, new)]
        REPORT.parent.mkdir(exist_ok=True)
        REPORT.write_text(KEY.sub("[key removed]", json.dumps({"providers": results}, indent=1, ensure_ascii=False)))
        if options.walkthrough:
            follow(key)
        print(f"\nDone. Results are in runs/{REPORT.name}, without the key. You can close this window.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nStopped. No key was kept.")

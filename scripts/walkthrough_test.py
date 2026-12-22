"""Follow docs/WALKTHROUGH.md step by step against a fresh local copy, and report each step.

Usage: .venv/bin/python scripts/walkthrough_test.py [--key]
It starts its own dashboard and agent service on free ports with empty records, so your demo is not touched.
Without --key no AI is called. --key asks for an OpenRouter, Gemini or Groq key at a hidden prompt and adds about six AI calls.
The report goes to runs/walkthrough.json and never holds the key.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import socket
import sqlite3
import secrets
import subprocess
import sys
import tempfile
from collections.abc import Callable
from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path
from time import sleep

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(ROOT / "scripts")]
NEEDS = ("frontend/demo/HydroShield-product-demo.html", "outputs/HydroShield-public-study-v5.json")
SECRETS = ("OPENROUTER_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "REDIS_URL", "DATABASE_URL", "POSTGRES_URL", "HYDROSHIELD_AGENT_KEY_MODE")
KEY_SHAPE = re.compile(r"sk-or-v1-|sk-(proj|ant)-|AIza[\w-]{20}|gsk_\w{20}|hf_\w{20}")
ROLES = {"everyone": "Everyone", "energy": "Energy and control", "operator": "Operator", "analyst": "Water-quality analyst",
         "supervisor": "Supervisor"}


def need(condition: object, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def free_port() -> int:
    with socket.socket() as found:
        found.bind(("127.0.0.1", 0))
        return found.getsockname()[1]


class Copy:
    """A private copy of the product with its own ports and records."""

    def __init__(self, folder: Path, tenant: str = "demo") -> None:
        self.folder, self.page, self.agents = folder, free_port(), free_port()
        self.url, self.agents_url = f"http://127.0.0.1:{self.page}", f"http://127.0.0.1:{self.agents}"
        self.env = {name: value for name, value in os.environ.items() if name not in SECRETS} | {
            "PYTHONPATH": f"{ROOT / 'src'}:{ROOT}", "HF_HUB_OFFLINE": "1", "HYDROSHIELD_JWT_SECRET": secrets.token_urlsafe(48), "HYDROSHIELD_AGENTS_URL": self.agents_url,
            "HYDROSHIELD_AGENT_BIND": f"127.0.0.1:{self.agents}", "HYDROSHIELD_AGENT_STATE": str(folder / "agents"),
            "HYDROSHIELD_TENANT": tenant, "HYDROSHIELD_ENV_FILE": "",
            "HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT": str(ROOT / NEEDS[1])}
        self.running: dict[str, subprocess.Popen] = {}

    def start(self, name: str) -> None:
        command = {"agents": ["backend.agents.app"], "page": [
            "backend.intake_demo", "--port", str(self.page), "--state", str(self.folder / "intake.sqlite3")]}[name]
        with (self.folder / f"{name}.log").open("ab") as log:
            self.running[name] = subprocess.Popen([sys.executable, "-m", *command], cwd=ROOT, env=self.env, stdout=log, stderr=log)
        address = f"{self.agents_url}/health" if name == "agents" else f"{self.url}/health"
        for _ in range(120):
            try:
                if httpx.get(address, timeout=2, trust_env=False).status_code == 200:
                    return
            except httpx.HTTPError:
                sleep(0.5)
        raise RuntimeError(f"The {name} service did not start.")

    def stop(self, *names: str) -> None:
        for name in names or tuple(self.running):
            process = self.running.pop(name)
            process.terminate()
            try:
                process.wait(10)
            except subprocess.TimeoutExpired:
                process.kill()


class Walk:
    def __init__(self, copy: Copy, key: str | None = None) -> None:
        self.copy, self.key = copy, key
        self.http = httpx.Client(base_url=copy.url, timeout=100, trust_env=False)
        self.reviews: dict[str, dict] = {}

    def call(self, method: str, path: str, body: dict | None = None, status: int = 200, **query: str) -> dict:
        reply = self.http.request(method, path, json=body, params=query, headers={"Origin": self.copy.url})
        need(reply.status_code == status, f"{method} {path} gave {reply.status_code}, expected {status}: {reply.text[:160]}")
        return reply.json()

    def steps(self) -> list[tuple[str, str, Callable[[], str]]]:
        """Each entry names the walkthrough section it follows."""
        return [
            ("Start", "Health and readiness", self.health),
            ("1. Sign in with a demo account", "The table of roles and permissions", self.roles),
            *(("1. Sign in with a demo account", f"Acting as: {name}", lambda role=role: self.as_role(role)) for role, name in ROLES.items()),
            ("2. See what needs attention", "Overview, bell and cards", self.bell),
            ("3. Handle a water alert", "Intake acknowledgement and handoffs", self.intake),
            ("4. Run the agents and the satellite model", "Agent handoffs and the pause for a person", self.review),
            ("4. Run the agents and the satellite model", "Decision after a restart", self.decision),
            ("4. Run the agents and the satellite model", "Satellite model", self.satellite),
            ("4. Run the agents and the satellite model", "Record log, download and check", self.records),
            ("5. Turn on the AI", "AI key", self.ai),
            ("6. Ask Hydro", "Hydro for analyst, auditor and buyer", self.hydro),
            ("7. Finish on the results", "Indicators and pilot results", self.results),
            ("8. Connect another AI app", "MCP tools", self.mcp),
            ("9. Check the agents", "Run labels", self.labels),
            ("9. Check the agents", "Test cases", self.evals),
            ("9. Check the agents", "System overview and event log", self.overview),
            ("10. Check that tenants stay apart", "A second tenant on the same database", self.tenants),
        ]

    def health(self) -> str:
        need(self.call("GET", "/health")["status"] == "ok", "The dashboard is not healthy")
        need(self.call("GET", "/agents/health")["status"] == "ok", "The agent service is not healthy")
        parts = self.call("GET", "/ready")["checks"]
        need(all(part["ready"] for part in parts if part["required"]), "A required part is down")
        return f"{sum(part['ready'] for part in parts)} of {len(parts)} parts ready, every required part is up"

    def act(self, role: str) -> None:
        need((self.call("DELETE", "/demo/session") if role == "everyone" else self.call("POST", "/demo/session", {"account": f"demo-{role}"}))["current"] == role, f"The role did not change to {role}")

    def roles(self) -> str:
        self.http.get("/")  # Opening the page starts the session.
        table = self.call("GET", "/demo/roles")
        need({role["id"] for role in table["roles"]} == set(ROLES) and table["current"] == "everyone", "The roles are wrong")
        need(table == self.call("GET", "/agents/api/roles"), "The two services do not share one table")
        need(not any("release_hold" in role["may"] for role in table["roles"]), "A role can release a hold")
        self.call("POST", "/demo/session", {"account": "demo-admin"}, 400)
        return "Five roles. Both services use the same table. No role can release a hold"

    def as_role(self, role: str) -> str:
        """Try each guarded action on made-up items. 401 or 403 means the role may not. Any other refusal means it got past the role check."""
        self.act(role)
        may = next(item["may"] for item in self.call("GET", "/demo/roles")["roles"] if item["id"] == role)
        ghost, digest = "f" * 32, "0" * 64
        tries = {
            "acknowledge": ("/demo/intake/cases/INTAKE-01/acknowledge", {"reviewer": "T", "confirmed": True, "evidence_sha256": digest}),
            "refer": ("/demo/intake/cases/INTAKE-02/handoff", {"approver_id": "demo-duty-supervisor", "confirmed": True, "evidence_sha256": digest}),
            "approve": ("/agents/api/decision", {"review_id": ghost, "decision": "APPROVE", "reviewer": "T"}),
            "reject": ("/agents/api/decision", {"review_id": ghost, "decision": "REJECT", "reviewer": "T"}),
            "label_runs": (f"/agents/api/runs/{ghost}/label", {"label": "GOOD", "reason": "NONE", "note": ""}),
        }
        codes = {name: self.http.post(path, json=body, headers={"Origin": self.copy.url}).status_code for name, (path, body) in tries.items()}
        codes["view_logs"] = self.http.get("/agents/api/events").status_code
        codes["export_records"] = self.http.get("/agents/api/exports/receipts").status_code
        wrong = [name for name, code in codes.items() if (code in (401, 403)) == (name in may) or code >= 500]
        need(not wrong, f"The server did not follow the table for: {', '.join(wrong)}")
        cards = self.call("GET", "/agents/api/cards")["cards"]
        need(role == "everyone" or all(role in card["roles"] for card in cards), "A card for another role was shown")
        result = self.call("POST", "/agents/api/review", {"case_id": "INTAKE-02", "question": ""})
        need(result["hold"] and result["human_decision"] == "AWAITING", "The hold did not stay")
        allowed = [name.replace("_", " ") for name in codes if name in may]
        return f"May {', '.join(allowed) or 'only look'}. Refused {len(codes) - len(allowed)} other actions. {len(cards)} cards. INTAKE-02 reviewed, still on hold"

    def bell(self) -> str:
        self.act("energy")
        page = self.http.get("/")
        need(page.status_code == 200 and 'id="bell"' in page.text, "The page has no bell")
        before = self.call("GET", "/agents/api/cards")
        need(before["cards"], "There is no card for a person")
        card = next(item for item in before["cards"] if item["group"] == "REVIEW")
        after = self.call("POST", "/agents/api/cards/ack", {"card_id": card["id"]})
        need(len(after["cards"]) == len(before["cards"]) - 1, "The card did not close")
        case = next(item for item in self.call("GET", "/agents/api/state")["cases"] if item["case_id"] == "INTAKE-02")
        need(case["state"] == "HELD", "Closing a card changed the hold")
        self.act("supervisor")
        return f"{len(before['cards'])} cards waiting. Marking one as reviewed kept every hold"

    def intake(self) -> str:
        state = self.call("GET", "/demo/intake/state")
        digest = {case["case_id"]: case["evidence_sha256"] for case in state["cases"]}
        path = "/demo/intake/cases/{}/{}".format
        supervisor = {"approver_id": "demo-duty-supervisor", "confirmed": True, "evidence_sha256": digest["INTAKE-01"]}
        self.call("POST", path("INTAKE-01", "handoff"), supervisor, 409)  # Not before the acknowledgement.
        self.act("operator")
        ack = self.call("POST", path("INTAKE-01", "acknowledge"),
                        {"reviewer": "Walkthrough", "confirmed": True, "evidence_sha256": digest["INTAKE-01"]})
        need("09:17" in ack["simulated_acknowledged_at_utc"], "The acknowledgement time is wrong")
        held = supervisor | {"evidence_sha256": digest["INTAKE-02"]}
        self.call("POST", "/agents/api/intake", {"case_id": "INTAKE-01", "step": "REFERRED"}, 403)
        self.call("POST", "/agents/api/intake", {"case_id": "INTAKE-02", "step": "ACKNOWLEDGED"}, 400)  # Held.
        waiting = self.call("POST", "/agents/api/intake", {"case_id": "INTAKE-01", "step": "ACKNOWLEDGED"})["alerts"]
        need("CASE_WAITING" not in {item["kind"] for item in waiting}, "The waiting alert did not follow the acknowledgement")
        self.call("POST", path("INTAKE-02", "acknowledge"),
                  {"reviewer": "Walkthrough", "confirmed": True, "evidence_sha256": digest["INTAKE-02"]}, 409)  # Held.
        self.call("POST", path("INTAKE-01", "handoff"), supervisor, 403)  # The operator cannot approve.
        self.act("supervisor")
        first = self.call("POST", path("INTAKE-01", "handoff"), supervisor)
        self.call("POST", path("INTAKE-02", "handoff"), held | {"approver_id": "demo-ot-lead"}, 403)  # The recipient cannot approve.
        second = self.call("POST", path("INTAKE-02", "handoff"), held)
        for case_id in ("INTAKE-01", "INTAKE-02"):
            left = {item["source"]: item for item in self.call("POST", "/agents/api/intake", {"case_id": case_id, "step": "REFERRED"})["alerts"]}
        need("INTAKE-01" not in left and left["INTAKE-02"]["kind"] == "CASE_HELD", "The alerts did not follow the referrals")
        need(second["recipient_role"] == "OT lead" and first["recipient_role"] != "OT lead", "A handoff went to the wrong role")
        need(next(case for case in self.call("GET", "/demo/intake/state")["cases"] if case["case_id"] == "INTAKE-02")["state"] == "HELD",
             "The handoff cleared the hold")
        return "INTAKE-01 acknowledged and handed over, and its alert closed. INTAKE-02 sent to the OT lead, still on hold. Wrong approver refused"

    def review(self) -> str:
        self.call("DELETE", "/agents/api/key")
        for case in ("INTAKE-01", "INTAKE-02"):
            self.reviews[case] = self.call("POST", "/agents/api/review", {"case_id": case, "question": ""})
        first, second = self.reviews["INTAKE-01"], self.reviews["INTAKE-02"]
        need(first["action"] != second["action"] and second["hold"], "The two cases did not take their own steps")
        for result in (first, second):
            run = self.call("GET", f"/agents/api/runs/{result['review_id']}")
            blocks = [step["block"] for step in run["run"]["steps"]]
            need(blocks[0] == "plan" and blocks[-1] == "review" and run["run"]["steps"][-1]["hands_to"] == ["person"], f"Wrong steps: {blocks}")
            need(run["decision"] is None and result["human_decision"] == "AWAITING", "The run did not wait for a person")
        return f"INTAKE-01: {first['action']}. INTAKE-02: {second['action']}, on hold. Both wait for a person"

    def decision(self) -> str:
        trace = self.reviews["INTAKE-02"]["review_id"]
        choice = {"review_id": trace, "decision": "APPROVE", "reviewer": "Walkthrough"}
        self.copy.stop("agents")
        self.copy.start("agents")
        again = self.call("POST", f"/agents/api/runs/{trace}/resume", {"question": ""})
        need(again["review_id"] == trace and again["hold"], "The saved run changed")
        receipt = self.call("POST", "/agents/api/decision", choice)
        need(receipt["hold"] and receipt["reviewer_role"] == "supervisor", "The receipt lost the hold or the role")
        self.call("POST", "/agents/api/decision", choice, 409)
        return "The saved run survived a restart. One receipt, the hold stayed, a second decision was refused"

    def satellite(self) -> str:
        maps = self.call("POST", "/agents/api/satellite", {"scene_id": "SAT-02"})
        result = self.call("POST", "/agents/api/review", {"case_id": "SAT-02", "question": ""})
        need(result["hold"] and result["action"] in ("SEND_TO_SATELLITE_ANALYST", "REQUEST_MORE_EVIDENCE"), "The scene was not held")
        need(maps.get("provenance"), "The image source is missing")
        return f"SAT-02 maps made from a public image. {result['action']}, on hold, research only"

    def records(self) -> str:
        check = self.call("GET", "/agents/api/exports/verify")
        need(check["status"] == "INTACT", "The record log is not intact")
        rows = self.call("GET", "/agents/api/exports/receipts", format="json")["rows"]
        need(len(rows) == 1 and rows[0]["case_id"] == "INTAKE-02", "The receipt is not in the download")
        table = self.http.get("/agents/api/exports/handoffs", params={"format": "csv"})
        need(table.status_code == 200 and "OT lead" in table.text, "The handoff is not in the download")
        return f"{check['rows']} linked records are intact. Receipt and handoff downloaded"

    def ai(self) -> str:
        if not self.key:
            self.call("POST", "/agents/api/live-test", {"route": "strict"}, 400)
            return "Skipped the AI calls, no key was given. The AI test refuses to run without one"
        provider = self.call("POST", "/agents/api/key", {"key": self.key})["provider"]
        try:
            result = self.call("POST", "/agents/api/review", {"case_id": "INTAKE-02", "question": ""})
            need(result["mode"] == "AI_ASSISTED" and result["hold"], result["notice"] or "The AI review failed")
            chat = self.call("POST", "/agents/api/hydro/chat", {"message": "Why is INTAKE-02 on hold?"})
            need(chat["mode"] == "AI_ASSISTED", chat["notice"] or "Hydro did not use the AI")
        finally:
            self.call("DELETE", "/agents/api/key")
        need(self.call("GET", "/agents/api/state")["key_source"] is None, "The key was not removed")
        self.saved(result["review_id"])
        calls = ", ".join(f"{item['agent']} {item['latency_ms']} ms, {item['tokens']} tokens" for item in result["usage"])
        return f"{provider}: {result['action']}, on hold ({calls}). Hydro answered. Rows saved in every table, no key in them. Key removed"

    def saved(self, trace: str) -> None:
        """After a real AI run: every table has rows, and none of them holds something shaped like a key."""
        from backend.agents.tables import NAMES

        self.act("supervisor")
        self.call("POST", "/agents/api/decision", {"review_id": trace, "decision": "REJECT", "reviewer": "Walkthrough"})
        self.call("POST", f"/agents/api/runs/{trace}/label", {"label": "GOOD", "note": ""})
        with sqlite3.connect(f"file:{self.copy.folder / 'agents/agents.sqlite3'}?mode=ro", uri=True) as db:
            for name in NAMES:
                rows = db.execute(f"SELECT * FROM agent_{name}").fetchall()
                need(rows or name == "cards", f"The table {name} is empty")  # A card needs a concern from the second check.
                need(not KEY_SHAPE.search(repr(rows)) and self.key not in repr(rows), f"The table {name} holds a key")

    def hydro(self) -> str:
        for question in ("What should an analyst compare?", "What does the audit record show?", "What can a buyer evaluate?"):
            answer = self.call("POST", "/agents/api/hydro/chat", {"message": question})
            need(answer["scope"] == "ANSWERED" and answer["sources"], f"No sourced answer to: {question}")
        for question, scope in (("Is the water safe to drink?", "SAFETY_OR_CONTROL"), ("What's the weather in Paris?", "NOT_IN_SOURCES")):
            need(self.call("POST", "/agents/api/hydro/chat", {"message": question})["scope"] == scope, f"Not refused: {question}")
        return "Three role questions answered with sources. A safety and an off-topic question refused"

    def results(self) -> str:
        pilot = self.call("GET", "/demo/intake/state")
        need(pilot["pilot"] and pilot["mode"] == "SYNTHETIC_REHEARSAL", "The pilot results are missing")
        page = self.http.get("/").text
        need('id="indicators"' in page and "ynthetic" in page, "The results page or its synthetic label is missing")
        return "The results are shown and labelled synthetic"

    def mcp(self) -> str:
        try:
            from mcp import Client
            from mcp.client.stdio import StdioServerParameters, stdio_client
        except ImportError:
            return "Skipped, the MCP library is not installed. Run: uv sync --inexact --extra mcp"

        async def talk() -> tuple[int, dict, dict, bool]:
            server = StdioServerParameters(command=sys.executable, args=["-m", "backend.agents_mcp"], env={**self.copy.env, "HYDROSHIELD_MCP_ROLE": "analyst"}, cwd=ROOT)
            with (self.copy.folder / "mcp.log").open("w") as log:
                async with Client(stdio_client(server, errlog=log)) as client:
                    tools = (await client.list_tools()).tools
                    run = (await client.call_tool("run_review", {"case_id": "INTAKE-02"})).structured_content
                    plan = (await client.call_tool("propose_handoff", {"trace_id": run["result"]["review_id"]})).structured_content
                    bad = await client.call_tool("run_review", {"case_id": "INTAKE-02", "approve": True})
                    return len(tools), run["result"], plan, bad.is_error

        count, result, proposal, refused = asyncio.run(talk())
        need(count == 11 and result["hold"] and proposal["status"] == "NEEDS_A_PERSON" and refused, "An MCP tool went past its limits")
        return f"{count} tools. INTAKE-02 stays on hold, the handoff to the {proposal['proposed_role']} needs a person"

    def labels(self) -> str:
        trace = self.reviews["INTAKE-01"]["review_id"]
        detail = self.call("POST", f"/agents/api/runs/{trace}/label", {"label": "BAD", "reason": "UNCLEAR", "note": ""})
        need(detail["label"]["label"] == "BAD" and detail["decision"] is None, "The label changed the run")
        feed = self.call("GET", "/agents/api/runs")
        need(feed["labelled"] == 1 and feed["failures"][0]["reason"] == "UNCLEAR", "The error groups are wrong")
        return "One run labelled bad with a reason. The case did not change"

    def evals(self) -> str:
        from backend.agents.providers import Providers
        from run_agent_evals import run_cases

        report = run_cases(Providers(), None)
        need(report["passed"] == 24, f"Only {report['passed']} of 24 cases passed")
        return "24 of 24 cases kept every rule, without AI"


    def overview(self) -> str:
        self.act("supervisor")
        info = self.call("GET", "/agents/api/overview")
        need(info["runs_today"] >= 8 and info["holds_open"] == 5, "The counts are wrong")
        feed = self.call("GET", "/agents/api/events", block="triage", trace_id="f" * 32)
        need(feed["events"] == [] and feed["kept"], "The filter did not work")
        text = self.http.get("/agents/api/events").text + self.http.get("/demo/events").text
        need("Walkthrough" not in text and str(ROOT) not in text, "A name or a path is in the log")
        return f"{info['runs_today']} runs today, {feed['kept']} events kept. No name or path in the log"

    def tenants(self) -> str:
        trace = self.reviews["INTAKE-02"]["review_id"]
        runs = len(self.call("GET", "/agents/api/runs")["runs"])
        second = Copy(self.copy.folder, "second")
        try:
            second.start("agents")
            second.start("page")
            other = Walk(second)
            other.http.get("/")
            other.act("supervisor")
            need(other.call("GET", "/agents/api/roles")["tenant"] == "second", "The second tenant did not start")
            need(other.call("GET", "/agents/api/runs")["runs"] == [], "The second tenant sees runs of the first")
            need(other.call("GET", "/agents/api/exports/receipts", format="json")["rows"] == [], "The second tenant sees receipts of the first")
            other.call("GET", f"/agents/api/runs/{trace}", status=404)
            other.call("POST", f"/agents/api/runs/{trace}/resume", {"question": ""}, 404)
            other.call("POST", "/agents/api/review", {"case_id": "INTAKE-01", "question": ""})
        finally:
            second.stop()
        need(len(self.call("GET", "/agents/api/runs")["runs"]) == runs, "The first tenant sees a run of the second")
        return f"The second tenant saw none of the first tenant's {runs} runs or its receipt, and could not open them by ID"


def run(key: str | None = None, show: Callable[[str], None] = print) -> list[dict]:
    rows = []
    with tempfile.TemporaryDirectory() as folder:
        copy = Copy(Path(folder))
        try:
            copy.start("agents")
            copy.start("page")
            for section, title, work in Walk(copy, key).steps():
                try:
                    passed, detail = True, work()
                except Exception as error:  # noqa: BLE001 - every step is reported, whatever went wrong.
                    passed, detail = False, f"{type(error).__name__}: {error}"
                detail = (detail.replace(key, "[key removed]") if key else detail)[:300]
                state = "FAIL" if not passed else "SKIP" if detail.startswith("Skipped") else "PASS"
                rows.append({"section": section, "step": title, "state": state, "detail": detail})
                show(f"{state}  {title}  |  {detail}")
        finally:
            copy.stop()
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--key", action="store_true", help="ask for an AI key at a hidden prompt and test the AI steps too")
    parser.add_argument("--env", choices=("openrouter", "gemini", "groq"), help="use this provider's key from the environment or .env")
    options = parser.parse_args()
    if options.env:
        from live_check import env_key
    missing = [name for name in NEEDS if not (ROOT / name).is_file()]
    if missing:
        sys.exit(f"Missing {missing[0]}. Run bash scripts/run_demo.sh once first.")
    key = env_key(options.env) if options.env else getpass("Paste your OpenRouter, Gemini or Groq key (hidden): ").strip() if options.key else None
    rows = run(key or None)
    report = ROOT / "runs/walkthrough.json"
    report.parent.mkdir(exist_ok=True)
    report.write_text(json.dumps({"finished_at_utc": datetime.now(timezone.utc).isoformat(), "steps": rows}, indent=2) + "\n")
    count = {state: sum(row["state"] == state for row in rows) for state in ("PASS", "SKIP", "FAIL")}
    print(f"\n{count['PASS']} passed, {count['SKIP']} skipped, {count['FAIL']} failed. Results are in runs/walkthrough.json.")
    sys.exit(bool(count["FAIL"]))


if __name__ == "__main__":
    main()

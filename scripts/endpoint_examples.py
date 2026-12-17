"""Write the agent conversation section of docs/ENDPOINTS.md from the running service and its Pydantic models.

Run it after a change: python scripts/endpoint_examples.py. `--check` changes nothing and fails if the document is out of date.
"""

from __future__ import annotations

import json
import logging
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

import httpx  # noqa: E402

from backend.agents.app import create_app  # noqa: E402
from backend.agents.contracts import CONTRACTS, checked  # noqa: E402

DOC = ROOT / "docs/ENDPOINTS.md"
START, END = "<!-- examples:start -->", "<!-- examples:end -->"
BASE = "http://127.0.0.1:8765"
ORIGIN = {"Origin": "http://localhost"}


def steady(text: str) -> str:
    """Run numbers, hashes and times differ on each run, so the document shows fixed stand-ins."""
    text = re.sub(r"\b[0-9a-f]{64}\b", "0" * 64, text)
    text = re.sub(r"\b[0-9a-f]{32}\b", "1" * 32, text)
    text = re.sub(r"\b[0-9a-f]{16}\b", "2" * 16, text)
    text = re.sub(r"((?:Forwarded to [^.\"]*|flagged|Acknowledged|Decided) at )\d\d:\d\d", r"\g<1>14:00", text)
    return re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+\+00:00", "2026-12-17T14:00:00.000000+00:00", text)


def block(value: object, language: str = "json") -> str:
    text = value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False)
    return f"```{language}\n{text}\n```"


def table(name: str) -> str:
    schema = CONTRACTS[name][0].model_json_schema()
    needed = schema.get("required", [])
    return ", ".join(f"`{field}`{'' if field in needed else ' (optional)'}" for field in schema["properties"])


def examples() -> str:
    logging.disable(logging.CRITICAL)
    down = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(503)))
    client = create_app(state_dir=Path(tempfile.mkdtemp()), vision=down).test_client()

    def send(path: str, body: dict) -> dict:
        return client.post(path, json=body, headers=ORIGIN).json

    client.post("/api/session", json={"account": "demo-analyst"}, headers=ORIGIN)
    start = {"case_id": "FLOOD-01", "question": "", "engine": "langgraph"}
    result = checked(CONTRACTS["review"][0], send("/api/review", start))
    run = result["review_id"]
    choice = {"review_id": run, "decision": "APPROVE", "reviewer": "Demo"}
    refused = send("/api/decision", choice)
    client.post("/api/session", json={"account": "demo-supervisor"}, headers=ORIGIN)
    receipt = checked(CONTRACTS["receipt"][0], send("/api/decision", choice))
    client.post("/api/session", json={"account": "demo-operator"}, headers=ORIGIN)
    gap = {"review_id": send("/api/review", {"case_id": "INTAKE-02"})["review_id"], "action": "FLAG_GAP", "gap": "READING", "reviewer": "Demo"}
    noted = checked(CONTRACTS["duty-reply"][0], send("/api/duty", gap))
    feed = client.get("/api/case-events?case_id=FLOOD-01").json
    talk = client.get(f"/api/runs/{run}/conversation").json
    card = client.get("/agents/challenger/instructions").json
    shown = {**talk, "messages": talk["messages"][:2]}
    short = {name: result[name] for name in ("review_id", "case_id", "mode", "action", "action_text", "cited", "hold", "human_decision")}

    def part(title: str, about: str, path: str, request: tuple[str, object] | None, reply: tuple[str, object], note: str = "", sign_in: str = "") -> str:
        curl = f"curl {BASE}{path}" if request is None else (
            f"curl {sign_in}-H 'Content-Type: application/json' -H 'Origin: {BASE}' \\\n  -d '{json.dumps(request[1])}' {BASE}{path}")
        lines = [f"#### {title}", about, block(curl, "bash")]
        if request:
            lines += [f"Request, schema `{request[0]}`: {table(request[0])}.", block(request[1])]
        lines += [f"Response, schema `{reply[0]}`: {table(reply[0])}.", *([note] if note else []), block(reply[1])]
        return "\n\n".join(lines)

    parts = [
        part("`POST /agents/api/review`", "Start a run. `engine` is `langgraph` (the default) or `adk`.", "/agents/api/review",
             ("review-request", start), ("review", short), "The example shows the main fields only."),
        part("`GET /agents/api/case-events`", "What happened to a case, oldest first. `since` is the `cursor` of your last answer.",
             "'/agents/api/case-events?case_id=FLOOD-01&since=0'".replace("'", ""), None,
             ("case-event-feed", {**feed, "events": [feed["events"][0], next(item for item in feed["events"] if item["kind"] == "waiting_for_decision")]}),
             f"This run has {len(feed['events'])} events: {', '.join(item['kind'] for item in feed['events'])}. The example shows two."),
        part("`GET /agents/api/runs/{run_id}/conversation`", "Every typed message of a run, with who sent it, what it asks, and which message it answers.",
             f"/agents/api/runs/{run}/conversation", None, ("conversation", shown), f"This run has {len(talk['messages'])} messages. The example shows two."),
        part("`POST /agents/api/decision`", "A supervisor approves or rejects. The hold stays.", "/agents/api/decision", ("decision-request", choice),
             ("receipt", receipt), sign_in="-b cookies.txt ") + "\n\nAny other role gets status 403, and the attempt shows up in the conversation:\n\n" + block(refused),
        part("`POST /agents/api/duty`", "The operator acknowledges a case that meets its rule (`ACKNOWLEDGE`) or flags a gap. The decision and the hold stay open. "
             "A supervisor who flags a gap also rejects the suggested step, and gets a receipt. Forwarding is `APPROVE` in the decision above.",
             "/agents/api/duty", ("duty-request", gap), ("duty-reply", noted), sign_in="-b cookies.txt "),
        part("`GET /agents/api/duty/{case_id}`", "One case in three steps: the reading, the rule and the human decision. Reading it starts nothing.",
             "/agents/api/duty/WATER-01", None, ("case-now", client.get("/api/duty/WATER-01").json), "`run_id` is empty until somebody starts a review."),
        part("`GET /agents/{name}/instructions`", "The instructions of one agent, read from the running code.", "/agents/challenger/instructions", None,
             ("agent-instructions", card)),
    ]
    head = ("These examples come from the running service and its Pydantic models. A test fails if they are out of date. Run numbers, hashes and times are "
            "stand-ins. The decision needs a signed-in supervisor. Sign in on the page, or save the cookie from `POST /demo/session`. Each schema is at "
            "`/agents/api/contracts/{schema}`.")
    return steady("\n\n".join([START, head, *parts, END])).replace(f"{BASE}/agents/api/case-events?case_id=FLOOD-01&since=0",
                                                                  f"'{BASE}/agents/api/case-events?case_id=FLOOD-01&since=0'")


def main() -> int:
    text = DOC.read_text(encoding="utf-8")
    new = text[:text.index(START)] + examples() + text[text.index(END) + len(END):]
    if "--check" in sys.argv:
        print("The examples are up to date." if new == text else "Run: python scripts/endpoint_examples.py")
        return int(new != text)
    DOC.write_text(new, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

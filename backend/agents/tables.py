"""Plain SQL tables for runs and everything a run leaves behind, filled from the record log in the same change.

The hash-chained log in `store.py` stays the evidence. These tables hold the same facts in columns, so pages, exports and
reports can query them. Every row names its tenant and time, and points to its log row. Nothing here is ever changed.
Run `python -m backend.agents.tables` to bring the database up to date before a deploy. It uses DATABASE_URL_UNPOOLED, the direct
address that Neon adds beside the pooled DATABASE_URL, when that is set. The service also does this at its first start.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timezone

Run = Callable[..., object]

OWNED = "tenant_id TEXT NOT NULL, scope TEXT NOT NULL, created_at TEXT NOT NULL, record_seq BIGINT NOT NULL"
FIRST = f"""
runs (trace_id TEXT PRIMARY KEY, {OWNED}, case_id TEXT NOT NULL, role TEXT, data_class TEXT NOT NULL, provider TEXT, model TEXT,
  effort TEXT NOT NULL, mode TEXT NOT NULL, action TEXT NOT NULL, concern TEXT, hold BOOLEAN NOT NULL, question_asked BOOLEAN NOT NULL,
  claims_kept INTEGER NOT NULL, claims_dropped INTEGER NOT NULL, tokens INTEGER NOT NULL, token_cap INTEGER NOT NULL,
  started_at TEXT NOT NULL, finished_at TEXT NOT NULL, evidence_sha256 TEXT NOT NULL, result_sha256 TEXT NOT NULL)
run_steps (trace_id TEXT NOT NULL, position INTEGER NOT NULL, {OWNED}, block TEXT NOT NULL, outcome TEXT NOT NULL,
  latency_ms INTEGER NOT NULL, tools TEXT NOT NULL, PRIMARY KEY (trace_id, position))
model_calls (trace_id TEXT NOT NULL, position INTEGER NOT NULL, {OWNED}, agent TEXT NOT NULL, provider TEXT, model TEXT,
  latency_ms INTEGER NOT NULL, tokens INTEGER, cached BOOLEAN NOT NULL, error_category TEXT, provider_status INTEGER,
  PRIMARY KEY (trace_id, position))
citations (trace_id TEXT NOT NULL, position INTEGER NOT NULL, {OWNED}, source_id TEXT NOT NULL, kind TEXT NOT NULL,
  source TEXT NOT NULL, PRIMARY KEY (trace_id, position))
handoffs (trace_id TEXT NOT NULL, position INTEGER NOT NULL, {OWNED}, from_step TEXT NOT NULL, to_step TEXT NOT NULL,
  payload_sha256 TEXT, accepted BOOLEAN NOT NULL, hold BOOLEAN, PRIMARY KEY (trace_id, position))
holds (trace_id TEXT NOT NULL, position INTEGER NOT NULL, {OWNED}, case_id TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('SET', 'KEPT')), set_by TEXT NOT NULL, reason TEXT, evidence_sha256 TEXT NOT NULL,
  PRIMARY KEY (trace_id, position))
decisions (trace_id TEXT PRIMARY KEY, {OWNED}, case_id TEXT NOT NULL, decision TEXT NOT NULL, reviewer_role TEXT,
  reviewer TEXT NOT NULL, decided_at TEXT NOT NULL)
receipts (trace_id TEXT PRIMARY KEY, {OWNED}, case_id TEXT NOT NULL, record_sha256 TEXT NOT NULL, evidence_sha256 TEXT NOT NULL,
  previous_row_sha256 TEXT NOT NULL, row_sha256 TEXT NOT NULL)
cards (scope_key TEXT PRIMARY KEY, {OWNED}, card_id TEXT NOT NULL, kind TEXT NOT NULL, case_id TEXT, trace_id TEXT, hold BOOLEAN NOT NULL)
labels (trace_id TEXT NOT NULL, position BIGINT NOT NULL, {OWNED}, case_id TEXT NOT NULL, label TEXT NOT NULL, reason TEXT, note TEXT NOT NULL,
  PRIMARY KEY (trace_id, position))
"""
NAMES = ("runs", "run_steps", "model_calls", "citations", "handoffs", "holds", "decisions", "receipts", "cards", "labels")


SECOND = f"""
case_events (event_key TEXT PRIMARY KEY, trace_id TEXT NOT NULL, {OWNED}, case_id TEXT NOT NULL, kind TEXT NOT NULL, from_step TEXT NOT NULL,
  to_role TEXT, hold BOOLEAN, bell_group TEXT, payload_sha256 TEXT NOT NULL)
"""
ADDED = {1: NAMES, 2: ("case_events",)}  # The tables of each version.


def _tables(text: str, names: tuple[str, ...]) -> list[str]:
    """Table names start with agent_, beside the log and the saved steps."""
    parts, current = [], ""
    for line in text.strip().splitlines():
        if not line.startswith(" ") and current:
            parts.append(current)
            current = ""
        current += f"{line}\n"
    return [f"CREATE TABLE IF NOT EXISTS agent_{part}" for part in (*parts, current)] + [
        f"CREATE INDEX IF NOT EXISTS agent_{name}_by_owner ON agent_{name} (tenant_id, created_at)" for name in names]


MIGRATIONS = [_tables(FIRST, NAMES), _tables(SECOND, ADDED[2])]  # Add a list for each later version. Never edit one that a database already has.


def migrate(run: Run, protect: Callable[[Run, str], None]) -> int:
    """Apply the versions that this database does not have yet, then fill new tables from the log. Return the version."""
    run("CREATE TABLE IF NOT EXISTS agent_schema (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
    have = run("SELECT COALESCE(MAX(version), 0) FROM agent_schema").fetchone()[0]
    for version, statements in enumerate(MIGRATIONS[have:], have + 1):
        for statement in statements:
            run(statement)
        run("INSERT INTO agent_schema (version, applied_at) VALUES (?, ?)", (version, datetime.now(timezone.utc).isoformat()))
        for name in ADDED[version]:
            protect(run, f"agent_{name}")
    if not have:  # All tables are new. A later version has nothing to fill, because older logs have no rows for it.
        for row in run("SELECT seq, kind, recorded_at_utc, scope, body, previous_sha256, row_sha256 FROM agent_records ORDER BY seq").fetchall():
            seq, kind, at, scope, body, previous, digest = row
            write(run, kind, json.loads(body), scope, at, seq, previous, digest)
    return max(have, len(MIGRATIONS))


def write(run: Run, kind: str, body: dict, scope: str, at: str, seq: int, previous: str, digest: str) -> None:
    """Put one log row into its tables. Kinds without a table, such as plans and alerts, stay in the log only."""
    if kind not in WRITERS:
        return
    tenant = body.get("tenant") or (scope.partition(":")[0] if ":" in scope else "demo")
    owned = {"tenant_id": tenant, "scope": scope, "created_at": at, "record_seq": seq}

    def add(table: str, **values: object) -> None:
        values = {**owned, **values}
        run(f"INSERT INTO agent_{table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))}) ON CONFLICT DO NOTHING", tuple(values.values()))
    WRITERS[kind](add, body, {"previous_row_sha256": previous, "row_sha256": digest, "seq": seq, "scope": scope})


def _run(add: Callable, body: dict, _: dict) -> None:
    trace_id, calls = body["trace_id"], _calls(body["steps"])
    last = next((call for call in reversed(calls) if call["model"]), {})
    same = ("trace_id", "case_id", "data_class", "effort", "mode", "action", "concern", "hold", "question_asked", "claims_kept",
            "claims_dropped", "tokens", "token_cap", "started_at", "finished_at", "evidence_sha256", "result_sha256")
    add("runs", **{name: body[name] for name in same}, role=body.get("role"), provider=last.get("provider"), model=last.get("model"))
    handed, held = 0, 0
    for number, step in enumerate(body["steps"], 1):
        add("run_steps", trace_id=trace_id, position=number, block=step["block"], outcome=step["outcome"],
            latency_ms=step["latency_ms"], tools=",".join(step.get("tools", [])))
        for target in step["hands_to"]:
            handed += 1
            add("handoffs", trace_id=trace_id, position=handed, from_step=step["block"], to_step=target,
                payload_sha256=step.get("payload_sha256"), accepted=True, hold=step.get("hold"))
        if step.get("hold") and not held:
            held = 1
            add("holds", trace_id=trace_id, position=1, case_id=body["case_id"], state="SET", set_by=step["block"],
                reason=body["concern"] if step["block"] == "challenger" else None, evidence_sha256=body["evidence_sha256"])
    if body["hold"] and not held:  # Runs from before each step recorded its hold.
        add("holds", trace_id=trace_id, position=1, case_id=body["case_id"], state="SET", set_by="review", reason=None,
            evidence_sha256=body["evidence_sha256"])
    for number, call in enumerate(calls, 1):
        add("model_calls", trace_id=trace_id, position=number, **call)
    for number, source in enumerate(body["sources"], 1):
        add("citations", trace_id=trace_id, position=number, source_id=source["id"], kind=source["kind"], source=source["source"])


def _calls(steps: list[dict]) -> list[dict]:
    """Each AI call of a run. Older runs kept one total for each agent."""
    found = []
    for step in steps:
        if step.get("calls"):
            found += [{"agent": step["block"], "cached": False, "error_category": None, "provider_status": None, **call} for call in step["calls"]]
        elif step.get("model") or step.get("failure"):
            failure = step.get("failure") or {}
            found.append({"agent": step["block"], "provider": step.get("provider"), "model": step.get("model"), "tokens": step.get("tokens"),
                          "latency_ms": step["latency_ms"], "cached": step.get("cached", False),
                          "error_category": failure.get("category"), "provider_status": failure.get("provider_status")})
    return found


def _receipt(add: Callable, body: dict, row: dict) -> None:
    trace_id = body["review_id"]
    add("decisions", trace_id=trace_id, case_id=body["case_id"], decision=body["decision"], reviewer_role=body.get("reviewer_role"),
        reviewer=body["reviewer"], decided_at=body["recorded_at_utc"])
    add("receipts", trace_id=trace_id, case_id=body["case_id"], record_sha256=body["record_sha256"],
        evidence_sha256=body["evidence_sha256"], previous_row_sha256=row["previous_row_sha256"], row_sha256=row["row_sha256"])
    if body["hold"]:  # A decision keeps a hold. Only new evidence, in a new run, can give a case without one.
        add("holds", trace_id=trace_id, position=2, case_id=body["case_id"], state="KEPT", set_by="person", reason=body["decision"],
            evidence_sha256=body["evidence_sha256"])


def _handoff(add: Callable, body: dict, _: dict) -> None:
    add("handoffs", trace_id=body["review_id"], position=1000, from_step="person", to_step=body["handoff_to"],
        payload_sha256=body["receipt_sha256"], accepted=True, hold=body["hold"])


def _card(add: Callable, body: dict, row: dict) -> None:
    add("cards", scope_key=f"{row['scope']}/{body['id']}", card_id=body["id"], kind=body["kind"], case_id=body["case_id"],
        trace_id=body["review_id"], hold=body["hold"])


def _label(add: Callable, body: dict, row: dict) -> None:
    add("labels", trace_id=body["trace_id"], position=row["seq"], case_id=body["case_id"], label=body["label"], reason=body.get("reason"),
        note=body.get("note", ""))


def _event(add: Callable, body: dict, row: dict) -> None:
    add("case_events", event_key=f"{row['scope']}/{body['id']}", trace_id=body["run_id"], case_id=body["case_id"], kind=body["kind"],
        from_step=body["from_step"], to_role=body["to_role"], hold=body["hold"], bell_group=body["group"], payload_sha256=body["fingerprint"])


WRITERS = {"case_event": _event, "run": _run, "receipt": _receipt, "handoff": _handoff, "card": _card, "label": _label}


def main() -> None:
    import os
    from pathlib import Path

    from .store import open_store

    if direct := os.getenv("DATABASE_URL_UNPOOLED"):
        os.environ["DATABASE_URL"] = direct  # Only in this process.
    store = open_store(Path(os.getenv("HYDROSHIELD_AGENT_STATE", "tmp/agents")))
    print(f"{store.name} is at version {store.version}. " + ", ".join(
        f"{name} {store.read(f'SELECT COUNT(*) AS n FROM agent_{name}')[0]['n']}" for names in ADDED.values() for name in names))


if __name__ == "__main__":
    main()

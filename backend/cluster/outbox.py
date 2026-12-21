"""Deliver a committed intake action even when its browser has closed."""
import hashlib

from hydroshield.roles import tenant
from .db import transaction


def event(request, role):
    from backend.agents.store import owner
    visitor = request.cookies.get("hydroshield_agents", "")
    if not visitor:
        from fastapi import HTTPException
        raise HTTPException(401, "Reload the dashboard first.")
    scope = owner(tenant(), hashlib.sha256(visitor.encode()).hexdigest()[:16])
    return scope, role.value, request.state.trace


def publish(db, action, receipt, step):
    scope, role, trace = action
    db.execute("""INSERT INTO hs_alerts(scope,case_id,revision,step,actor,trace)
                  VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
               (scope, receipt.case_id, receipt.evidence_sha256, step, role, trace))


def deliver(store):
    from backend.agents.store import Item
    with transaction() as db:
        # One consumer at a time preserves the order of an acknowledgement and referral.
        if not db.execute("SELECT pg_try_advisory_xact_lock(hashtext('hs_alerts')) AS ok").fetchone()["ok"]:
            return 0
        rows = db.execute("SELECT * FROM hs_alerts WHERE NOT delivered ORDER BY seq LIMIT 32 FOR UPDATE").fetchall()
        for row in rows:
            store.append(row["scope"], Item("intake", "intake:" + str(row["seq"]), {
                "case_id": row["case_id"], "step": row["step"], "role": row["actor"], "tenant": tenant()}))
            db.execute("UPDATE hs_alerts SET delivered=true WHERE seq=%s", (row["seq"],))
        return len(rows)

"""Serve the standalone HydroShield demo and a loopback-only intake rehearsal."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sqlite3
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from hydroshield import cluster
from hydroshield.events import install
from hydroshield.roles import Permission, tenant
from hydroshield.sessions import RedisKeys, Sessions, Signer, hosted, open_keys, signing_secret

from .account_routes import account_router
from .agents_proxy import agents_router, agents_url
from .plugin_routes import ChoiceFile, PluginHub, plugin_router
from .duplicate_review_demo import duplicate_review_router
from .intake_rehearsal import (
    DEMO_ACTORS,
    Acknowledgement,
    HandoffApproval,
    acknowledgement_for,
    approve_handoff,
    evaluated_cases,
    pilot_receipt,
)
from .public_gauge import PublicGauge
from .usgs_gauge import UsgsGauge
from .event_routes import register as register_events
from .health_routes import register as register_health
from .role_routes import require, role_router
from .routing_demo import routing_router
from .shared_ledger import LedgerUnavailable, SharedLedger

ROOT = Path(__file__).resolve().parents[1]
COOKIE = "hydroshield_intake_run"
RUN_ID = re.compile(r"[0-9a-f]{32}")
DEMO_CSP = (
    "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


class AcknowledgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    reviewer: str = Field(min_length=1, max_length=70)
    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirmed: Literal[True]


class ApproveHandoffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    approver_id: str
    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirmed: Literal[True]


class DemoLedger:
    """Keep synthetic decisions durable and idempotent per run and evidence digest."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS intake_acknowledgement_receipts (
                    run_id TEXT NOT NULL,
                    case_id TEXT NOT NULL,
                    reviewer TEXT NOT NULL,
                    evidence_sha256 TEXT NOT NULL,
                    simulated_acknowledged_at_utc TEXT NOT NULL,
                    recorded_at_utc TEXT NOT NULL,
                    PRIMARY KEY (run_id, case_id, evidence_sha256)
                )
                """
            )
            if not cluster.enabled() and db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='intake_acknowledgements'"
            ).fetchone():
                db.execute(
                    """INSERT OR IGNORE INTO intake_acknowledgement_receipts
                       SELECT run_id, case_id, reviewer, evidence_sha256,
                              simulated_acknowledged_at_utc, recorded_at_utc
                       FROM intake_acknowledgements"""
                )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS intake_handoff_receipts (
                    run_id TEXT NOT NULL,
                    case_id TEXT NOT NULL,
                    evidence_sha256 TEXT NOT NULL,
                    receipt_json TEXT NOT NULL,
                    PRIMARY KEY (run_id, case_id, evidence_sha256)
                )
                """
            )

    @contextmanager
    def connection(self):
        if cluster.enabled():
            from .cluster.db import Ledger, transaction
            with transaction() as connection:
                yield Ledger(connection)
            return
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def read_acknowledgements(
        self, run_id: str
    ) -> dict[tuple[str, str], Acknowledgement]:
        with self.connection() as db:
            return self._read_acknowledgements(db, run_id)

    @staticmethod
    def _read_acknowledgements(
        db: sqlite3.Connection, run_id: str
    ) -> dict[tuple[str, str], Acknowledgement]:
        rows = db.execute(
            """SELECT case_id, reviewer, evidence_sha256,
                      simulated_acknowledged_at_utc, recorded_at_utc
               FROM intake_acknowledgement_receipts WHERE run_id = ?""",
            (run_id,),
        ).fetchall()
        return {
            (row["case_id"], row["evidence_sha256"]): Acknowledgement(**dict(row))
            for row in rows
        }

    def write_acknowledgement(
        self, run_id: str, ack: Acknowledgement, action=None
    ) -> Acknowledgement:
        with self.connection() as db:
            inserted = db.execute(
                """INSERT INTO intake_acknowledgement_receipts VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT (run_id, case_id, evidence_sha256) DO NOTHING""",
                (
                    run_id,
                    ack.case_id,
                    ack.reviewer,
                    ack.evidence_sha256,
                    ack.simulated_acknowledged_at_utc,
                    ack.recorded_at_utc,
                ),
            )
            if action and inserted.rowcount:
                from .cluster.outbox import publish
                publish(db, action, ack, "ACKNOWLEDGED")
            row = db.execute(
                """SELECT case_id, reviewer, evidence_sha256,
                          simulated_acknowledged_at_utc, recorded_at_utc
                   FROM intake_acknowledgement_receipts
                   WHERE run_id = ? AND case_id = ? AND evidence_sha256 = ?""",
                (run_id, ack.case_id, ack.evidence_sha256),
            ).fetchone()
        return Acknowledgement(**dict(row))

    @staticmethod
    def _read_handoffs(
        db: sqlite3.Connection, run_id: str
    ) -> dict[tuple[str, str], HandoffApproval]:
        rows = db.execute(
            """SELECT case_id, evidence_sha256, receipt_json
               FROM intake_handoff_receipts WHERE run_id = ?""",
            (run_id,),
        ).fetchall()
        return {
            (row["case_id"], row["evidence_sha256"]): HandoffApproval(
                **json.loads(row["receipt_json"])
            )
            for row in rows
        }

    def read_snapshot(self, run_id: str) -> tuple[
        dict[tuple[str, str], Acknowledgement],
        dict[tuple[str, str], HandoffApproval],
    ]:
        with self.connection() as db:
            # SQLite's implicit transaction does not start on SELECT.
            db.execute("BEGIN")
            return self._read_acknowledgements(db, run_id), self._read_handoffs(db, run_id)

    def write_handoff(self, run_id: str, approval: HandoffApproval, action=None) -> HandoffApproval:
        key = (run_id, approval.case_id, approval.evidence_sha256)
        with self.connection() as db:
            inserted = db.execute(
                """INSERT INTO intake_handoff_receipts VALUES (?, ?, ?, ?)
                   ON CONFLICT (run_id, case_id, evidence_sha256) DO NOTHING""",
                (*key, json.dumps(approval.model_dump())),
            )
            if action and inserted.rowcount:
                from .cluster.outbox import publish
                publish(db, action, approval, "REFERRED")
            row = db.execute(
                """SELECT receipt_json FROM intake_handoff_receipts
                   WHERE run_id = ? AND case_id = ? AND evidence_sha256 = ?""",
                key,
            ).fetchone()
        return HandoffApproval(**json.loads(row["receipt_json"]))


def create_app(
    state_path: Path,
    demo_root: Path = ROOT / "frontend/demo",
    *,
    duplicate_review_dir: Path | None = None,
    edge_api: bool = False,
    public_demo: bool = False,
) -> FastAPI:
    if public_demo and cluster.enabled():
        raise RuntimeError("The public demo cannot join a local cluster")
    if cluster.enabled():
        cluster.validate()
    local_ledger = DemoLedger(state_path)
    keys = open_keys()
    # Copies of the public site do not share a disk, so decisions go where the sign-in sessions already are.
    ledger = SharedLedger(keys, tenant()) if public_demo and isinstance(keys, RedisKeys) else local_ledger
    cases = evaluated_cases()
    public_gauge = PublicGauge()
    edge_application = None
    if edge_api:
        from .app.main import create_app as create_edge_app

        edge_application = create_edge_app()
    app = FastAPI(
        title="HydroShield local synthetic demo",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=edge_application.router.lifespan_context if edge_application else None,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=cluster.allowed_hosts())
    app.include_router(duplicate_review_router(duplicate_review_dir))
    if agent_service := agents_url():
        app.include_router(agents_router(agent_service))
    if edge_application is not None:
        from .app.a2a import AGENT_CARD_PATH, agent_card_response

        @app.get(AGENT_CARD_PATH, include_in_schema=False)
        async def discover_agent(request: Request) -> Response:
            services = edge_application.state.services
            return agent_card_response(
                request,
                services.authorizer,
                root_path=f"{request.scope.get('root_path', '').rstrip('/')}/edge",
                indicator_binding=edge_application.state.indicator_binding,
            )

        app.mount("/edge", edge_application)
        from .agent_brief import register as register_agent_brief

        register_agent_brief(app, edge_application)  # Never on the public demo, which has no edge API.

    @app.exception_handler(LedgerUnavailable)
    async def ledger_unavailable(_: Request, error: LedgerUnavailable) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 503, headers={"Cache-Control": "no-store"})

    def demo_page(
        request: Request, path: Path, headers: dict[str, str]
    ) -> Response:
        if getattr(request.state, "staging_member", False):
            from fastapi.responses import HTMLResponse
            body = path.read_text().replace("<head>", '<head><meta name="hs-cluster" content="staging">', 1)
            result = HTMLResponse(body, headers={**headers, "Cache-Control": "private, no-store"})
        else:
            result = FileResponse(path, headers=headers)
        start_run(request, result)
        return result

    def dashboard_ready() -> str:
        with local_ledger.connection() as db:
            db.execute("SELECT 1 FROM intake_handoff_receipts LIMIT 1").fetchall()
        if cluster.enabled():
            cluster.cache().ping()
        if not (demo_root / "HydroShield-product-demo.html").is_file():
            raise FileNotFoundError
        return f"Page and local records available, {len(cases)} intake cases loaded."

    register_health(app, dashboard_ready)
    sessions = app.state.sessions = Sessions(Signer(tenant(), signing_secret()), keys)
    if public_demo:
        # The public catalog is read-only. No connection state or outbound MCP routes.
        plugins = None
    elif cluster.enabled():
        from .cluster.api import register
        from .cluster.plugins import SharedHub
        from .cluster.outbox import event
        register(app)
        plugins, choices = SharedHub(), None
    else:
        # Remembered plugins survive a restart: a small file beside the local records.
        plugins, choices = PluginHub(), ChoiceFile(state_path.with_suffix(".plugins.sqlite3"))
    if plugins is not None:
        app.include_router(plugin_router(plugins, choices))
    app.include_router(role_router(sessions, on_session_end=plugins.release if plugins else None))
    register_events(app, tenant())

    @app.get("/demo/replay/performance", include_in_schema=False)
    def replay_performance(request: Request, response: Response) -> dict:
        if (public_demo or hosted() or request.url.hostname not in ("localhost", "127.0.0.1")
                or not request.client or request.client.host not in ("127.0.0.1", "::1")):
            raise HTTPException(404, "Local dashboard only.")
        from hydroshield.evaluation.replay_report import status

        response.headers["Cache-Control"] = "no-store"
        return status()

    @app.get("/", include_in_schema=False)
    @app.get("/HydroShield-product-demo.html", include_in_schema=False)
    def overview(request: Request) -> FileResponse:
        return demo_page(
            request,
            demo_root / "HydroShield-product-demo.html",
            {"Cache-Control": "no-cache"},
        )

    @app.get("/intake-rehearsal", include_in_schema=False)
    def rehearsal(request: Request) -> FileResponse:
        return demo_page(
            request,
            demo_root / "intake-rehearsal.html",
            {"Content-Security-Policy": DEMO_CSP, "Cache-Control": "no-store"},
        )

    @app.get("/intake-assets/{name}", include_in_schema=False)
    def asset(name: Literal["styles.css", "language.js", "roles.js", "account.js", "intake-rehearsal.js"]) -> FileResponse:
        return FileResponse(demo_root / name, headers={"Cache-Control": "no-cache"})

    @app.get("/i18n/{name}.json", include_in_schema=False)
    def catalog(name: Literal["en", "pt-BR", "th"]) -> FileResponse:
        return FileResponse(demo_root / "i18n" / f"{name}.json", headers={"Cache-Control": "no-cache"})

    def start_run(request: Request, response: Response) -> str:
        run = request.cookies.get(COOKIE, "")
        if not RUN_ID.fullmatch(run):
            run = uuid4().hex
            response.set_cookie(COOKIE, run, httponly=True, samesite="strict", secure=request.url.scheme == "https")
        return run

    def browser_run(request: Request) -> str:
        run = request.cookies.get(COOKIE, "")
        if not RUN_ID.fullmatch(run):
            raise HTTPException(
                401, "Open the rehearsal page to start a browser session."
            )
        return run

    app.include_router(account_router(app.state.sessions, browser_run))

    def confirmed_run(request: Request) -> str:
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "Submit this decision from the rehearsal page.")
        return browser_run(request)

    app.include_router(
        routing_router(
            state_path,
            ROOT / "configs/water_workflow_pilot.synthetic.json",
            COOKIE,
            browser_run,
            confirmed_run,
        )
    )

    @app.get("/demo/intake/state")
    def state(request: Request, response: Response) -> dict:
        response.headers["Cache-Control"] = "no-store"
        run = start_run(request, response)  # The hosted pages are plain files, so the session starts here.
        current = {
            (case_id, case["evidence_sha256"]) for case_id, case in cases.items()
        }
        acknowledgements, approvals = ledger.read_snapshot(run)
        receipts = {
            key[0]: row
            for key, row in acknowledgements.items()
            if key in current
        }
        handoffs = {
            key[0]: row.model_dump()
            for key, row in approvals.items()
            if key in current
        }
        return {
            "mode": "SYNTHETIC_REHEARSAL",
            "cases": list(cases.values()),
            "acknowledgements": {
                case_id: row.model_dump() for case_id, row in receipts.items()
            },
            "handoffs": handoffs,
            "demo_actors": DEMO_ACTORS,
            "pilot": pilot_receipt(cases, receipts),
            "model_calls": 0,
            "external_interventions": 0,
        }

    @app.get("/demo/research/hackberry-bay")
    def hackberry_turbidity(request: Request, response: Response) -> dict:
        browser_run(request)
        response.headers["Cache-Control"] = "no-store"
        return UsgsGauge().latest()

    @app.get("/demo/research/savages-crossing")
    def regional_gauge(request: Request, response: Response) -> dict:
        browser_run(request)
        response.headers["Cache-Control"] = "no-store"
        return public_gauge.latest()

    @app.post("/demo/intake/cases/{case_id}/acknowledge")
    def acknowledge(
        case_id: str, payload: AcknowledgeRequest, request: Request
    ) -> dict:
        run = confirmed_run(request)
        role = require(request, Permission.ACKNOWLEDGE)
        case = cases.get(case_id)
        if case is None:
            raise HTTPException(404, "Unknown rehearsal case.")
        if (
            case["state"] != "QUALIFIED"
            or payload.evidence_sha256 != case["evidence_sha256"]
        ):
            raise HTTPException(
                409, "The case is held or the evidence revision has changed."
            )
        ack = ledger.write_acknowledgement(
            run, acknowledgement_for(case, payload.reviewer), event(request, role) if cluster.enabled() else None
        )
        if (
            ack.reviewer != payload.reviewer
            or ack.evidence_sha256 != payload.evidence_sha256
        ):
            raise HTTPException(
                409, "This case already has a different acknowledgement."
            )
        return ack.model_dump()

    @app.post("/demo/intake/cases/{case_id}/handoff")
    def handoff(case_id: str, payload: ApproveHandoffRequest, request: Request) -> dict:
        run = confirmed_run(request)
        role = require(request, Permission.REFER)
        case = cases.get(case_id)
        if case is None:
            raise HTTPException(404, "Unknown rehearsal case.")
        if payload.evidence_sha256 != case["evidence_sha256"]:
            raise HTTPException(409, "The evidence revision has changed.")
        if payload.approver_id not in DEMO_ACTORS:
            raise HTTPException(403, "Select a recognized demo approver.")
        ack = ledger.read_acknowledgements(run).get((case_id, payload.evidence_sha256))
        try:
            approval = approve_handoff(case, payload.approver_id, ack)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        saved = ledger.write_handoff(run, approval, event(request, role) if cluster.enabled() else None)
        if saved.approved_by != approval.approved_by:
            raise HTTPException(409, "This case already has a different referral.")
        return saved.model_dump()

    return app


def main() -> None:
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument(
        "--edge-api", action="store_true",
        help="Connect the dashboard to the existing model API under /edge",
    )
    parser.add_argument(
        "--duplicate-review-dir", type=Path,
        help="Enable the bound MaSTr1325 worksheet from this local review directory",
    )
    args = parser.parse_args()
    install()
    uvicorn.run(
        create_app(
            args.state, duplicate_review_dir=args.duplicate_review_dir,
            edge_api=args.edge_api,
        ),
        host="127.0.0.1", port=args.port, proxy_headers=False,
        log_config=None, access_log=False,  # Our own filter and event list replace both.
    )


if __name__ == "__main__":
    main()

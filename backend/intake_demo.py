"""Serve the standalone HydroShield demo and a loopback-only intake rehearsal."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import asdict
import json
from pathlib import Path
import re
import sqlite3
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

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
from .routing_demo import routing_router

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


class AgentBriefTestExcerpt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=4_000)


class AgentBriefTestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    engine: Literal["langchain", "langgraph"] = "langchain"
    llm_provider: Literal["none", "ollama", "openrouter"] = "none"
    query_text: str = Field(min_length=2, max_length=2_000)
    basin_id: str = Field(default="itajai-acu", min_length=1, max_length=128)
    jurisdiction: str = Field(default="BR-SC", min_length=1, max_length=128)
    case_time_utc: str = Field(default="2026-12-16T09:00:00Z", min_length=1, max_length=64)
    language: str = Field(default="pt-BR", min_length=2, max_length=32)
    limit: int = Field(default=5, ge=1, le=20)
    sample_excerpts: list[AgentBriefTestExcerpt] | None = Field(default=None, max_length=20)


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
            if db.execute(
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
        self, run_id: str, ack: Acknowledgement
    ) -> Acknowledgement:
        with self.connection() as db:
            db.execute(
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

    def write_handoff(self, run_id: str, approval: HandoffApproval) -> HandoffApproval:
        key = (run_id, approval.case_id, approval.evidence_sha256)
        with self.connection() as db:
            db.execute(
                """INSERT INTO intake_handoff_receipts VALUES (?, ?, ?, ?)
                   ON CONFLICT (run_id, case_id, evidence_sha256) DO NOTHING""",
                (*key, json.dumps(asdict(approval))),
            )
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
) -> FastAPI:
    ledger = DemoLedger(state_path)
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
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.include_router(duplicate_review_router(duplicate_review_dir))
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

    def demo_page(
        request: Request, path: Path, headers: dict[str, str]
    ) -> FileResponse:
        result = FileResponse(path, headers=headers)
        if not RUN_ID.fullmatch(request.cookies.get(COOKIE, "")):
            result.set_cookie(COOKIE, uuid4().hex, httponly=True, samesite="strict")
        return result

    @app.get("/", include_in_schema=False)
    def index(request: Request) -> FileResponse:
        return demo_page(
            request,
            demo_root / "index.html",
            {"Cache-Control": "no-cache"},
        )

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
    def asset(name: Literal["styles.css", "intake-rehearsal.js"]) -> FileResponse:
        return FileResponse(demo_root / name, headers={"Cache-Control": "no-cache"})

    def browser_run(request: Request) -> str:
        run = request.cookies.get(COOKIE, "")
        if not RUN_ID.fullmatch(run):
            raise HTTPException(
                401, "Open the rehearsal page to start a browser session."
            )
        return run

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
        run = browser_run(request)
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
            key[0]: asdict(row)
            for key, row in approvals.items()
            if key in current
        }
        return {
            "mode": "SYNTHETIC_REHEARSAL",
            "cases": list(cases.values()),
            "acknowledgements": {
                case_id: asdict(row) for case_id, row in receipts.items()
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
            run, acknowledgement_for(case, payload.reviewer)
        )
        if (
            ack.reviewer != payload.reviewer
            or ack.evidence_sha256 != payload.evidence_sha256
        ):
            raise HTTPException(
                409, "This case already has a different acknowledgement."
            )
        return asdict(ack)

    @app.post("/demo/intake/cases/{case_id}/handoff")
    def handoff(case_id: str, payload: ApproveHandoffRequest, request: Request) -> dict:
        run = confirmed_run(request)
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
        return asdict(ledger.write_handoff(run, approval))

    @app.post("/demo/rag/agent-brief")
    async def demo_rag_agent_brief(payload: AgentBriefTestRequest) -> dict:
        from datetime import datetime
        from starlette.concurrency import run_in_threadpool
        from hydroshield.agents.rag_citations import run_rag_citation_test
        from hydroshield.case_engine import active_policy_ids

        def retrieve_excerpts() -> list[dict]:
            if payload.sample_excerpts is not None:
                return [item.model_dump() for item in payload.sample_excerpts]
            if edge_application is None:
                raise HTTPException(
                    503,
                    "Mount --edge-api or supply sample_excerpts to test without Qdrant.",
                )
            services = edge_application.state.services
            if not services.release.ready or not services.release.rag_enabled:
                raise HTTPException(
                    503,
                    "Edge release is not RAG-ready; supply sample_excerpts or configure a RAG release.",
                )
            case_dt = datetime.fromisoformat(payload.case_time_utc.replace("Z", "+00:00"))
            allowed = active_policy_ids(
                services.release.policies,
                case_time=case_dt,
                basin_id=payload.basin_id,
                jurisdiction=payload.jurisdiction,
            )
            if not allowed:
                return []
            matches = services.evidence.query_sops(
                payload.query_text,
                payload.basin_id,
                payload.jurisdiction,
                case_dt,
                allowed,
                payload.limit,
            )
            return [
                {
                    "chunk_id": f"{m.id}@{m.payload.get('revision', 'v1')}#chunk-{int(m.payload.get('chunk_index', 0)):04d}",
                    "text": str(m.payload.get("text", "")),
                    "basin_id": m.basin_id,
                    "jurisdiction": m.jurisdiction,
                    "score": m.score,
                }
                for m in matches
            ]

        ollama_url = "http://127.0.0.1:11434/api/chat"
        ollama_model = "qwen2.5:1.5b"
        if edge_application is not None:
            ollama_url = edge_application.state.services.settings.ollama_url
            ollama_model = edge_application.state.services.settings.ollama_model
        try:
            return await run_in_threadpool(
                run_rag_citation_test,
                engine=payload.engine,
                query_text=payload.query_text,
                basin_id=payload.basin_id,
                jurisdiction=payload.jurisdiction,
                case_time_utc=payload.case_time_utc,
                language=payload.language,
                retrieve_fn=retrieve_excerpts,
                llm_provider=payload.llm_provider,
                ollama_url=ollama_url,
                ollama_model=ollama_model,
            )
        except HTTPException:
            raise
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(502, f"Agent brief failed: {exc}") from exc

    app.mount("/", StaticFiles(directory=demo_root, html=True), name="demo-ui")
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
    uvicorn.run(
        create_app(
            args.state, duplicate_review_dir=args.duplicate_review_dir,
            edge_api=args.edge_api,
        ),
        host="127.0.0.1", port=args.port, proxy_headers=False,
    )


if __name__ == "__main__":
    main()

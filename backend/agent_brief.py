"""Local research runner for cited briefs. Provider calls stay outside FastAPI, so it has no OpenRouter option."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from hydroshield.agents.rag_citations import run_rag_citation_test
from hydroshield.case_engine import active_policy_ids

LOG = logging.getLogger("hydroshield.agent_brief")


class AgentBriefTestExcerpt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=4_000)


class AgentBriefTestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    engine: Literal["langchain", "langgraph"] = "langchain"
    llm_provider: Literal["none", "ollama"] = "none"
    query_text: str = Field(min_length=2, max_length=2_000)
    basin_id: str = Field(default="itajai-acu", min_length=1, max_length=128)
    jurisdiction: str = Field(default="BR-SC", min_length=1, max_length=128)
    case_time_utc: str = Field(default="2026-12-16T09:00:00Z", min_length=1, max_length=64)
    language: str = Field(default="pt-BR", min_length=2, max_length=32)
    limit: int = Field(default=5, ge=1, le=20)
    sample_excerpts: list[AgentBriefTestExcerpt] | None = Field(default=None, max_length=20)


def register(app: FastAPI, edge_application: FastAPI) -> None:
    @app.post("/demo/rag/agent-brief")
    async def demo_rag_agent_brief(payload: AgentBriefTestRequest) -> dict:
        def retrieve_excerpts() -> list[dict]:
            if payload.sample_excerpts is not None:
                return [item.model_dump() for item in payload.sample_excerpts]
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

        settings = edge_application.state.services.settings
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
                ollama_url=settings.ollama_url,
                ollama_model=settings.ollama_model,
            )
        except HTTPException:
            raise
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc
        except Exception as exc:
            LOG.warning("Agent brief failed: %s", type(exc).__name__)
            raise HTTPException(502, "The research runner failed.") from None

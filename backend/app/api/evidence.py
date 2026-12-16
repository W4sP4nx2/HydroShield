from __future__ import annotations

import hashlib

from fastapi import Depends, FastAPI, HTTPException, status
from starlette.concurrency import run_in_threadpool

from ..rag import chunk_approved_text
from ..rag.ollama_synthesizer import OllamaSynthesizer
from ..rag.presentation import (
    PresentationCache,
    PresentationSpec,
    present_scoped_evidence,
)
from ..rag.retrieval import RetrievalScopeError, scoped_sops
from ..schemas import (
    EvidenceBriefExcerpt,
    EvidenceBriefRequest,
    EvidenceBriefResponse,
    EvidenceSearchRequest,
    EvidenceSearchResponse,
    IncidentIngestRequest,
    SopIngestRequest,
)
from ..services import Services
from .guards import Guards


def register(app: FastAPI, services: Services, guards: Guards) -> None:
    @app.post(
        "/v1/evidence/search",
        response_model=EvidenceSearchResponse,
        dependencies=[
            Depends(guards.require_permission("evidence:search")),
            Depends(guards.require_service_ready),
        ],
    )
    async def search_evidence(
        request: EvidenceSearchRequest,
    ) -> EvidenceSearchResponse:
        guards.require_released_basin(
            request.basin_id,
            request.jurisdiction,
            "Evidence scope is not approved by the active release",
        )
        try:
            matches = await scoped_sops(services, request)
        except RetrievalScopeError as exc:
            raise HTTPException(503, "Evidence failed the release scope check") from exc
        return EvidenceSearchResponse(
            release_id=str(services.release.release_id),
            matches=matches,
            count=len(matches),
        )

    @app.post(
        "/v1/evidence/brief",
        response_model=EvidenceBriefResponse,
        dependencies=[
            Depends(guards.require_permission("evidence:search")),
            Depends(guards.require_service_ready),
        ],
    )
    async def brief_evidence(
        request: EvidenceBriefRequest,
    ) -> EvidenceBriefResponse:
        guards.require_released_basin(
            request.basin_id,
            request.jurisdiction,
            "Evidence scope is not approved by the active release",
        )
        search_request = EvidenceSearchRequest(
            query_text=request.query_text,
            basin_id=request.basin_id,
            jurisdiction=request.jurisdiction,
            case_time_utc=request.case_time_utc,
            applicable_policy_ids=request.applicable_policy_ids,
            limit=request.limit,
        )
        receipt_sha256 = request.evidence_receipt_sha256 or hashlib.sha256(
            search_request.model_dump_json().encode("utf-8")
        ).hexdigest()
        index_status = getattr(services.evidence, "index_status", lambda: {})()
        index_revision = str(index_status.get("index_revision") or "local-qdrant-v1")
        spec = PresentationSpec(
            task=request.task,
            language=request.language,
            provider="ollama" if services.settings.ollama_enabled else "none",
            model=services.settings.ollama_model if services.settings.ollama_enabled else "disabled",
            prompt_revision="brief-v1",
            index_revision=index_revision,
        )

        def _unavailable_formatter(_spec, _excerpts):
            raise RuntimeError("Ollama synthesis is disabled")

        formatter = (
            services.synthesizer.format_brief
            if services.settings.ollama_enabled
            and isinstance(services.synthesizer, OllamaSynthesizer)
            else _unavailable_formatter
        )
        cache = PresentationCache(services.settings.data_root / "cache" / "presentations.sqlite3")
        result = await run_in_threadpool(
            present_scoped_evidence,
            search_request,
            spec,
            release=services.release,
            store=services.evidence,
            evidence_receipt_sha256=receipt_sha256,
            formatter=formatter,
            cache=cache,
        )
        return EvidenceBriefResponse(
            release_id=str(services.release.release_id),
            status=result.status,
            task=request.task,
            language=request.language,
            brief_text=result.text.text if result.text is not None else None,
            cited_chunk_ids=list(result.text.cited_chunk_ids) if result.text is not None else [],
            evidence=[
                EvidenceBriefExcerpt(
                    chunk_id=item.chunk_id,
                    chunk_sha256=item.chunk_sha256,
                    text=item.text,
                )
                for item in result.evidence
            ],
        )

    @app.post(
        "/v1/evidence/sops",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(guards.require_permission("evidence:ingest"))],
    )
    @app.post(
        "/ingest-sop",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(guards.require_write_token)],
    )
    async def ingest_sop(request: SopIngestRequest) -> dict[str, str]:
        content_sha256 = hashlib.sha256(request.text.encode("utf-8")).hexdigest()
        policy = next(
            (item for item in services.release.policies if item.get("policy_id") == request.sop_id),
            None,
        )
        expected = {
            "basin_id": request.basin_id,
            "jurisdiction": request.jurisdiction,
            "revision": request.revision,
            "source_uri": request.source_uri,
            "approved_by": request.approved_by,
            "content_sha256": content_sha256,
            "allowed_actions": request.allowed_actions,
        }
        if policy is None or any(policy.get(key) != value for key, value in expected.items()):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="SOP content and authority must match the active release policy snapshot",
            )
        chunks = chunk_approved_text(request.sop_id, request.revision, request.text)
        if request.embedding is not None and len(chunks) != 1:
            raise HTTPException(
                status_code=422,
                detail="A supplied embedding is valid only when SOP text produces one chunk",
            )
        for chunk in chunks:
            await run_in_threadpool(
                services.evidence.upsert_sop,
                request.sop_id,
                chunk.text,
                request.basin_id,
                request.jurisdiction,
                request.revision,
                request.effective_from_utc,
                request.effective_to_utc,
                request.source_uri,
                request.approved_by,
                content_sha256,
                request.allowed_actions,
                request.embedding,
                point_external_id=chunk.chunk_id,
                chunk_index=chunk.index,
                chunk_sha256=chunk.sha256,
            )
        return {
            "status": "accepted",
            "sop_id": request.sop_id,
            "chunk_count": str(len(chunks)),
        }

    @app.post(
        "/v1/evidence/incidents",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(guards.require_permission("evidence:ingest"))],
    )
    @app.post(
        "/ingest-incident",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(guards.require_write_token)],
    )
    async def ingest_incident(request: IncidentIngestRequest) -> dict[str, str]:
        await run_in_threadpool(
            services.evidence.upsert_visual_incident,
            request.incident_id,
            request.label,
            request.basin_id,
            request.jurisdiction,
            request.embedding,
        )
        return {"status": "accepted", "incident_id": request.incident_id}

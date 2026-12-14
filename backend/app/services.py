from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .audit import AuditLedger
from .auth import RoleAuthorizer
from .rag import (
    OllamaSynthesizer,
    QdrantEvidenceStore,
)
from .release import ReleaseRuntime
from .settings import Settings
from .vision.onnx_segmenter import OnnxSegmenter


@dataclass(slots=True)
class Services:
    settings: Settings
    segmenter: Any
    evidence: QdrantEvidenceStore
    synthesizer: Any
    release: ReleaseRuntime
    authorizer: RoleAuthorizer | None = None
    audit: AuditLedger | None = None


class DisabledSynthesizer:
    async def synthesize(self, *_: Any) -> Any:
        raise RuntimeError("Ollama synthesis is disabled")


def build_services(settings: Settings | None = None) -> Services:
    settings = settings or Settings.from_env()
    release = ReleaseRuntime.load(
        settings.release_bundle_path,
        settings.release_hmac_key,
        allow_synthetic_vision=settings.allow_synthetic_vision,
        vision_runtime=(settings.vision_cpu_threads, settings.vision_max_inferences),
    )
    vision_calibration = release.vision_calibration or {}
    model_path = release.vision_model_path or settings.model_path
    # Only the rehearsal supplies a fixture threshold. A signed target mask
    # evaluation does not establish conformal coverage for the frame score.
    conformal_qhat = (
        float(vision_calibration.get("conformal_qhat", settings.conformal_qhat))
        if release.vision_use == "synthetic_fixture"
        else None
    )
    return Services(
        settings=settings,
        segmenter=OnnxSegmenter(
            model_path,
            conformal_qhat,
            mask_threshold=float(vision_calibration.get("mask_threshold", 0.5)),
            model_sha256=release.vision_model_sha256,
            cpu_threads=settings.vision_cpu_threads,
            max_concurrent_inferences=settings.vision_max_inferences,
        ),
        evidence=QdrantEvidenceStore(
            settings.qdrant_path, embedding_model=settings.sop_embedding_model
        ),
        synthesizer=(
            OllamaSynthesizer(settings.ollama_url, model=settings.ollama_model)
            if settings.ollama_enabled
            else DisabledSynthesizer()
        ),
        release=release,
        authorizer=RoleAuthorizer.from_sources(
            settings.token_registry_path,
            settings.api_token,
        ),
        audit=AuditLedger(
            settings.audit_ledger_path,
            settings.approval_hmac_key,
        ),
    )

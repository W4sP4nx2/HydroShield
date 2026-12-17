from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env_float(name: str, default: float) -> float:
    value = float(os.getenv(name, default))
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} must be between 0 and 1")
    return value


def _env_positive_int(name: str, default: int) -> int:
    value = int(os.getenv(name, default))
    if value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be true or false")


@dataclass(frozen=True, slots=True)
class Settings:
    """Small, environment-driven edge configuration.

    Services are lazy: constructing settings never loads ONNX, Qdrant, or Ollama.
    """

    model_path: Path
    data_root: Path
    qdrant_path: Path
    ollama_url: str
    ollama_model: str
    conformal_qhat: float
    tau_rag: float
    tau_ood: float
    sop_embedding_model: str
    api_token: str | None = field(repr=False)
    release_bundle_path: Path = Path("artifacts/release/release_bundle.json")
    release_hmac_key: bytes | None = field(default=None, repr=False)
    token_registry_path: Path | None = None
    audit_ledger_path: Path = Path("data/audit/hydroshield.sqlite3")
    approval_hmac_key: bytes | None = field(default=None, repr=False)
    ollama_enabled: bool = False
    research_run_registry_path: Path = Path("artifacts/reports/research-runs")
    public_satellite_receipt_path: Path | None = None
    public_satellite_receipt_sha256: str | None = None
    vision_cpu_threads: int = 4
    vision_max_inferences: int = 2
    allow_synthetic_vision: bool = False
    public_indicator_receipt_path: Path | None = None
    shared_review_summary_path: Path | None = None
    cors_allowed_origins: tuple[str, ...] = ("https://hydroshield-demo.vercel.app",)

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            model_path=Path(
                os.getenv("HYDROSHIELD_MODEL_PATH", "artifacts/segformer_b0.onnx")
            ),
            data_root=Path(os.getenv("HYDROSHIELD_DATA_ROOT", "data")).resolve(),
            qdrant_path=Path(
                os.getenv("HYDROSHIELD_QDRANT_PATH", "data/qdrant")
            ),
            ollama_url=os.getenv(
                "HYDROSHIELD_OLLAMA_URL", "http://127.0.0.1:11434/api/chat"
            ),
            ollama_model=os.getenv("HYDROSHIELD_OLLAMA_MODEL", "qwen2.5:1.5b"),
            conformal_qhat=_env_float("HYDROSHIELD_CONFORMAL_QHAT", 0.15),
            tau_rag=_env_float("HYDROSHIELD_TAU_RAG", 0.62),
            tau_ood=_env_float("HYDROSHIELD_TAU_OOD", 0.45),
            sop_embedding_model=os.getenv(
                "HYDROSHIELD_SOP_EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5"
            ),
            api_token=os.getenv("HYDROSHIELD_API_TOKEN") or None,
            release_bundle_path=Path(
                os.getenv(
                    "HYDROSHIELD_RELEASE_BUNDLE_PATH",
                    "artifacts/release/release_bundle.json",
                )
            ),
            release_hmac_key=(
                os.getenv("HYDROSHIELD_RELEASE_HMAC_KEY", "").encode("utf-8")
                or None
            ),
            token_registry_path=(
                Path(value).resolve()
                if (value := os.getenv("HYDROSHIELD_TOKEN_REGISTRY_PATH"))
                else None
            ),
            audit_ledger_path=Path(
                os.getenv(
                    "HYDROSHIELD_AUDIT_LEDGER_PATH",
                    "data/audit/hydroshield.sqlite3",
                )
            ),
            approval_hmac_key=(
                os.getenv("HYDROSHIELD_APPROVAL_HMAC_KEY", "").encode("utf-8")
                or None
            ),
            ollama_enabled=_env_bool("HYDROSHIELD_OLLAMA_ENABLED", False),
            research_run_registry_path=Path(
                os.getenv(
                    "HYDROSHIELD_RESEARCH_RUN_REGISTRY_PATH",
                    "artifacts/reports/research-runs",
                )
            ),
            public_satellite_receipt_path=(
                Path(value) if (value := os.getenv("HYDROSHIELD_PUBLIC_SATELLITE_RECEIPT")) else None
            ),
            public_satellite_receipt_sha256=os.getenv("HYDROSHIELD_PUBLIC_SATELLITE_SHA256") or None,
            public_indicator_receipt_path=(
                Path(value) if (value := os.getenv("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT")) else None
            ),
            shared_review_summary_path=(
                Path(value) if (value := os.getenv("HYDROSHIELD_SHARED_REVIEW_SUMMARY")) else None
            ),
            vision_cpu_threads=_env_positive_int("HYDROSHIELD_VISION_CPU_THREADS", 4),
            vision_max_inferences=_env_positive_int("HYDROSHIELD_VISION_MAX_INFERENCES", 2),
            allow_synthetic_vision=_env_bool("HYDROSHIELD_ALLOW_SYNTHETIC_VISION", False),
            cors_allowed_origins=(
                tuple(
                    origin.strip().rstrip("/")
                    for origin in raw_origins.split(",")
                    if origin.strip()
                )
                if (raw_origins := os.getenv("HYDROSHIELD_CORS_ORIGINS"))
                else ("https://hydroshield-demo.vercel.app",)
            ),
        )

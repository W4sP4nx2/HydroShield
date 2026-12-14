"""Offline composition of release-scoped evidence and optional presentation."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from time import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from hydroshield.case_engine import active_policy_ids

from ..release import ReleaseRuntime
from ..schemas import EvidenceSearchRequest
from .qdrant_store import QdrantEvidenceStore


class PresentationSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    task: Literal["summary", "translation"]
    language: str = Field(pattern=r"^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,3}$")
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    prompt_revision: str = Field(min_length=1)
    index_revision: str = Field(min_length=1)


class CitedExcerpt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    chunk_id: str
    chunk_sha256: str
    text: str


class PresentationText(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, str_strip_whitespace=True, revalidate_instances="always"
    )

    task: Literal["summary", "translation"]
    language: str
    text: str = Field(min_length=1, max_length=4_000)
    cited_chunk_ids: tuple[str, ...] = Field(min_length=1, max_length=20)


@dataclass(frozen=True, slots=True)
class PresentationResult:
    evidence: tuple[CitedExcerpt, ...] = ()
    text: PresentationText | None = None
    status: Literal["evidence_only", "formatted", "cache_hit"] = "evidence_only"


@dataclass(frozen=True, slots=True)
class PresentationCache:
    """An optional bounded local cache keyed by evidence and formatter revisions."""

    path: Path
    ttl_seconds: int = 86_400
    max_entries: int = 512

    def __post_init__(self) -> None:
        if self.ttl_seconds < 1 or self.max_entries < 1:
            raise ValueError("cache TTL and capacity must be positive")

    def read(self, key: str) -> PresentationText | None:
        if not self.path.is_file():
            return None
        try:
            with closing(sqlite3.connect(self.path, timeout=0.25)) as db:
                row = db.execute(
                    "SELECT value FROM presentations WHERE key = ? AND expires_at > ?",
                    (key, time()),
                ).fetchone()
            return PresentationText.model_validate_json(row[0]) if row else None
        except (sqlite3.Error, ValidationError):
            return None

    def store(self, key: str, text: PresentationText) -> None:
        now = time()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.path.touch(mode=0o600, exist_ok=True)
            with closing(sqlite3.connect(self.path, timeout=0.25)) as db, db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS presentations "
                    "(key TEXT PRIMARY KEY, value TEXT NOT NULL, expires_at REAL NOT NULL)"
                )
                db.execute("DELETE FROM presentations WHERE expires_at <= ?", (now,))
                db.execute(
                    "INSERT OR REPLACE INTO presentations VALUES (?, ?, ?)",
                    (key, text.model_dump_json(), now + self.ttl_seconds),
                )
                db.execute(
                    "DELETE FROM presentations WHERE key IN ("
                    "SELECT key FROM presentations ORDER BY expires_at DESC, rowid DESC "
                    "LIMIT -1 OFFSET ?)",
                    (self.max_entries,),
                )
        except (OSError, sqlite3.Error):
            # An unavailable cache never authorizes use of an older presentation.
            return


def _scoped_excerpts(
    request: EvidenceSearchRequest,
    release: ReleaseRuntime,
    store: QdrantEvidenceStore,
) -> tuple[CitedExcerpt, ...]:
    if not release.ready or not release.rag_enabled or not release.release_id:
        return ()
    scope = (request.basin_id, request.jurisdiction)
    if not any(
        (scope_entry.get("basin_id"), scope_entry.get("jurisdiction")) == scope
        for scope_entry in release.approved_scopes
    ):
        return ()
    ids = active_policy_ids(
        release.policies,
        case_time=request.case_time_utc,
        basin_id=request.basin_id,
        jurisdiction=request.jurisdiction,
    )
    if request.applicable_policy_ids is not None:
        requested = set(request.applicable_policy_ids)
        ids = [policy_id for policy_id in ids if policy_id in requested]
    allowed = set(ids)
    policies = {
        policy["policy_id"]: policy for policy in release.policies
        if policy["policy_id"] in allowed
    }
    excerpts = []
    matches = store.query_sops(
        request.query_text, request.basin_id, request.jurisdiction,
        request.case_time_utc, ids, request.limit,
    )
    for match in matches:
        if match.id not in policies or (match.basin_id, match.jurisdiction) != scope:
            return ()
        policy, payload = policies[match.id], match.payload
        if any(
            payload.get(field) != policy[field]
            for field in ("revision", "content_sha256", "source_uri", "approved_by")
        ):
            return ()
        text = payload.get("text")
        index = payload.get("chunk_index")
        if not isinstance(text, str) or not text.strip() or type(index) is not int or index < 0:
            return ()
        digest = hashlib.sha256(text.encode()).hexdigest()
        if digest != payload.get("chunk_sha256"):
            return ()
        excerpts.append(CitedExcerpt(
            chunk_id=f"{match.id}@{policy['revision']}#chunk-{index:04d}",
            chunk_sha256=digest, text=text,
        ))
    return tuple(excerpts)


def present_scoped_evidence(
    request: EvidenceSearchRequest,
    spec: PresentationSpec,
    *,
    release: ReleaseRuntime,
    store: QdrantEvidenceStore,
    evidence_receipt_sha256: str,
    formatter: Callable[[PresentationSpec, tuple[CitedExcerpt, ...]], PresentationText],
    cache: PresentationCache | None = None,
) -> PresentationResult:
    """Retry scoped retrieval before every presentation, including cache hits."""
    if len(evidence_receipt_sha256) != 64 or any(
        ch not in "0123456789abcdef" for ch in evidence_receipt_sha256
    ):
        raise ValueError("evidence receipt digest must be a lowercase SHA-256")
    try:
        evidence = _scoped_excerpts(request, release, store)
    except Exception:
        # Retrieval or snapshot failures leave no eligible excerpts for synthesis.
        return PresentationResult()
    fallback = PresentationResult(evidence=evidence)
    if not evidence:
        return fallback

    identity = {
        "schema": 1,
        "release": release.release_id,
        "policy_snapshot": release.policies,
        "request": request.model_dump(mode="json"),
        "evidence_receipt": evidence_receipt_sha256,
        "excerpts": [(item.chunk_id, item.chunk_sha256) for item in evidence],
        "formatter": spec.model_dump(mode="json"),
    }
    key = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    allowed = {item.chunk_id for item in evidence}

    def valid(text: PresentationText) -> bool:
        return (
            text.task == spec.task
            and text.language == spec.language
            and set(text.cited_chunk_ids).issubset(allowed)
            and len(set(text.cited_chunk_ids)) == len(text.cited_chunk_ids)
        )

    if cache is not None:
        cached = cache.read(key)
        if cached is not None and valid(cached):
            return PresentationResult(evidence, cached, "cache_hit")
    try:
        text = PresentationText.model_validate(formatter(spec, evidence))
    except Exception:
        # Adapters may fail or produce malformed output. Keep evidence available.
        return fallback
    if not valid(text):
        return fallback
    if cache is not None:
        cache.store(key, text)
    return PresentationResult(evidence, text, "formatted")

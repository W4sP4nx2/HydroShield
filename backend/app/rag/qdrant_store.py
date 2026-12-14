from __future__ import annotations

import uuid
import math
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from ..schemas import EvidenceMatch

Vector = Sequence[float]
Embedder = Callable[[str], Vector]


class FastEmbedText:
    """Load the compact BGE embedder only when text evidence is requested."""

    def __init__(self, model_name: str):
        self.model_name = model_name
        self._model: Any | None = None

    def __call__(self, text: str) -> list[float]:
        if self._model is None:
            try:
                from fastembed import TextEmbedding
            except ImportError as exc:
                raise RuntimeError(
                    "FastEmbed is unavailable; install backend/requirements-edge.txt"
                ) from exc
            self._model = TextEmbedding(model_name=self.model_name)
        return list(next(self._model.embed([text])))


class QdrantEvidenceStore:
    """Embedded Qdrant with mandatory basin and jurisdiction pre-filters."""

    SOP_COLLECTION = "domain_sops"
    VISUAL_COLLECTION = "visual_incidents"

    def __init__(
        self,
        path: Path | str,
        embedding_model: str = "BAAI/bge-small-en-v1.5",
        text_embedder: Embedder | None = None,
    ):
        self.path = str(path)
        self.embedding_model = embedding_model
        self._client: Any | None = None
        self._text_embedder = text_embedder or FastEmbedText(embedding_model)

    def _get_client(self) -> Any:
        if self._client is None:
            from qdrant_client import QdrantClient

            if self.path != ":memory:":
                Path(self.path).mkdir(parents=True, exist_ok=True)
            if self.path == ":memory:":
                self._client = QdrantClient(location=":memory:")
            else:
                self._client = QdrantClient(
                    path=self.path, force_disable_check_same_thread=True
                )
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def upsert_sop(
        self,
        sop_id: str,
        text: str,
        basin_id: str,
        jurisdiction: str,
        revision: str,
        effective_from_utc: datetime,
        effective_to_utc: datetime | None,
        source_uri: str,
        approved_by: str,
        content_sha256: str,
        allowed_actions: list[str],
        embedding: Vector | None = None,
        *,
        point_external_id: str | None = None,
        chunk_index: int | None = None,
        chunk_sha256: str | None = None,
    ) -> None:
        vector = self._validated_vector(
            self._text_embedder(text) if embedding is None else embedding
        )
        self._upsert(
            self.SOP_COLLECTION,
            point_external_id or sop_id,
            vector,
            {
                "sop_id": sop_id,
                "text": text,
                "allowed_actions": allowed_actions,
                "basin_id": basin_id,
                "jurisdiction": jurisdiction,
                "revision": revision,
                "effective_from_utc": effective_from_utc.astimezone(timezone.utc).isoformat(),
                "effective_to_utc": (
                    effective_to_utc.astimezone(timezone.utc).isoformat()
                    if effective_to_utc is not None
                    else "9999-12-31T23:59:59+00:00"
                ),
                "source_uri": source_uri,
                "approved_by": approved_by,
                "content_sha256": content_sha256,
                "chunk_index": chunk_index,
                "chunk_sha256": chunk_sha256,
            },
        )
        self._record_manifest_entry(
            {
                "sop_id": sop_id,
                "revision": revision,
                "basin_id": basin_id,
                "jurisdiction": jurisdiction,
                "content_sha256": content_sha256,
                "source_uri": source_uri,
                "approved_by": approved_by,
                "embedding_model": self.embedding_model,
                "vector_dimension": len(vector),
            }
        )

    def upsert_visual_incident(
        self,
        incident_id: str,
        label: str,
        basin_id: str,
        jurisdiction: str,
        embedding: Vector,
    ) -> None:
        self._upsert(
            self.VISUAL_COLLECTION,
            incident_id,
            self._validated_vector(embedding),
            {
                "incident_id": incident_id,
                "label": label,
                "basin_id": basin_id,
                "jurisdiction": jurisdiction,
            },
        )

    def query_sops(
        self,
        query_text: str,
        basin_id: str,
        jurisdiction: str,
        case_time_utc: datetime,
        applicable_policy_ids: Sequence[str],
        limit: int = 5,
    ) -> list[EvidenceMatch]:
        if not applicable_policy_ids:
            return []
        from qdrant_client.http import models

        at_utc = case_time_utc.astimezone(timezone.utc)
        scope_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="basin_id", match=models.MatchValue(value=basin_id)
                ),
                models.FieldCondition(
                    key="jurisdiction", match=models.MatchValue(value=jurisdiction)
                ),
                models.FieldCondition(
                    key="sop_id",
                    match=models.MatchAny(any=list(applicable_policy_ids)),
                ),
                models.FieldCondition(
                    key="effective_from_utc",
                    range=models.DatetimeRange(lte=at_utc),
                ),
                models.FieldCondition(
                    key="effective_to_utc",
                    range=models.DatetimeRange(gte=at_utc),
                ),
            ]
        )
        return self._query(
            self.SOP_COLLECTION,
            self._validated_vector(self._text_embedder(query_text)),
            basin_id,
            jurisdiction,
            limit,
            scope_filter=scope_filter,
        )

    def query_visual_incidents(
        self,
        embedding: Vector,
        basin_id: str,
        jurisdiction: str,
        limit: int = 3,
    ) -> list[EvidenceMatch]:
        if not embedding:
            return []
        return self._query(
            self.VISUAL_COLLECTION,
            self._validated_vector(embedding),
            basin_id,
            jurisdiction,
            limit,
        )

    def _upsert(
        self, collection: str, external_id: str, vector: list[float], payload: dict[str, Any]
    ) -> None:
        if not vector:
            raise ValueError("embedding must not be empty")
        from qdrant_client.http import models

        client = self._get_client()
        if not client.collection_exists(collection):
            client.create_collection(
                collection_name=collection,
                vectors_config=models.VectorParams(
                    size=len(vector), distance=models.Distance.COSINE
                ),
                on_disk_payload=True,
            )
            self._record_index_collection(collection, len(vector))
        point_id = str(
            uuid.uuid5(
                uuid.NAMESPACE_URL,
                ":".join(
                    [
                        "hydroshield",
                        collection,
                        str(payload["jurisdiction"]),
                        str(payload["basin_id"]),
                        external_id,
                    ]
                ),
            )
        )
        client.upsert(
            collection_name=collection,
            points=[models.PointStruct(id=point_id, vector=vector, payload=payload)],
            wait=True,
        )

    def _query(
        self,
        collection: str,
        vector: Vector,
        basin_id: str,
        jurisdiction: str,
        limit: int,
        scope_filter: Any | None = None,
    ) -> list[EvidenceMatch]:
        from qdrant_client.http import models

        client = self._get_client()
        if not client.collection_exists(collection):
            return []
        if scope_filter is None:
            scope_filter = models.Filter(
                must=[
                    models.FieldCondition(
                        key="basin_id", match=models.MatchValue(value=basin_id)
                    ),
                    models.FieldCondition(
                        key="jurisdiction", match=models.MatchValue(value=jurisdiction)
                    ),
                ]
            )
        response = client.query_points(
            collection_name=collection,
            query=list(vector),
            query_filter=scope_filter,
            limit=limit,
            with_payload=True,
        )
        matches: list[EvidenceMatch] = []
        for point in response.points:
            payload = dict(point.payload or {})
            external_id = str(payload.get("sop_id") or payload.get("incident_id") or point.id)
            matches.append(
                EvidenceMatch(
                    id=external_id,
                    score=max(-1.0, min(1.0, float(point.score))),
                    basin_id=str(payload["basin_id"]),
                    jurisdiction=str(payload["jurisdiction"]),
                    payload=payload,
                )
            )
        return matches

    @staticmethod
    def _validated_vector(vector: Vector) -> list[float]:
        values = [float(value) for value in vector]
        if not 2 <= len(values) <= 4096:
            raise ValueError("embedding dimension must be between 2 and 4096")
        if any(not math.isfinite(value) for value in values):
            raise ValueError("embedding values must be finite")
        norm = math.sqrt(sum(value * value for value in values))
        if norm == 0.0:
            raise ValueError("embedding must have a non-zero norm")
        return [value / norm for value in values]

    def index_status(self) -> dict[str, Any]:
        manifest = self._read_manifest("index_manifest.json")
        corpus = self._read_manifest("corpus_manifest.json")
        return {
            "embedding_model": self.embedding_model,
            "collections": manifest.get("collections", {}),
            "corpus_entries": len(corpus.get("entries", [])),
            "manifest_available": bool(manifest),
        }

    def _record_index_collection(self, collection: str, dimension: int) -> None:
        if self.path == ":memory:":
            return
        manifest = self._read_manifest("index_manifest.json")
        manifest.setdefault("schema_version", 1)
        manifest["embedding_model"] = self.embedding_model
        collections = manifest.setdefault("collections", {})
        existing = collections.get(collection)
        if existing is not None and existing.get("vector_dimension") != dimension:
            raise ValueError("index manifest vector dimension mismatch")
        collections[collection] = {
            "distance": "cosine",
            "vector_dimension": dimension,
        }
        self._write_manifest("index_manifest.json", manifest)

    def _record_manifest_entry(self, entry: dict[str, Any]) -> None:
        if self.path == ":memory:":
            return
        manifest = self._read_manifest("corpus_manifest.json")
        manifest.setdefault("schema_version", 1)
        entries = manifest.setdefault("entries", [])
        key = (entry["sop_id"], entry["revision"], entry["basin_id"], entry["jurisdiction"])
        retained = [
            item
            for item in entries
            if (
                item.get("sop_id"),
                item.get("revision"),
                item.get("basin_id"),
                item.get("jurisdiction"),
            )
            != key
        ]
        retained.append(entry)
        manifest["entries"] = sorted(
            retained,
            key=lambda item: (
                item["jurisdiction"],
                item["basin_id"],
                item["sop_id"],
                item["revision"],
            ),
        )
        self._write_manifest("corpus_manifest.json", manifest)

    def _read_manifest(self, filename: str) -> dict[str, Any]:
        if self.path == ":memory:":
            return {}
        path = Path(self.path) / filename
        if not path.is_file():
            return {}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"invalid Qdrant lineage manifest: {filename}") from exc
        if not isinstance(payload, dict):
            raise RuntimeError(f"Qdrant lineage manifest must be an object: {filename}")
        return payload

    def _write_manifest(self, filename: str, payload: dict[str, Any]) -> None:
        root = Path(self.path)
        root.mkdir(parents=True, exist_ok=True)
        target = root / filename
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, target)

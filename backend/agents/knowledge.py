"""Search HydroShield's water scenarios, and apart from them the UN background pages, with Qdrant. Keyword (BM25) vectors need no model download."""

from __future__ import annotations

import json
import math
import re
import zlib
from collections import Counter
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from threading import Lock

from hydroshield.roles import DEMO_TENANT

from .cache import BoundedCache

INDEX = Path(__file__).with_name("hydro_index.json")
KINDS = ("scenario", "background")
COLLECTION, LABEL = "hydro_scenarios", "HydroShield water scenarios"
K1, B, HEADING_WEIGHT, MIN_COVERAGE, MIN_SCORE = 1.2, 0.75, 4, 0.45, 1.0
WORD = re.compile(r"[a-z0-9]+(?:[-.][a-z0-9]+)*")
STOP = frozenset(
    "a about an and are as at be been but by can could did do does for from give had has have how i if in into is it "
    "its me my of on or our please should so tell than that the their them then there these they this to us was we "
    "were what when where which who why will with would you your show explain hydro hydroshield".split())

SAME = {"policies": "policy", "qualities": "quality", "laboratory": "lab", "decides": "decision",
        "decide": "decision", "escalate": "escalat", "escalates": "escalat", "escalation": "escalat"}


class KnowledgeUnavailable(RuntimeError):
    """A reason that is safe to show."""


def words(text: str) -> list[str]:
    found = []
    for word in WORD.findall(text.lower()):
        # "intake-02" also matches "intake". "trained" and "training" both match "train".
        for part in dict.fromkeys([word, *word.split("-")]):
            if part in STOP or len(part) < 2:
                continue
            part = SAME.get(part, part)
            for end in ("ing", "ed", "es", "s"):
                if part.isalpha() and part.endswith(end) and len(part) - len(end) >= 4:
                    part = part[: -len(end)]
                    break
            found.append(part)
    return found


def _token(word: str) -> int:
    return zlib.crc32(word.encode())


class Knowledge:
    def __init__(self, index: Path = INDEX, tenant: str = DEMO_TENANT) -> None:
        self._path, self._lock, self._tenant = index, Lock(), tenant
        self._client, self._idf = None, {}
        self.data: dict = {}
        self._found = BoundedCache(items=128, max_bytes=2_000_000, seconds=3600)

    def _load(self) -> None:
        if self._client is not None:
            return
        try:
            from qdrant_client import QdrantClient, models

            data = json.loads(self._path.read_text(encoding="utf-8"))
        except ImportError:
            raise KnowledgeUnavailable("Qdrant is not installed on this server.") from None
        except (OSError, ValueError):
            raise KnowledgeUnavailable("The Hydro search index is missing.") from None
        passages = data["passages"]
        if any(sha256(item["text"].encode()).hexdigest() != item["sha256"] for item in passages):
            raise KnowledgeUnavailable("The Hydro search index failed its SHA-256 check.")
        # Each passage names its tenant and kind. Word weights come from this tenant's passages of one kind only, so no other text shows through.
        passages = [{"tenant": DEMO_TENANT, "kind": KINDS[0], **item} for item in passages]
        own = [item for item in passages if item["tenant"] == self._tenant]
        bags = [Counter(words(item["text"]) + words(item["heading"]) * HEADING_WEIGHT) for item in passages]
        idf, mean = {}, {}
        for kind in KINDS:
            sizes = [sum(bag.values()) for item, bag in zip(passages, bags, strict=True) if item["kind"] == kind]
            mean[kind] = sum(sizes) / max(1, len(sizes))
            total = sum(item["kind"] == kind for item in own)
            seen = Counter(word for item, bag in zip(passages, bags, strict=True) if (item["tenant"], item["kind"]) == (self._tenant, kind) for word in bag)
            idf[kind] = {word: math.log(1 + (total - n + 0.5) / (n + 0.5)) for word, n in seen.items()}
        data = {**data, "passages": own}
        points = []
        for number, (item, bag) in enumerate(zip(passages, bags, strict=True)):
            size = K1 * (1 - B + B * sum(bag.values()) / mean[item["kind"]])
            weights = {_token(word): idf[item["kind"]].get(word, 0) * n * (K1 + 1) / (n + size) for word, n in bag.items()}
            points.append(models.PointStruct(id=number, payload=item, vector={
                "bm25": models.SparseVector(indices=list(weights), values=list(weights.values()))}))
        client = QdrantClient(":memory:")
        client.create_collection(COLLECTION, vectors_config={},
                                 sparse_vectors_config={"bm25": models.SparseVectorParams()})
        client.upsert(COLLECTION, points)
        self._client, self._idf, self.data = client, idf, data

    def status(self) -> dict:
        with self._lock:
            self._load()
        passages = self.data["passages"]
        sources = sorted({item["source"] for item in passages})
        return {"status": "READY", "label": LABEL, "scope": "SCENARIOS_AND_LABELLED_BACKGROUND", "engine": "Qdrant, in memory", "search": "BM25 keyword vectors",
                "revision": self.data["revision"], "passages": len(passages),
                "documents": len(sources), "sources": sources,
                "scenarios": [item["heading"].split(" > ")[-1] for item in passages if item["kind"] == KINDS[0]]}

    def search(self, query: str, limit: int = 5, kind: str = KINDS[0], within: Callable[[str], bool] | None = None) -> list[dict]:
        """Return the best passages of one kind, or none when they do not cover the question. `within` keeps the search to some headings."""
        with self._lock:
            self._load()
        part = sorted({item["heading"] for item in self.data["passages"] if item["kind"] == kind and within(item["heading"])}) if within else None
        name = (sha256(query.encode()).hexdigest(), limit, kind, part and sha256("\n".join(part).encode()).hexdigest())
        if (saved := self._found.get(name)) is None:
            saved = json.dumps(self._search(query, limit, kind, part))
            self._found.put(name, saved, len(saved))
        return json.loads(saved)

    def _search(self, query: str, limit: int, kind: str, part: list[str] | None) -> list[dict]:
        with self._lock:
            self._load()
            idf, terms = self._idf[kind], list(dict.fromkeys(words(query)))
            known = [word for word in terms if word in idf]
            if not known:
                return []
            from qdrant_client import models

            hits = self._client.query_points(
                COLLECTION, using="bm25", limit=limit, with_payload=True,
                query_filter=models.Filter(must=[
                    models.FieldCondition(key=name, match=models.MatchValue(value=value)) for name, value in (("tenant", self._tenant), ("kind", kind))]
                    + ([models.FieldCondition(key="heading", match=models.MatchAny(any=part))] if part is not None else [])),
                query=models.SparseVector(indices=[_token(word) for word in known], values=[1.0] * len(known))).points
        unknown = math.log(1 + sum(item["kind"] == kind for item in self.data["passages"]) * 2)
        total = sum(idf.get(word, unknown) for word in terms)
        found = []
        for hit in hits:
            present = set(words(hit.payload["heading"] + " " + hit.payload["text"]))
            if sum(idf[word] for word in known if word in present) / total >= MIN_COVERAGE and hit.score >= MIN_SCORE:
                found.append({**{name: hit.payload[name] for name in ("source", "heading", "text")},
                              "score": round(hit.score, 2)})
        return found

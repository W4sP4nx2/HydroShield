import unittest
from datetime import datetime, timezone

from backend.app.rag.qdrant_store import QdrantEvidenceStore


class QdrantScopeTests(unittest.TestCase):
    def setUp(self):
        self.store = QdrantEvidenceStore(
            ":memory:", text_embedder=lambda _: [1.0, 0.0]
        )

    def tearDown(self):
        self.store.close()

    def test_query_cannot_cross_basin_or_jurisdiction(self):
        self.store.upsert_sop(
            "SOP-SHARED", "A", "basin-a", "city-a", "1",
            datetime(2025, 1, 1, tzinfo=timezone.utc), None,
            "policy://a", "owner-a", "a" * 64, ["Action A"], [1.0, 0.0]
        )
        self.store.upsert_sop(
            "SOP-SHARED", "B", "basin-b", "city-b", "1",
            datetime(2025, 1, 1, tzinfo=timezone.utc), None,
            "policy://b", "owner-b", "b" * 64, ["Action B"], [1.0, 0.0]
        )

        at_utc = datetime(2026, 1, 1, tzinfo=timezone.utc)
        matches = self.store.query_sops(
            "water alert", "basin-a", "city-a", at_utc, ["SOP-SHARED"]
        )

        self.assertEqual([match.id for match in matches], ["SOP-SHARED"])
        self.assertEqual(matches[0].payload["text"], "A")
        self.assertTrue(all(match.basin_id == "basin-a" for match in matches))
        self.assertTrue(all(match.jurisdiction == "city-a" for match in matches))

        other = self.store.query_sops(
            "water alert", "basin-b", "city-b", at_utc, ["SOP-SHARED"]
        )
        self.assertEqual(other[0].payload["text"], "B")

    def test_query_requires_effective_authorized_policy_id(self):
        self.store.upsert_sop(
            "SOP-1", "A", "basin-a", "city-a", "1",
            datetime(2025, 1, 1, tzinfo=timezone.utc),
            datetime(2025, 12, 31, tzinfo=timezone.utc),
            "policy://a", "owner-a", "a" * 64, ["Action A"], [1.0, 0.0]
        )
        at_utc = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.assertEqual(
            self.store.query_sops("water alert", "basin-a", "city-a", at_utc, ["SOP-1"]),
            [],
        )
        self.assertEqual(
            self.store.query_sops("water alert", "basin-a", "city-a", at_utc, []),
            [],
        )

    def test_invalid_embedding_is_rejected(self):
        with self.assertRaises(ValueError):
            self.store.upsert_visual_incident(
                "INC-1", "flood", "basin-a", "city-a", [float("nan"), 1.0]
            )


if __name__ == "__main__":
    unittest.main()

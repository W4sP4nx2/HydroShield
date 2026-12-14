import unittest

import numpy as np

from hydroshield.prototypes import PrototypeModel, l2_normalize, sample_support_indices


class PrototypeTests(unittest.TestCase):
    def test_normalizes_rows(self) -> None:
        values = np.asarray([[3.0, 4.0], [1.0, 0.0]], dtype=np.float32)
        normalized = l2_normalize(values)
        np.testing.assert_allclose(np.linalg.norm(normalized, axis=1), [1.0, 1.0])

    def test_prototype_prediction(self) -> None:
        embeddings = np.asarray(
            [[1.0, 0.1], [0.9, 0.0], [0.0, 1.0], [0.1, 0.9]], dtype=np.float32
        )
        labels = np.asarray(["water", "water", "land", "land"])
        model = PrototypeModel.fit(embeddings, labels)
        queries = np.asarray([[0.8, 0.1], [0.1, 0.8]], dtype=np.float32)
        np.testing.assert_array_equal(model.predict(queries), ["water", "land"])

    def test_cosine_and_euclidean_rankings_match_when_normalized(self) -> None:
        rng = np.random.default_rng(7)
        embeddings = rng.normal(size=(20, 8)).astype(np.float32)
        labels = np.asarray(["a"] * 10 + ["b"] * 10)
        queries = rng.normal(size=(12, 8)).astype(np.float32)
        model = PrototypeModel.fit(embeddings, labels)
        np.testing.assert_array_equal(
            model.predict(queries, metric="cosine"),
            model.predict(queries, metric="euclidean"),
        )

    def test_support_sampling_is_balanced_and_reproducible(self) -> None:
        labels = np.asarray(["a"] * 5 + ["b"] * 5)
        first = sample_support_indices(labels, shots=3, seed=42)
        second = sample_support_indices(labels, shots=3, seed=42)
        np.testing.assert_array_equal(first, second)
        self.assertEqual({"a": 3, "b": 3}, dict(zip(*np.unique(labels[first], return_counts=True))))


if __name__ == "__main__":
    unittest.main()

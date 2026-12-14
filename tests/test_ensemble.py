import unittest

import numpy as np

from hydroshield.ensemble import (
    fit_temperature,
    make_decisions,
    softmax,
    weighted_soft_vote,
)


class EnsembleTests(unittest.TestCase):
    def test_softmax_rows_sum_to_one(self) -> None:
        values = softmax(np.asarray([[1.0, 2.0], [3.0, -1.0]]))
        np.testing.assert_allclose(values.sum(axis=1), [1.0, 1.0], atol=1e-6)

    def test_weighted_soft_vote(self) -> None:
        probabilities = {
            "a": np.asarray([[0.8, 0.2]], dtype=np.float32),
            "b": np.asarray([[0.2, 0.8]], dtype=np.float32),
        }
        fused = weighted_soft_vote(probabilities, weights={"a": 3.0, "b": 1.0})
        np.testing.assert_allclose(fused, [[0.65, 0.35]], atol=1e-6)

    def test_accepts_consensus_and_rejects_uncertainty(self) -> None:
        probabilities = {
            "a": np.asarray([[0.05, 0.95], [0.51, 0.49]]),
            "b": np.asarray([[0.10, 0.90], [0.49, 0.51]]),
            "c": np.asarray([[0.15, 0.85], [0.52, 0.48]]),
            "d": np.asarray([[0.20, 0.80], [0.48, 0.52]]),
            "e": np.asarray([[0.10, 0.90], [0.50, 0.50]]),
        }
        decisions = make_decisions(
            probabilities,
            classes=["non_water", "water"],
            min_votes=3,
            min_confidence=0.70,
            min_margin=0.15,
        )
        self.assertTrue(decisions[0].accepted)
        self.assertEqual(decisions[0].label, "water")
        self.assertFalse(decisions[1].accepted)
        self.assertEqual(decisions[1].label, "needs_review")

    def test_temperature_search_prefers_sharper_correct_scores(self) -> None:
        scores = np.asarray([[0.6, 0.4], [0.3, 0.7], [0.8, 0.2]])
        targets = np.asarray([0, 1, 0])
        temperature = fit_temperature(
            scores, targets, candidates=np.asarray([0.1, 1.0, 10.0])
        )
        self.assertEqual(temperature, 0.1)


if __name__ == "__main__":
    unittest.main()

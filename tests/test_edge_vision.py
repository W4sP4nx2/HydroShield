import unittest
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import sleep

import numpy as np
from PIL import Image

from backend.app.vision import OnnxSegmenter
from backend.app.vision.preprocess import SensorDegradedError


class EdgeVisionTests(unittest.TestCase):
    def setUp(self):
        self.segmenter = OnnxSegmenter(Path("unused.onnx"), conformal_qhat=0.15)

    def test_binary_logits_become_probabilities(self):
        logits = np.asarray([[[[0.0, 2.0], [-2.0, 0.0]]]], dtype=np.float32)
        probabilities = self.segmenter._water_probability(logits)
        np.testing.assert_allclose(
            probabilities,
            [[0.5, 0.880797], [0.119203, 0.5]],
            atol=1e-5,
        )

    def test_conformal_set_can_reject_ambiguous_score(self):
        self.assertEqual(self.segmenter._conformal_set(0.92), ["water"])
        self.assertEqual(self.segmenter._conformal_set(0.50), [])

    def test_shoreline_scales_to_original_image(self):
        mask = np.asarray(
            [[False, False, False], [True, True, False], [True, True, True]]
        )
        points = self.segmenter._shoreline(mask, (30, 30))
        self.assertTrue(points)
        self.assertTrue(all(0 <= x <= 30 and 0 <= y <= 30 for x, y in points))

    def test_named_outputs_ignore_export_order(self):
        class Descriptor:
            def __init__(self, name):
                self.name = name

        class FakeSession:
            def get_inputs(self):
                return [Descriptor("pixel_values")]

            def get_outputs(self):
                return [Descriptor("noise"), Descriptor("embedding"), Descriptor("logits")]

            def run(self, *_):
                logits = np.asarray(
                    [[[[0.0, 0.0], [0.0, 0.0]], [[4.0, 4.0], [4.0, 4.0]]]]
                )
                return [np.ones((1, 7)), np.asarray([[3.0, 4.0]]), logits]

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "frame.png"
            pattern = np.zeros((8, 8, 3), dtype=np.uint8)
            pattern[::2, ::2] = [255, 0, 0]
            pattern[1::2, 1::2] = [0, 255, 255]
            Image.fromarray(pattern, mode="RGB").save(path)
            self.segmenter._session = FakeSession()
            result = self.segmenter.analyze(path)

        np.testing.assert_allclose(result.embedding, [0.6, 0.8], atol=1e-6)
        self.assertEqual(result.conformal_set, ["water"])
        self.assertIsNotNone(result.frame_variance)

    def test_degraded_frame_is_rejected_before_onnx_session_runs(self):
        class FailingSession:
            def run(self, *_):
                raise AssertionError("ONNX must not run for a degraded frame")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "flat.png"
            Image.new("RGB", (16, 16), "black").save(path)
            self.segmenter._session = FailingSession()
            with self.assertRaises(SensorDegradedError):
                self.segmenter.analyze(path)


def test_cold_concurrent_requests_share_one_onnx_session(tmp_path, monkeypatch):
    import onnxruntime as ort
    from hydroshield.evaluation.vision_preview import create_fixture

    segmenter, _, _ = create_fixture(tmp_path)
    session_class = ort.InferenceSession
    constructions = []
    clients = Barrier(4, timeout=5)

    def counted_session(*args, **kwargs):
        constructions.append(1)
        # Keep the lazy constructor in progress while peer requests arrive.
        sleep(0.10)
        return session_class(*args, **kwargs)

    def get_session():
        clients.wait()
        return segmenter._get_session()

    monkeypatch.setattr(ort, "InferenceSession", counted_session)
    with ThreadPoolExecutor(max_workers=4) as pool:
        sessions = list(pool.map(lambda _: get_session(), range(4)))
    assert len(constructions) == 1
    assert all(session is sessions[0] for session in sessions)


if __name__ == "__main__":
    unittest.main()

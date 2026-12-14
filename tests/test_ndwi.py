import unittest

import numpy as np

from hydroshield.ndwi import mndwi, ndwi, threshold_water


class NdwiTests(unittest.TestCase):
    def test_ndwi_values(self) -> None:
        green = np.asarray([0.6, 0.2, 0.0], dtype=np.float32)
        nir = np.asarray([0.2, 0.6, 0.0], dtype=np.float32)
        values = ndwi(green, nir)
        np.testing.assert_allclose(values[:2], [0.5, -0.5], atol=1e-6)
        self.assertTrue(np.isnan(values[2]))

    def test_mndwi_and_threshold(self) -> None:
        green = np.asarray([0.8, 0.2], dtype=np.float32)
        swir = np.asarray([0.2, 0.8], dtype=np.float32)
        np.testing.assert_array_equal(threshold_water(mndwi(green, swir)), [True, False])


if __name__ == "__main__":
    unittest.main()

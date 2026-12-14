from __future__ import annotations

import numpy as np
import pytest

from hydroshield.pipelines.prepare_satellite_context import (
    apply_scale_offset,
    valid_scl_mask,
)


def test_scl_quality_mask_excludes_no_data_cloud_shadow_cirrus_and_snow() -> None:
    classes = np.asarray([[0, 2, 3, 4], [6, 8, 10, 11]], dtype=np.float32)
    result = valid_scl_mask(classes)
    assert result.tolist() == [
        [False, True, False, True],
        [True, False, False, False],
    ]


def test_scale_offset_preserves_missingness() -> None:
    result = apply_scale_offset(
        np.asarray([0.0, 1000.0, np.nan], dtype=np.float32),
        scale=0.0001,
        offset=-0.1,
    )
    assert result[:2].tolist() == pytest.approx([-0.1, 0.0], abs=1e-7)
    assert np.isnan(result[2])

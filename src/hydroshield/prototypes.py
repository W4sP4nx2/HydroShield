"""Compatibility imports. New code uses hydroshield.models.prototypes."""

from hydroshield.models.prototypes import (
    Metric,
    PrototypeModel,
    l2_normalize,
    sample_support_indices,
)

__all__ = ["Metric", "l2_normalize", "PrototypeModel", "sample_support_indices"]

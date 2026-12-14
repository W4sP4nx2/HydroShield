"""Compatibility imports. New code uses hydroshield.models.ensemble."""

from hydroshield.models.ensemble import (
    EnsembleDecision,
    fit_temperature,
    make_decisions,
    softmax,
    weighted_soft_vote,
)

__all__ = ["softmax", "fit_temperature", "weighted_soft_vote", "EnsembleDecision", "make_decisions"]

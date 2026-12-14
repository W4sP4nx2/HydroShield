"""Compatibility imports. New code uses hydroshield.models.backbones."""

from hydroshield.models.backbones import (
    SUPPORTED_TORCHVISION_BACKBONES,
    BackboneBundle,
    build_torchvision_backbone,
    flatten_features,
)

__all__ = [
    "SUPPORTED_TORCHVISION_BACKBONES",
    "BackboneBundle",
    "build_torchvision_backbone",
    "flatten_features",
]

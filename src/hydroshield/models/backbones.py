from __future__ import annotations

from dataclasses import dataclass

import torch
from torch import nn

SUPPORTED_TORCHVISION_BACKBONES = (
    "efficientnet_v2_s",
    "resnet50",
    "vgg16",
    "densenet121",
    "convnext_tiny",
)


@dataclass(frozen=True)
class BackboneBundle:
    model: nn.Module
    feature_dim: int


def build_torchvision_backbone(name: str, *, pretrained: bool = True) -> BackboneBundle:
    """Build one AutoLabeler-compatible torchvision feature extractor."""
    try:
        from torchvision import models
    except ImportError as exc:
        raise RuntimeError(
            "torchvision is required for torchvision backbones; install the project"
        ) from exc

    key = name.lower().replace("-", "_")
    if key == "efficientnetv2_s":
        key = "efficientnet_v2_s"

    if key == "efficientnet_v2_s":
        weights = models.EfficientNet_V2_S_Weights.DEFAULT if pretrained else None
        model = models.efficientnet_v2_s(weights=weights)
        feature_dim = int(model.classifier[1].in_features)
        model.classifier = nn.Identity()
    elif key == "resnet50":
        weights = models.ResNet50_Weights.DEFAULT if pretrained else None
        model = models.resnet50(weights=weights)
        feature_dim = int(model.fc.in_features)
        model.fc = nn.Identity()
    elif key == "vgg16":
        weights = models.VGG16_Weights.DEFAULT if pretrained else None
        model = models.vgg16(weights=weights)
        feature_dim = int(model.classifier[6].in_features)
        model.classifier[6] = nn.Identity()
    elif key == "densenet121":
        weights = models.DenseNet121_Weights.DEFAULT if pretrained else None
        model = models.densenet121(weights=weights)
        feature_dim = int(model.classifier.in_features)
        model.classifier = nn.Identity()
    elif key == "convnext_tiny":
        weights = models.ConvNeXt_Tiny_Weights.DEFAULT if pretrained else None
        model = models.convnext_tiny(weights=weights)
        feature_dim = int(model.classifier[2].in_features)
        model.classifier[2] = nn.Identity()
    else:
        raise ValueError(
            f"unsupported torchvision backbone {name!r}; "
            f"choose one of {SUPPORTED_TORCHVISION_BACKBONES}"
        )

    model.eval()
    for parameter in model.parameters():
        parameter.requires_grad_(False)
    return BackboneBundle(model=model, feature_dim=feature_dim)


def flatten_features(output: torch.Tensor) -> torch.Tensor:
    if output.ndim > 2:
        return torch.flatten(output, start_dim=1)
    return output

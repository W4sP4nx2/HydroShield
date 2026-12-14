"""Exact RGB fingerprints for exploratory and serving-aligned overlap checks."""

from hashlib import sha256
from struct import pack

from PIL import Image

from backend.app.vision.preprocess import bgr_to_rgb, decode_bgr_image


def native_rgb_sha256(rgb: Image.Image) -> str:
    """Hash width, height and native Pillow RGB bytes."""
    if rgb.mode != "RGB":
        raise ValueError("fingerprinting requires an RGB image")
    digest = sha256(pack(">II", *rgb.size))
    digest.update(rgb.tobytes())
    return digest.hexdigest()


def serving_rgb_sha256(data: bytes) -> str:
    """Hash the decoded RGB pixels before the serving resize and normalization."""
    rgb = bgr_to_rgb(decode_bgr_image(data))
    height, width = rgb.shape[:2]
    digest = sha256(pack(">II", width, height))
    digest.update(rgb.tobytes())
    return digest.hexdigest()

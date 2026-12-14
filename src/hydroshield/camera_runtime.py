"""Measure a camera runtime's local environment before loading ONNX."""

from hashlib import sha256
from importlib import metadata, resources
from pathlib import Path
import platform
import subprocess
import sys
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from hydroshield.vision_metrics import Sha256


RuntimeVersion = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^\S+$")]
SERVING_SOURCES = ("onnx_segmenter.py", "preprocess.py")


class VisionRuntimeIdentity(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    python_version: RuntimeVersion
    onnxruntime_version: RuntimeVersion
    opencv_version: RuntimeVersion
    numpy_version: RuntimeVersion
    serving_code_sha256: Sha256


def device_label() -> str:
    """Return the local OS release, architecture and available hardware model."""
    hardware = ""
    if sys.platform == "darwin":
        try:
            query = subprocess.run(
                ["/usr/sbin/sysctl", "-n", "hw.model"],
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("hardware model probe timed out") from exc
        if query.returncode == 0:
            hardware = " ".join(query.stdout.split())
    elif sys.platform.startswith("linux"):
        model_path = Path("/sys/devices/virtual/dmi/id/product_name")
        if model_path.is_file():
            hardware = " ".join(model_path.read_text(encoding="utf-8").split())
    label = " ".join(filter(None, (platform.system(), platform.release(), platform.machine(), hardware)))
    if not label:
        raise ValueError("local device label is unavailable")
    return label


def collect_runtime_identity() -> VisionRuntimeIdentity:
    try:
        sources = resources.files("backend.app.vision")
    except ImportError as exc:
        raise RuntimeError("camera serving source package is unavailable") from exc
    digest = sha256()
    for name in SERVING_SOURCES:
        digest.update(name.encode("ascii") + b"\0")
        digest.update(sha256(sources.joinpath(name).read_bytes()).digest())

    # Research environments can install two distributions sharing cv2 files.
    # Record the actual decoder version instead of guessing from package metadata.
    try:
        import cv2
    except ImportError as exc:
        raise RuntimeError("OpenCV could not be loaded") from exc

    return VisionRuntimeIdentity(
        python_version=platform.python_version(),
        onnxruntime_version=metadata.version("onnxruntime"),
        opencv_version=getattr(cv2, "__version__", None),
        numpy_version=metadata.version("numpy"),
        serving_code_sha256=digest.hexdigest(),
    )

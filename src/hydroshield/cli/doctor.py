from __future__ import annotations

import platform
import shutil
import subprocess
import sys

import torch

from hydroshield.device import choose_device


def main() -> None:
    print(f"Python: {sys.version.split()[0]}")
    print(f"Platform: {platform.platform()}")
    print(f"Architecture: {platform.machine()}")
    print(f"PyTorch: {torch.__version__}")
    print(f"MPS built: {torch.backends.mps.is_built()}")
    print(f"MPS available: {torch.backends.mps.is_available()}")
    print(f"Selected device: {choose_device()}")

    executable = shutil.which("ollama")
    if executable is None:
        print("Ollama: not found")
        return
    try:
        completed = subprocess.run(
            [executable, "list"], capture_output=True, text=True, timeout=5, check=False
        )
        status = "reachable" if completed.returncode == 0 else "installed, service unavailable"
    except (OSError, subprocess.TimeoutExpired):
        status = "installed, service unavailable"
    print(f"Ollama: {status}")


if __name__ == "__main__":
    main()

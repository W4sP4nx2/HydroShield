"""Offline native build. Neither HTTP requests nor workers compile code."""

import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from backend.cluster.regional_monitor import SOURCE, WORKER, fingerprint


def build(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as tmp:
        tests = Path(tmp) / "tests"
        out = Path(tmp) / WORKER.name
        cmd = ["rustc", "--edition=2024", str(SOURCE)]
        subprocess.run([*cmd, "--test", "-o", tests], check=True)
        subprocess.run([tests], check=True)
        subprocess.run([*cmd, "-O", "-o", out], check=True)
        pin = Path(tmp) / "build.json"
        pin.write_text(json.dumps(fingerprint(out)))
        out.replace(folder / WORKER.name)
        pin.replace(folder / "build.json")


if __name__ == "__main__":
    build(WORKER.parent)

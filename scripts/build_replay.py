"""Check, test and build the optional pinned local replay worker, offline."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from hydroshield.evaluation import replay_worker as worker  # noqa: E402


def write_contract(folder: Path) -> None:
    from hydroshield.evaluation.replay_contract import rust_source

    generated = folder / "contract.rs"
    if not generated.exists() or generated.read_text() != rust_source():
        generated.write_text(rust_source())

def main() -> None:
    write_contract(worker.CRATE / "src")
    version = worker.pinned_version()
    required = os.getenv("RUST_VERSION") or version
    current = subprocess.check_output(["rustc", "--version"], text=True, cwd=worker.CRATE).split()[1]
    if required != version or current != version:
        raise SystemExit(
            f"Expected RUST_VERSION and rustc {version}. Check src/replay-rs/rust-toolchain.toml."
        )
    env = dict(os.environ, CARGO_TARGET_DIR=str(worker.TARGET))
    for command in [
        ["fmt", "--check"],
        ["clippy", "--offline", "--locked", "--all-targets", "--", "-D", "warnings"],
        ["test", "--offline", "--locked"],
        ["build", "--release", "--locked", "--offline"],
    ]:
        subprocess.run(["cargo", *command], cwd=worker.CRATE, check=True, env=env)
    with NamedTemporaryFile(mode="w", dir=worker.TARGET, delete=False) as temp:
        json.dump(worker.fingerprint(), temp, sort_keys=True)
    Path(temp.name).replace(worker.MANIFEST)
    if not worker.available() or worker.windows(bytes([2, 2, 0, 1, 2]), 2) != bytes([2, 0, 0, 3]):
        raise SystemExit("Replay worker self-check failed")
    print(f"HydroShield replay worker ready on Rust {version}")


if __name__ == "__main__":
    main()

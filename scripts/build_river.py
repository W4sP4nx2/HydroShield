"""Test and build the local river worker offline. No dependency downloads."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.cluster import river_engine as river  # noqa: E402


async def check():
    async with river.Engine() as engine:
        live = await engine.read("LOAD 0 -10800:-60 -7200:-40 -3600:-20 0:0")
        if live.forecast != (18, 34, 48) or (await engine.read("AGE 7200")).status != "stale":
            raise SystemExit("River worker self-check failed")


def main():
    version = tomllib.loads((river.CRATE / "rust-toolchain.toml").read_text())["toolchain"]["channel"]
    rustc = subprocess.check_output(["rustc", "--version"], cwd=river.CRATE, text=True).split()[1]
    if rustc != version or (os.getenv("RUST_VERSION") or version) != version:
        raise SystemExit(f"River monitoring requires Rust {version}")
    env = dict(os.environ, CARGO_TARGET_DIR=str(river.TARGET))
    for command in [["fmt", "--check"], ["clippy", "--locked", "--offline", "--all-targets", "--", "-D", "warnings"],
                    ["test", "--locked", "--offline"], ["build", "--release", "--locked", "--offline"]]:
        subprocess.run(["cargo", *command], cwd=river.CRATE, env=env, check=True)
    with NamedTemporaryFile(mode="w", dir=river.TARGET, delete=False) as out:
        json.dump(river.fingerprint(), out)
    Path(out.name).replace(river.MANIFEST)
    asyncio.run(check())
    print(f"HydroShield river monitor ready on Rust {version}")


if __name__ == "__main__":
    main()

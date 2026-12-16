"""Upload the satellite model to Hugging Face and pin the exact version the product loads.

Without --upload it only lists what would be sent. To upload:
  .venv/bin/hf auth login
  .venv/bin/python scripts/publish_model.py --upload
The repository is private unless --public is given. A public page still needs the owner to approve each download. Satellite images are not uploaded.
NVIDIA's license allows noncommercial use only and must be included in full, so it is one of the files.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs/satellite_model.json"
PIN = ROOT / "configs/satellite_model.pin.json"  # Git ignores this file.
FILES = ("model.onnx", "README.md", "LICENSE")


def main() -> None:
    from huggingface_hub import HfApi, get_token, hf_hub_download

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", default="hydroshield-segformer-b0-water")
    parser.add_argument("--public", action="store_true")
    parser.add_argument("--upload", action="store_true", help="send the files; without it nothing leaves this computer")
    args = parser.parse_args()
    data = Path(os.getenv("HYDROSHIELD_DATA_DIR") or Path.home() / "Desktop/HydroShield-data")
    folder = data / "models/segformer-b0-sen1-optical-onnx-v1"
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    if sha256((folder / "model.onnx").read_bytes()).hexdigest() != config["sha256"]:
        sys.exit("The local model does not match configs/satellite_model.json.")
    if "NVIDIA Source Code License" not in (folder / "LICENSE").read_text(encoding="utf-8"):
        sys.exit("The model folder needs the full NVIDIA SegFormer license.")
    visibility = "public" if args.public else "private"
    if not args.upload:
        print(f"Dry run. Nothing was sent. --upload would create the {visibility} model {args.name} with:")
        for name in FILES:
            print(f"  {name}  {(folder / name).stat().st_size:,} bytes")
        return
    if not get_token():
        sys.exit("You are not signed in to Hugging Face. Run: .venv/bin/hf auth login")
    api = HfApi()
    repo = f"{api.whoami()['name']}/{args.name}"
    api.create_repo(repo, private=True, exist_ok=True)
    if args.public:
        # Turn on manual approval first, so the files are never open to everyone.
        api.update_repo_settings(repo, gated="manual")
        if api.model_info(repo).gated != "manual":
            sys.exit("Could not turn on manual approval, so nothing was made public.")
        api.update_repo_settings(repo, private=False)
    info = api.model_info(repo)
    if bool(info.private) == args.public:
        sys.exit(f"{repo} already exists with a different visibility. Change it on huggingface.co first.")
    commit = api.upload_folder(repo_id=repo, folder_path=folder, allow_patterns=list(FILES),
                               commit_message="Add research-only water segmentation model")
    stored = Path(hf_hub_download(repo, "model.onnx", revision=commit.oid, force_download=True))
    if sha256(stored.read_bytes()).hexdigest() != config["sha256"]:
        sys.exit("The uploaded model does not match the local model. Nothing was pinned.")
    PIN.write_text(json.dumps({"repo_id": repo, "revision": commit.oid}, indent=2) + "\n", encoding="utf-8")
    print(f"Uploaded {visibility} model {repo} at {commit.oid[:12]}.")
    print("The product now loads this exact version. Restart the demo to use it.")


if __name__ == "__main__":
    main()

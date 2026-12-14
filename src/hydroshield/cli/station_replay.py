"""Build both historical traces and evaluate a frozen model on an excluded site."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from hydroshield.cli.replay_intake import write_receipt


def build(data_root: Path, parent: Path, out: Path) -> Path:
    from hydroshield.evaluation.external_rise import evaluate

    if out.exists() or out.is_symlink():
        raise FileExistsError(out)
    with TemporaryDirectory(dir=out.parent, prefix=".station-") as tmp:
        scratch = Path(tmp)
        report, trace = evaluate(data_root, parent)
        write_receipt(scratch / "HydroShield-external-rise.json", report)
        (scratch / "HydroShield-station-replay.json").write_text(
            json.dumps(trace, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8",
        )
        if out.exists() or out.is_symlink():
            raise FileExistsError(out)
        scratch.rename(out)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--parent", type=Path, default=Path("outputs/HydroShield-rise-study.json"))
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    print(build(args.data_root, args.parent, args.destination))


if __name__ == "__main__":
    main()

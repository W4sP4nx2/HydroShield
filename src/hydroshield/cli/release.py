from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from hydroshield.readiness import assess_data_readiness
from hydroshield.release_bundle import (
    sign_bundle,
    validate_release_bundle,
    validate_release_candidate,
)
from hydroshield.reviewed_bundle import sha256_file
from hydroshield.vision_target_sources import TARGET_SOURCE_ROLES, assemble_target_validation


def _read_object(payload: bytes, path: Path) -> dict[str, Any]:
    value = json.loads(payload)
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def _key_from_env() -> bytes:
    value = os.getenv("HYDROSHIELD_RELEASE_HMAC_KEY", "")
    if not value:
        raise ValueError("HYDROSHIELD_RELEASE_HMAC_KEY is required")
    return value.encode("utf-8")


def _populate_artifact_hashes(payload: dict[str, Any], root: Path) -> None:
    artifacts = payload.get("artifacts")
    if not isinstance(artifacts, list):
        raise ValueError("release bundle requires an artifacts list")
    for artifact in artifacts:
        if not isinstance(artifact, dict) or not str(artifact.get("path", "")).strip():
            raise ValueError("release artifact entries require a path")
        path = (root / str(artifact["path"])).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError(f"release artifact is unavailable: {path}")
        actual = sha256_file(path)
        if artifact.get("sha256") not in (None, "AUTO", actual):
            raise ValueError(f"release artifact SHA-256 mismatch: {artifact.get('role')}")
        artifact["sha256"] = actual


def _write_new_json(output: Path, payload: dict[str, Any]) -> str:
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    with TemporaryDirectory(dir=output.parent, prefix=".release-") as staging:
        path = Path(staging) / "manifest.json"
        path.write_bytes(data)
        os.link(path, output)
    return hashlib.sha256(data).hexdigest()


def _unsigned_input(args: argparse.Namespace) -> tuple[bytes, dict[str, Any], Path]:
    root = args.input.resolve().parent
    if args.output.resolve().parent != root:
        raise ValueError("release output must stay beside its artifacts")
    payload = args.input.read_bytes()
    bundle = _read_object(payload, args.input)
    if "signature" in bundle:
        raise ValueError("release input must be unsigned")
    return payload, bundle, root


def _prepare(args: argparse.Namespace) -> None:
    _, bundle, root = _unsigned_input(args)
    _populate_artifact_hashes(bundle, root)
    digest = _write_new_json(args.output, bundle)
    print(json.dumps({"unsigned_manifest": str(args.output), "sha256": digest}))


def _sign(args: argparse.Namespace) -> None:
    payload, bundle, root = _unsigned_input(args)
    if hashlib.sha256(payload).hexdigest() != args.reviewed_sha256:
        raise ValueError("unsigned release differs from the reviewed SHA-256")
    validation = validate_release_candidate(
        bundle, root, allow_synthetic_vision=args.allow_synthetic_vision,
    )
    blockers = validation.blockers or validation.vision_blockers
    if blockers:
        raise ValueError("release cannot be signed: " + ", ".join(blockers))
    _write_new_json(args.output, sign_bundle(bundle, _key_from_env()))
    print(f"Wrote signed release bundle to {args.output}")


def _build_vision_target(args: argparse.Namespace) -> None:
    roles = (*TARGET_SOURCE_ROLES, "vision_calibration")
    paths = (args.acceptance, args.evaluation, args.parity, args.benchmark, args.calibration)
    target = assemble_target_validation({
        role: path.read_bytes() for role, path in zip(roles, paths, strict=True)
    })
    digest = _write_new_json(args.output, target.model_dump(mode="json"))
    print(json.dumps({
        "target_validation": str(args.output), "sha256": digest, "passes_limits": target.passed(),
    }))


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="HydroShield readiness and release tools")
    subparsers = parser.add_subparsers(dest="command", required=True)

    data = subparsers.add_parser("data", help="validate a data-readiness receipt")
    data.add_argument("--receipt", type=Path, required=True)

    prepare = subparsers.add_parser("prepare", help="freeze artifact hashes in a new unsigned manifest")
    prepare.add_argument("--input", type=Path, required=True)
    prepare.add_argument("--output", type=Path, required=True)

    target = subparsers.add_parser("build-vision-target", help="derive a target vision receipt from measured evidence")
    for name in ("acceptance", "evaluation", "parity", "benchmark", "calibration", "output"):
        target.add_argument(f"--{name}", type=Path, required=True)

    sign = subparsers.add_parser("sign", help="sign the exact reviewed release manifest")
    sign.add_argument("--input", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    sign.add_argument("--reviewed-sha256", required=True, help="SHA-256 from the owner's approval")

    verify = subparsers.add_parser("verify", help="verify a signed release and serving prerequisites")
    verify.add_argument("--bundle", type=Path, required=True)
    for command in (sign, verify):
        command.add_argument(
            "--allow-synthetic-vision", action="store_true",
            help="permit a release explicitly signed for generated-fixture rehearsal",
        )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    if args.command == "data":
        report = assess_data_readiness(_read_object(args.receipt.read_bytes(), args.receipt))
        print(json.dumps(report.to_dict(), indent=2, sort_keys=True))
        raise SystemExit(0 if report.ready else 1)

    try:
        if args.command == "prepare":
            _prepare(args)
            return
        if args.command == "build-vision-target":
            _build_vision_target(args)
            return
        if args.command == "sign":
            _sign(args)
            return
        validation = validate_release_bundle(
            args.bundle, _key_from_env(), allow_synthetic_vision=args.allow_synthetic_vision,
        )
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
    blockers = validation.blockers or validation.vision_blockers
    print(json.dumps({
        "ready": validation.ready and not blockers,
        "release_id": validation.release_id,
        "blockers": list(blockers),
    }, indent=2, sort_keys=True))
    raise SystemExit(1 if blockers or not validation.ready else 0)


if __name__ == "__main__":
    main()

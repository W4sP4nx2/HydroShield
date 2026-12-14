"""Compare verified native image and mask pixels for MaSTr cross-split candidates."""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
from io import BytesIO
import json
from pathlib import Path

import numpy as np

from hydroshield.data_contract import DataContract
from hydroshield.evaluation.camera_duplicate_evidence import compare_native_frames, read_native_frame
from hydroshield.evaluation.camera_split_plan import _connected_groups
from hydroshield.evaluation.camera_split_similarity import screen_split_similarity
from hydroshield.manifest import read_manifest, read_verified_manifest_file
from hydroshield.reviewed_bundle import sha256_file


def native_split_evidence(manifest_path: Path, contract_path: Path) -> dict:
    manifest_path = manifest_path.resolve()
    contract_sha = sha256_file(contract_path)
    mapping = DataContract.from_yaml(contract_path).mask_mappings["mastr1325"]
    ignore = mapping.output_ignore_value
    screen, _ = screen_split_similarity(manifest_path)
    if screen["datasets"] != ["mastr1325"]:
        raise ValueError("native split evidence expects a MaSTr1325 camera manifest")
    manifest_sha = screen["manifest_sha256"]
    index = read_manifest(BytesIO(
        read_verified_manifest_file(manifest_path, manifest_sha),
    )).set_index("sample_id", verify_integrity=True)

    @lru_cache(maxsize=64)
    def frame(sample_id):
        return read_native_frame(manifest_path, sample_id, index.loc[sample_id], mapping)

    components = _connected_groups(screen["pairs"])
    group_component = {
        group: component for component, groups in enumerate(components) for group in groups
    }
    by_component = defaultdict(list)
    split_counts = Counter()
    # The input order is deterministic. Sort each component by native RGB
    # difference so a reviewer can start with its closest verified pair.
    for screened in screen["pairs"]:
        left = frame(screened["left_id"])
        right = frame(screened["right_id"])
        measured = compare_native_frames(left, right, ignore)
        pair = {
            **screened, **measured,
            "ignore_status_changed_pixels": int(np.count_nonzero(
                (left.mask == ignore) != (right.mask == ignore)
            )),
        }
        by_component[group_component[screened["left_group"]]].append(pair)
        split_counts["/".join(sorted((screened["left_split"], screened["right_split"])))] += 1

    ranked_components = []
    for component, candidates in by_component.items():
        candidates.sort(key=lambda row: (row["rgb_mean_absolute_difference"], row["sample_ids"]))
        ranked_components.append({
            "group_ids": sorted(components[component]),
            "pairs": candidates,
        })
    ranked_components.sort(key=lambda item: (
        item["pairs"][0]["rgb_mean_absolute_difference"], item["pairs"][0]["sample_ids"],
    ))
    if sha256_file(manifest_path) != manifest_sha or sha256_file(contract_path) != contract_sha:
        raise ValueError("source manifest or label contract changed during the native audit")
    return {
        "schema_version": 1,
        "evidence_scope": "cross_split_candidate_native_pixel_comparison",
        "source_manifest_sha256": manifest_sha,
        "data_contract_sha256": contract_sha,
        "maximum_dhash_distance": screen["maximum_dhash_distance"],
        "cross_split_candidate_pairs": screen["cross_split_candidate_pairs"],
        "candidate_sample_counts_by_split": screen["candidate_sample_counts_by_split"],
        "candidate_pairs_by_split": dict(sorted(split_counts.items())),
        "component_count": len(ranked_components),
        "components": ranked_components,
        "method": (
            "Compare corresponding native pixels without alignment. Water-label disagreement uses "
            "only jointly valid pixels. Ignore-status changes use the full paired grid. Connected "
            "components organize screening evidence for review. Capture identity remains unverified."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output path")
    try:
        report = native_split_evidence(args.manifest, args.contract)
        payload = json.dumps(report, indent=2, allow_nan=False) + "\n"
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(payload)
    except (KeyError, OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Compared {report['cross_split_candidate_pairs']} cross-split pairs at native resolution.")


if __name__ == "__main__":
    main()

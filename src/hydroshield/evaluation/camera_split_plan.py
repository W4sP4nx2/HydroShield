"""Preview whole-group quarantine choices on a frozen camera manifest."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from hydroshield.evaluation.camera_split_similarity import ReviewFrame, screen_split_similarity


PRIORITIES = {
    "preserve_training": ("train", "calibration", "test"),
    "preserve_test": ("test", "calibration", "train"),
}


def _connected_groups(pairs: list[dict]) -> list[set[str]]:
    neighbors: dict[str, set[str]] = defaultdict(set)
    for pair in pairs:
        left, right = pair["left_group"], pair["right_group"]
        neighbors[left].add(right)
        neighbors[right].add(left)
    unvisited = set(neighbors)
    result = []
    while unvisited:
        first = min(unvisited)
        unvisited.remove(first)
        component = [first]
        for group in component:
            next_groups = neighbors[group] & unvisited
            unvisited.difference_update(next_groups)
            component.extend(sorted(next_groups))
        result.append(set(component))
    return result


def _split_counts(
    roles: dict[str, str], members: dict[str, list[str]], groups: set[str],
) -> dict:
    frame_counts: Counter[str] = Counter()
    group_counts: Counter[str] = Counter()
    for group in groups:
        split = roles[group]
        frame_counts[split] += len(members[group])
        group_counts[split] += 1
    return {
        role: {"frames": frame_counts[role], "groups": group_counts[role]}
        for role in PRIORITIES["preserve_training"]
    }


def _quarantine_preview(
    roles: dict[str, str],
    members: dict[str, list[str]],
    screened_pairs: list[dict],
    components: list[set[str]],
    priority: tuple[str, ...],
    distance_limit: int,
) -> dict:
    quarantine = set()
    for component in components:
        keep = min((roles[group] for group in component), key=priority.index)
        quarantine.update(group for group in component if roles[group] != keep)
    remaining_flags = Counter(
        pair["dhash_distance"] for pair in screened_pairs
        if pair["left_group"] not in quarantine and pair["right_group"] not in quarantine
    )
    if any(distance <= distance_limit for distance in remaining_flags):
        raise RuntimeError("quarantine preview retained a cross-split screening candidate")
    retained = _split_counts(roles, members, set(roles) - quarantine)
    return {
        "role_priority": list(priority),
        "retained": retained,
        "quarantined": _split_counts(roles, members, quarantine),
        "empty_roles": [role for role, counts in retained.items() if counts["frames"] == 0],
        "remaining_flagged_pairs_at_threshold": 0,
        "remaining_flagged_pairs_within_screen": sum(remaining_flags.values()),
        "quarantine_groups": [
            {"group_id": group, "split": roles[group], "sample_ids": sorted(members[group])}
            for group in sorted(quarantine)
        ],
    }


def plan_split_quarantine(screen: dict, frames: dict[str, ReviewFrame]) -> dict:
    roles: dict[str, str] = {}
    members: dict[str, list[str]] = defaultdict(list)
    for sample_id, frame in frames.items():
        if not frame.group_id:
            raise ValueError(f"split preview needs a frozen group ID for frame {sample_id}")
        if roles.setdefault(frame.group_id, frame.split) != frame.split:
            raise ValueError(f"frozen group already crosses split roles: {frame.group_id}")
        members[frame.group_id].append(sample_id)

    thresholds = []
    for distance in range(screen["maximum_dhash_distance"] + 1):
        pairs = [pair for pair in screen["pairs"] if pair["dhash_distance"] <= distance]
        components = _connected_groups(pairs)
        thresholds.append({
            "maximum_dhash_distance": distance,
            "cross_split_candidate_pairs": len(pairs),
            "components_with_cross_split_candidates": len(components),
            "largest_component_groups": max((len(group) for group in components), default=0),
            "largest_component_frames": max(
                (sum(len(members[group]) for group in component) for component in components),
                default=0,
            ),
            "profiles": {
                name: _quarantine_preview(roles, members, screen["pairs"], components, priority, distance)
                for name, priority in PRIORITIES.items()
            },
        })
    return {
        "schema_version": 1,
        "evidence_class": "split_repair_preview_for_review",
        "manifest_sha256": screen["manifest_sha256"],
        "datasets": screen["datasets"],
        "training_permitted": False,
        "input_split_counts": _split_counts(roles, members, set(roles)),
        "screen_maximum_dhash_distance": screen["maximum_dhash_distance"],
        "thresholds": thresholds,
        "claim_scope": "Image-only similarity and split sensitivity. Capture provenance requires separate evidence.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output path")
    try:
        screen, frames = screen_split_similarity(args.manifest)
        report = plan_split_quarantine(screen, frames)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(report, allow_nan=False, indent=2) + "\n")
    except (KeyError, OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Wrote read-only previews for {len(report['thresholds'])} thresholds.")


if __name__ == "__main__":
    main()

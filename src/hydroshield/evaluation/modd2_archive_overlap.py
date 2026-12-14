"""Screen the frozen camera archive indexes for exact JPEG candidates."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
import gzip
import json
from pathlib import Path
import re
from zipfile import ZipFile


CRC32 = re.compile(r"[0-9a-f]{8}")


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _read(path: Path) -> tuple[dict, str]:
    payload = path.read_bytes()
    return json.loads(payload), sha256(payload).hexdigest()


def screen(mastr_receipt: Path, mastr_zip: Path, modd_catalogue: Path, modd_pairs: Path) -> dict:
    receipt, receipt_sha = _read(mastr_receipt)
    catalogue, catalogue_sha = _read(modd_catalogue)
    archive_sha, pairs_sha = _digest(mastr_zip), _digest(modd_pairs)
    inventory = catalogue["pair_inventory"]
    if (
        receipt["dataset"] != "mastr1325" or receipt["archive_sha256"]["images"] != archive_sha
        or inventory["sha256"] != pairs_sha
    ):
        raise ValueError("input archives must match the pinned source evidence")

    by_signature: dict[tuple[str, int], list[str]] = defaultdict(list)
    with ZipFile(mastr_zip) as archive:
        jpegs = [member for member in archive.infolist() if Path(member.filename).suffix.lower() in {".jpg", ".jpeg"}]
    if len(jpegs) != 1325 or len({j.filename for j in jpegs}) != 1325:
        raise ValueError("expected the 1,325 unique MaSTr1325 publisher image entries")
    for member in jpegs:
        by_signature[(f"{member.CRC:08x}", member.file_size)].append(member.filename)

    planned = catalogue["pilot"]["selected_groups"]
    selected = {pair: group for group, value in planned.items() for pair in value["pair_ids"]}
    if len(selected) != catalogue["pilot"]["sample_count"]:
        raise ValueError("pilot pair IDs must be unique")
    checked: set[str] = set()
    seen: set[str] = set()
    gps: Counter[str] = Counter()
    candidates = []
    with gzip.open(modd_pairs, "rt", encoding="utf-8") as stream:
        for payload in stream:
            row = json.loads(payload)
            pair = row["pair_id"]
            if pair in seen:
                raise ValueError(f"duplicate MODD2 pair ID: {pair}")
            seen.add(pair)
            image = row["rectified_left_image"]
            signature = image["zip_crc32"], image["uncompressed_bytes"]
            if not CRC32.fullmatch(signature[0]) or type(signature[1]) is not int or signature[1] <= 0:
                raise ValueError(f"malformed ZIP member metadata for {pair}")
            hits = by_signature.get(signature, [])
            if hits:
                candidates.append({"modd2_pair_id": pair, "mastr_image_paths": sorted(hits),
                                   "zip_crc32": signature[0], "uncompressed_bytes": signature[1]})
            if pair in selected:
                group = selected[pair]
                if row["candidate_recording_group"] != group or not isinstance(row["has_gps_archive_member"], bool):
                    raise ValueError(f"frozen recording-group metadata differs for {pair}")
                checked.add(pair)
                gps[group] += int(row["has_gps_archive_member"])
    if checked != selected.keys() or len(seen) != inventory["rectified_left_pairs"]:
        raise ValueError("the expected catalogue and pilot roster must both be complete")

    return {
        "schema_version": 1,
        "status": "METADATA_SCREEN_ONLY",
        "source_sha256": {
            "mastr_source_receipt": receipt_sha, "mastr_images_zip": archive_sha,
            "modd2_catalogue": catalogue_sha, "modd2_pair_inventory": pairs_sha,
        },
        "mastr_source_images": len(jpegs),
        "modd2_rectified_left_images": len(seen),
        "archive_comparisons": len(jpegs) * len(seen),
        "pilot_comparisons": len(jpegs) * len(checked),
        "archive_candidates": candidates,
        "pilot_candidates": [entry for entry in candidates if entry["modd2_pair_id"] in selected],
        "pilot_groups": {
            group: {"frames": len(value["pair_ids"]), "gps_filename_matches": gps[group]}
            for group, value in sorted(planned.items())
        },
        "asset_terms": catalogue["dataset_asset_terms"],
        "capture_overlap_status": catalogue["independence"]["source_overlap_with_mastr1325"],
        "capture_time_utc": catalogue["independence"]["capture_time_utc"],
        "image_or_annotation_members_decoded": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("mastr-receipt", "mastr-zip", "modd-catalogue", "modd-pairs", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    report = screen(args.mastr_receipt, args.mastr_zip, args.modd_catalogue, args.modd_pairs)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()

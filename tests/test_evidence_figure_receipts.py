from copy import deepcopy
import json

import pytest

from hydroshield.cli.build_evidence_figures import _lakeice_reference
from hydroshield.evaluation.fixed_water_masks import FIXED_WATER_MASK_RULES
from hydroshield.evaluation.photi_lakeice_ade20k import CHECKPOINT, MODEL_FILES, REVISION, WATER_CLASSES
from hydroshield.evaluation.photi_lakeice_baselines import ARCHIVE_SHA256, PAIR_LIST_SHA256


@pytest.fixture
def receipts():
    rule_results = {name: {"dry_false_positive_frames": 0} for name in FIXED_WATER_MASK_RULES}
    cohort = {"scored_frames": 2, "rules": rule_results}
    fixed = {
        "schema_version": 1,
        "dataset": "Photi-LakeIce",
        "archive_sha256": ARCHIVE_SHA256,
        "fixed_pair_list_sha256": PAIR_LIST_SHA256,
        "claim_scope": "Noncommercial fixed-camera research fixture.",
        "palette_rgba": {},
        "label_policy": "Liquid water as foreground.",
        "dry_scene_false_positive_rule": "Any predicted water in a dry frame.",
        "dry_pixel_false_positive_rule": "Dry pixels predicted as water.",
        "rule_definitions": FIXED_WATER_MASK_RULES,
        "pooled": deepcopy(cohort),
        "camera_winters": [{"camera": "C1", "winter": "W1", **deepcopy(cohort)}],
    }
    reference = deepcopy(fixed)
    reference.update(
        evidence_class="published_model_noncommercial_reference",
        model={"id": CHECKPOINT, "revision": REVISION, "files_sha256": MODEL_FILES.copy()},
        water_classes={str(key): name for key, name in WATER_CLASSES.items()},
        rule_definitions={**FIXED_WATER_MASK_RULES, "model": "Published ADE20K checkpoint."},
    )
    for group in (reference["pooled"], *reference["camera_winters"]):
        group["rules"]["model"] = {"dry_false_positive_frames": 1}
    return fixed, reference


def test_accepts_the_pinned_reference_alone_or_with_matching_fixed_counts(receipts):
    fixed, reference = receipts
    data = json.dumps(reference).encode()
    assert _lakeice_reference(data, None) == reference
    assert _lakeice_reference(data, fixed) == reference


def test_refuses_a_different_checkpoint_revision(receipts):
    fixed, reference = receipts
    reference["model"]["revision"] = "different-revision"
    with pytest.raises(ValueError, match="pinned ADE20K checkpoint"):
        _lakeice_reference(json.dumps(reference).encode(), fixed)


def test_refuses_unequal_pair_digests(receipts):
    fixed, reference = receipts
    reference["fixed_pair_list_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="audited St. Moritz receipt"):
        _lakeice_reference(json.dumps(reference).encode(), fixed)


def test_refuses_different_fixed_rule_results(receipts):
    fixed, reference = receipts
    reference["pooled"]["rules"]["blue_dominance"]["dry_false_positive_frames"] = 1
    with pytest.raises(ValueError, match="receipts disagree"):
        _lakeice_reference(json.dumps(reference).encode(), fixed)


def test_refuses_different_camera_winter_support(receipts):
    fixed, reference = receipts
    reference["camera_winters"][0]["scored_frames"] += 1
    with pytest.raises(ValueError, match="receipts disagree"):
        _lakeice_reference(json.dumps(reference).encode(), fixed)

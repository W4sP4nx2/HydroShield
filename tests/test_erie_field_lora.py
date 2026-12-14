from datetime import date, timedelta
from hashlib import sha256
import json

import numpy as np
import pytest
import torch
from safetensors import safe_open
from safetensors.torch import load_file

from hydroshield.evaluation import lake_erie_chlorophyll_pilot
from hydroshield.evaluation.public_water_replay import field_cohorts
from hydroshield.pipelines import train_erie_field_lora as study


def observation(day="2018-08-20", site="WE2", role="development"):
    return {
        "record_id": f"{site}-{day}",
        "proposed_split": role,
        "site_id": site,
        "visit_group_id": day,
        "collected_at_utc": f"{day}T14:00:00+00:00",
        "field_measurements": {
            "turbidity": {"value": 8.0, "qualifier": "=", "unit": "NTU"},
            "ctd_temp": {"value": 21.0, "qualifier": "=", "unit": "degC"},
            "ctd_dissolved_oxygen": {"value": 6.5, "qualifier": "=", "unit": "mg/L"},
        },
        "laboratory_outcomes": {
            "extracted_chla": {"value": 20.055, "qualifier": "=", "unit": "ug/L"},
        },
    }


def inputs(rows):
    manifest = {
        "classification_label_support": {"threshold_ug_per_l": 20.055},
        "records": rows,
    }
    comparison = {
        "target_cutoff_ug_per_l": 20.055,
        "predictions": [{"visit_group_id": "2021-08-02"}],
        "manifest_sha256": "a" * 64,
    }
    return manifest, comparison


def test_complete_cases_preserve_local_days_cutoff_and_exclusions():
    exact = observation()
    # Just after midnight UTC is still the previous visit day in Michigan.
    exact["collected_at_utc"] = "2018-08-21T01:00:00+00:00"
    above = observation("2020-06-01")
    above["laboratory_outcomes"]["extracted_chla"]["value"] = 20.056
    missing = observation("2019-06-01")
    missing["field_measurements"]["ctd_temp"] = None
    censored = observation("2021-08-03", "WE6", "proposed_test")
    censored["laboratory_outcomes"]["extracted_chla"]["qualifier"] = "<"
    manifest, comparison = inputs([
        exact, above, missing, censored,
        observation("2021-08-02", "WE6", "proposed_test"),
        observation("2021-08-02", "WE9", "proposed_test"),
        observation("2017-04-25", "WE6", "proposed_test"),
        observation("2021-08-10", "WE2", "excluded_combination"),
        observation("2022-05-01", "WE9", "proposed_test"),
    ])
    cohorts, exclusions = field_cohorts(manifest, comparison)
    assert cohorts["base"][0]["target"] is False
    assert cohorts["base"][0]["values"] == [8.0, 21.0, 6.5]
    assert cohorts["adapt"][0]["target"] is True
    assert [row["date"] for row in cohorts["forward"]] == ["2022-05-01"]
    assert exclusions == {
        "base_missing_or_censored": 1, "forward_missing_or_censored": 1,
        "pre_development_year": 1, "prior_imagery_comparison_date": 2,
        "excluded_station_year": 1,
    }


@pytest.mark.parametrize("name, key, value", [
    ("turbidity", "unit", "FNU"),
    ("extracted_chla", "unit", "mg/L"),
    ("ctd_dissolved_oxygen", "value", -0.1),
    ("extracted_chla", "value", -1),
    ("turbidity", "value", False),
    ("ctd_temp", "value", float("nan")),
])
def test_rejects_invalid_field_or_assay(name, key, value):
    row = observation()
    section = "laboratory_outcomes" if name == "extracted_chla" else "field_measurements"
    row[section][name][key] = value
    with pytest.raises(ValueError, match="finite measurements|negative"):
        field_cohorts(*inputs([row]))


@pytest.mark.parametrize("clock", ["2018-08-20T14:00:00", "2018-08-20T01:00:00Z"])
def test_rejects_unzoned_or_different_local_day(clock):
    row = observation()
    row["collected_at_utc"] = clock
    with pytest.raises(ValueError, match="Sampling date"):
        field_cohorts(*inputs([row]))


def test_rejects_record_reuse_reserved_training_station_and_changed_cutoff():
    with pytest.raises(ValueError, match="Repeated NOAA"):
        field_cohorts(*inputs([observation(), observation()]))
    with pytest.raises(ValueError, match="Station or year"):
        field_cohorts(*inputs([observation(site="WE9")]))
    manifest, comparison = inputs([observation()])
    comparison["target_cutoff_ug_per_l"] = 21
    with pytest.raises(ValueError, match="threshold"):
        field_cohorts(manifest, comparison)


@pytest.fixture
def synthetic_study():
    # Preserve the frozen cohort sizes while keeping every input fully synthetic.
    rows = []
    for year, size, sites, split in (
        (2018, 198, ("WE2", "WE4"), "development"),
        (2020, 81, ("WE2", "WE4"), "development"),
        (2021, 67, ("WE6", "WE9"), "proposed_test"),
    ):
        for index in range(size):
            day = date(year, 4, 1) + timedelta(days=index // 2)
            row = observation(day.isoformat(), sites[index % 2], split)
            fields = row["field_measurements"]
            fields["turbidity"]["value"] = 5 + len(rows) / 100 + index % 17
            fields["ctd_temp"]["value"] = 15 + index % 9
            fields["ctd_dissolved_oxygen"]["value"] = 5 + index % 6
            row["laboratory_outcomes"]["extracted_chla"]["value"] = 25 if index % 17 > 8 else 7
            rows.append(row)
    return inputs(rows)


@pytest.mark.parametrize("key", ["id", "date", "values"])
def test_cross_partition_reuse_is_rejected(synthetic_study, key):
    cohorts, _ = field_cohorts(*synthetic_study)
    study._check_partitions(cohorts)
    cohorts["forward"][0][key] = cohorts["base"][0][key]
    with pytest.raises(ValueError, match=f"Cross-split overlap in {key}"):
        study._check_partitions(cohorts)


def test_nonfinite_training_input_stops_before_weight_update():
    model = study.FieldNetwork(torch.zeros(3), torch.ones(3))
    before = {k: v.clone() for k, v in model.state_dict().items()}
    rows = [{"values": [float("nan"), 24, 6], "target": True}]
    with pytest.raises((RuntimeError, ValueError), match="non-finite|finite loss"):
        study._fit(model, rows, 1)
    for key, original in before.items():
        assert torch.equal(original, model.state_dict()[key])


def test_equal_workload_comparison_withholds_ambiguous_top_rank():
    target = np.array([True, False, True])
    scores = {
        "logistic": np.array([0.6, 0.4, 0.3]),
        "lora": np.array([0.8, 0.8, 0.1]),
        "base": np.array([0.1, 0.9, 0.4]),
    }
    assert study._matched_review_counts(target, scores) == [
        {"review_count": 1, "higher_samples_captured": {"logistic": 1, "lora": None, "base": 0}},
        {"review_count": 2, "higher_samples_captured": {"logistic": 1, "lora": 1, "base": 1}},
    ]


def test_training_freezes_base_and_reloads_portable_adapter(synthetic_study, tmp_path, monkeypatch):
    monkeypatch.setattr(study, "verified_manifest", lambda _: synthetic_study)
    monkeypatch.setattr(study, "BASE_STEPS", 8)
    monkeypatch.setattr(study, "ADAPT_STEPS", 6)
    monkeypatch.setattr(lake_erie_chlorophyll_pilot, "BOOTSTRAP_REPLICATES", 10)
    report = study.train(tmp_path, tmp_path)
    assert report["status"] == "RESEARCH_ONLY"
    assert report["deployment_authorized"] is False
    assert report["adapter"]["trainable_parameters"] == 2 * 16 * study.RANK
    for phase in ("base", "adapter"):
        assert report[phase]["minimum_gradient_norm"] > 0
        assert report[phase]["final_loss"] < report[phase]["initial_loss"]

    base_path = tmp_path / "erie-base.safetensors"
    base_state = load_file(base_path)
    cohorts, _ = field_cohorts(*synthetic_study)
    early_x, _ = study._tensors(cohorts["base"])
    torch.testing.assert_close(base_state["mean"], early_x.mean(dim=0))
    torch.testing.assert_close(base_state["scale"], early_x.std(dim=0, unbiased=False))
    adapter_path = tmp_path / "erie-adapter.safetensors"
    with safe_open(adapter_path, framework="pt") as adapter:
        metadata = json.loads(adapter.metadata()["transfer"])
        assert metadata["base_sha256"] == sha256(base_path.read_bytes()).hexdigest()
        assert metadata["rank"] == study.RANK
        assert set(adapter.keys()) == {"hidden.lora_down.weight", "hidden.lora_up.weight"}
        assert torch.count_nonzero(adapter.get_tensor("hidden.lora_up.weight")) > 0

    base = study.FieldNetwork(torch.zeros(3), torch.ones(3))
    base.load_state_dict(base_state)
    restored = study._adapt(base)
    assert {k for k, p in restored.named_parameters() if p.requires_grad} == set(load_file(adapter_path))
    restored.load_state_dict({**restored.state_dict(), **load_file(adapter_path)})
    held_x, _ = study._tensors(cohorts["forward"])
    assert not np.array_equal(study._probabilities(restored, held_x), study._probabilities(base, held_x))
    assert report["onnx"]["samples"] == len(held_x)
    assert report["onnx"]["maximum_absolute_error"] <= study.ONNX_TOLERANCE
    assert report["onnx"]["changed_classifications"] == 0

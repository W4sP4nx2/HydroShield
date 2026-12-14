"""Pydantic validation for the HydroShield thesis citation register."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


class ClimateAdaptationCitation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    arxiv_id: str = Field(pattern=r"^[0-9]{4}\.[0-9]{5}$")
    version: str = Field(pattern=r"^v[1-9][0-9]*$")
    title: str = Field(min_length=1, max_length=240)
    authors: tuple[str, ...] = Field(min_length=1)
    submitted_on: date
    arxiv_url: HttpUrl
    key_resource: bool
    use_category: Literal[
        "PRIMARY_CLIMATE_ADAPTATION_METHOD_ANCHOR",
        "GOVERNANCE_AND_AUTONOMY_BOUNDARY",
        "UNCERTAINTY_AND_EXPLAINABILITY_METHOD",
        "RESPONSIBLE_COMPUTE_CONTEXT",
        "TEMPORAL_GENERALIZATION_METHOD",
        "DATA_QUANTITY_AND_SHIFT_METHOD",
        "FUTURE_FORECAST_OPTIMIZE_CONTEXT",
        "SIMULATOR_ERROR_BOUNDARY",
        "INTERPRETABLE_OPERATION_MODE_CONTEXT",
    ]
    hydroshield_use: str = Field(min_length=1, max_length=800)
    transfer_boundary: str = Field(min_length=1, max_length=800)

    @model_validator(mode="after")
    def bind_url_to_id(self) -> "ClimateAdaptationCitation":
        if str(self.arxiv_url).rstrip("/") != f"https://arxiv.org/abs/{self.arxiv_id}":
            raise ValueError("arXiv URL must match arXiv ID")
        return self


class ClimateAdaptationCitationRegister(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    register_id: Literal["hydroshield-climate-adaptation-ai-v1"]
    verified_on: date
    verification_authority: Literal["arxiv.org abstract records"]
    primary_anchor_id: Literal["2603.06278"]
    claim_ceiling: str = Field(min_length=1, max_length=600)
    records: tuple[ClimateAdaptationCitation, ...]

    @model_validator(mode="after")
    def require_frozen_register(self) -> "ClimateAdaptationCitationRegister":
        expected_ids = {
            "2610.08819",
            "2601.18897",
            "2606.21760",
            "2506.22461",
            "2412.14030",
            "2404.14635",
            "2403.15091",
            "2506.05958",
            "2304.03271",
            "2603.06278",
        }
        record_ids = [record.arxiv_id for record in self.records]
        if len(record_ids) != len(expected_ids) or set(record_ids) != expected_ids:
            raise ValueError(
                "citation register must contain the ten verified papers once"
            )
        key_ids = {record.arxiv_id for record in self.records if record.key_resource}
        if key_ids != {"2603.06278", "2610.08819", "2601.18897"}:
            raise ValueError("the three thesis key resources must be explicit")
        anchor = next(
            record
            for record in self.records
            if record.arxiv_id == self.primary_anchor_id
        )
        if anchor.use_category != "PRIMARY_CLIMATE_ADAPTATION_METHOD_ANCHOR":
            raise ValueError("primary anchor has the wrong methodology role")
        return self


def load_climate_adaptation_citations(
    path: Path,
) -> ClimateAdaptationCitationRegister:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("citation register must be a YAML object")
    return ClimateAdaptationCitationRegister.model_validate(payload)

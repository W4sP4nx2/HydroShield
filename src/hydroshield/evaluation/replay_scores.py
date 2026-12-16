"""Scores for an offline replay of one data source. They describe a signal for a person to review.

No score is a compliance, contamination or health result, and none is shown as an index. People see three states only.
"""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from pathlib import Path
from typing import Literal

import numpy as np
import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

BANDS = Path(__file__).resolve().parents[3] / "configs/site_bands.yaml"
EXCURSION = "Excursion outside site-supplied bands, route for human review"
HUBER_DELTA = 1.345  # The usual choice: 95% efficient when the noise is normal. Not a site tolerance.


class ReviewState(StrEnum):
    NORMAL = "Normal"
    REVIEW = "Needs human review"
    DEGRADED = "Sensor degraded"


class BandsNotSupplied(ValueError):
    """The site has not given its limits, so there is nothing to score against."""


class Band(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    unit: str = Field(min_length=1)
    penalty: Literal["two_sided", "one_sided_high"]
    lower: float | None = None
    upper: float | None = None

    @model_validator(mode="after")
    def sides(self):
        if self.penalty == "one_sided_high" and self.lower is not None:
            raise ValueError("A one-sided band has no lower limit.")
        if self.lower is not None and self.upper is not None and self.lower >= self.upper:
            raise ValueError("The lower limit must be below the upper limit.")
        return self

    @property
    def supplied(self) -> bool:
        return self.upper is not None and (self.penalty == "one_sided_high" or self.lower is not None)


class SiteBands(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal[1]
    site_id: str | None
    basis_document: str | None
    sources: dict[str, dict[str, Band]]

    @model_validator(mode="after")
    def basis(self):
        given = any(band.lower is not None or band.upper is not None for bands in self.sources.values() for band in bands.values())
        if given and not (self.site_id and self.basis_document):
            raise ValueError("Limits need the site and the document they come from.")
        return self


def load_bands(path: Path = BANDS) -> SiteBands:
    return SiteBands.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def excursion(values: np.ndarray, band: Band) -> np.ndarray:
    """How far each reading lies outside the site's band, in the signal's own unit. Inside the band it is 0."""
    if not band.supplied:
        raise BandsNotSupplied("The site has not supplied this band.")
    values = np.asarray(values, dtype=float)
    above = np.maximum(values - band.upper, 0)
    return above if band.penalty == "one_sided_high" else np.maximum(above, np.maximum(band.lower - values, 0))


def largest_deviation(scaled: np.ndarray) -> np.ndarray:
    return np.max(np.abs(scaled), axis=1)


def rmse(scaled: np.ndarray) -> float:
    """One number that describes how far a period lies from the normal fit. It is not a control or energy measure."""
    return float(np.sqrt(np.mean(np.square(scaled))))


def weighted_mse(scaled: np.ndarray, channel_sources: Sequence[str]) -> np.ndarray:
    """Squared error of each hour, each channel weighted by 1 / its fit-period scale squared. One source only."""
    if len(set(channel_sources)) != 1 or len(channel_sources) != scaled.shape[1]:
        raise ValueError("Score one data source at a time. Sources are never joined into one table.")
    return np.mean(np.square(scaled), axis=1)


def huber(scaled: np.ndarray, delta: float = HUBER_DELTA) -> np.ndarray:
    """Squared near zero and linear further out, so one extreme channel does not decide the score alone."""
    size = np.abs(scaled)
    return np.mean(np.where(size <= delta, 0.5 * size**2, delta * (size - 0.5 * delta)), axis=1)


def review_states(readings: np.ndarray, confirmed: np.ndarray) -> list[ReviewState]:
    """Readings that cannot be used come first. A review needs the persistence rule to be met already."""
    usable = np.isfinite(readings).all(axis=1)
    return [ReviewState.DEGRADED if not good else ReviewState.REVIEW if flagged else ReviewState.NORMAL
            for good, flagged in zip(usable, confirmed, strict=True)]

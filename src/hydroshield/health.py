"""Health and readiness answers, shared by the dashboard and the agents. They carry no path, address or secret."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from hydroshield import __version__

BUILD = Path(__file__).resolve().parents[2] / "configs/build.json"
COMMIT = re.compile(r"[0-9a-f]{7,40}(-changed)?")
Service = Literal["dashboard", "agents"]


class HealthModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Health(HealthModel):
    """The process answers. Nothing else was checked."""

    status: Literal["ok"]
    service: Service
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    commit: str = Field(pattern=r"^([0-9a-f]{7,40}(-changed)?|unknown)$")


class Check(HealthModel):
    name: Literal["dashboard", "agents", "contracts", "hydro_search", "flood_model", "record_store", "model_service"]
    ready: bool
    required: bool
    detail: str = Field(min_length=1, max_length=200)


class Readiness(HealthModel):
    status: Literal["READY", "NOT_READY"]
    service: Service
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    commit: str = Field(pattern=r"^([0-9a-f]{7,40}(-changed)?|unknown)$")
    checks: list[Check] = Field(min_length=1)

    @model_validator(mode="after")
    def matches_checks(self):
        if (self.status == "READY") != all(item.ready for item in self.checks if item.required):
            raise ValueError("The status must match the required checks.")
        return self


def commit() -> str:
    """The launcher or the build records the Git commit. Any other value is reported as unknown."""
    value = os.getenv("HYDROSHIELD_COMMIT")
    if value is None:
        try:
            value = json.loads(BUILD.read_text(encoding="utf-8"))["commit"]
        except (OSError, ValueError, KeyError, TypeError):
            value = ""
    return value if isinstance(value, str) and COMMIT.fullmatch(value) else "unknown"


def health(service: Service) -> Health:
    return Health(status="ok", service=service, version=__version__, commit=commit())


def check(name: str, test: Callable[[], str], failure: str, *, required: bool = True) -> Check:
    """Run one test. It returns a short detail, or raises. The error itself is never shown."""
    try:
        return Check(name=name, ready=True, required=required, detail=test())
    except Exception:
        return Check(name=name, ready=False, required=required, detail=failure)


def readiness(service: Service, checks: Iterable[Check]) -> Readiness:
    checks = list(checks)
    ready = all(item.ready for item in checks if item.required)
    return Readiness(status="READY" if ready else "NOT_READY", service=service, version=__version__,
                     commit=commit(), checks=checks)

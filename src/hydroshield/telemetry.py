from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Iterable, Mapping

import math


SUPPORTED_SOURCES = frozenset({"iot", "scada"})


@dataclass(frozen=True)
class RobustRule:
    rule_id: str
    source_kind: str
    jurisdiction: str
    basin_id: str
    station_id: str
    measurement: str
    unit: str
    baseline_median: float
    baseline_mad: float
    robust_z_threshold: float
    required_observations: int = 1
    minimum_breaches: int = 1
    lower_limit: float | None = None
    upper_limit: float | None = None
    absolute_delta_threshold: float | None = None

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "RobustRule":
        rule = cls(
            rule_id=str(payload["rule_id"]),
            source_kind=str(payload["source_kind"]),
            jurisdiction=str(payload["jurisdiction"]),
            basin_id=str(payload["basin_id"]),
            station_id=str(payload["station_id"]),
            measurement=str(payload["measurement"]),
            unit=str(payload["unit"]),
            baseline_median=float(payload["baseline_median"]),
            baseline_mad=float(payload["baseline_mad"]),
            robust_z_threshold=float(payload["robust_z_threshold"]),
            required_observations=int(payload.get("required_observations", 1)),
            minimum_breaches=int(payload.get("minimum_breaches", 1)),
            lower_limit=_optional_float(payload.get("lower_limit")),
            upper_limit=_optional_float(payload.get("upper_limit")),
            absolute_delta_threshold=_optional_float(
                payload.get("absolute_delta_threshold")
            ),
        )
        rule.validate()
        return rule

    def validate(self) -> None:
        text_fields = (
            self.rule_id,
            self.source_kind,
            self.jurisdiction,
            self.basin_id,
            self.station_id,
            self.measurement,
            self.unit,
        )
        if any(not value.strip() for value in text_fields):
            raise ValueError("robust rule identifiers and unit must be non-empty")
        if self.source_kind not in SUPPORTED_SOURCES:
            raise ValueError("robust rules support only iot and scada sources")
        numeric = (
            self.baseline_median,
            self.baseline_mad,
            self.robust_z_threshold,
        )
        if any(not math.isfinite(value) for value in numeric):
            raise ValueError("robust rule values must be finite")
        if self.baseline_mad < 0 or self.robust_z_threshold <= 0:
            raise ValueError("MAD must be non-negative and z threshold positive")
        if self.required_observations < 1:
            raise ValueError("required_observations must be positive")
        if not 1 <= self.minimum_breaches <= self.required_observations:
            raise ValueError("minimum_breaches must fit the observation window")
        if self.lower_limit is not None and self.upper_limit is not None:
            if self.lower_limit >= self.upper_limit:
                raise ValueError("lower_limit must be below upper_limit")
        if self.baseline_mad == 0 and self.absolute_delta_threshold is None:
            if self.lower_limit is None and self.upper_limit is None:
                raise ValueError(
                    "zero-MAD rules require an absolute delta or an operating limit"
                )


@dataclass(frozen=True)
class RuleFinding:
    rule_id: str
    source_kind: str
    measurement: str
    unit: str
    observations: int
    breaches: int
    triggered: bool
    trigger_record_ids: tuple[str, ...]
    maximum_absolute_robust_z: float | None
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_rules(payload: Mapping[str, Any]) -> tuple[RobustRule, ...]:
    if payload.get("schema_version") != 1:
        raise ValueError("unsupported robust-rules schema version")
    rules = payload.get("rules")
    if not isinstance(rules, list) or not rules:
        raise ValueError("robust-rules artifact requires a non-empty rules list")
    parsed = tuple(RobustRule.from_mapping(item) for item in rules)
    identifiers = [rule.rule_id for rule in parsed]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("rule IDs must be unique")
    return parsed


def evaluate_rules(
    records: Iterable[Mapping[str, Any]],
    rules: Iterable[RobustRule],
) -> tuple[RuleFinding, ...]:
    record_list = list(records)
    findings = []
    for rule in rules:
        matching = [record for record in record_list if _matches(record, rule)]
        breaches: list[str] = []
        robust_scores: list[float] = []
        for record in matching:
            value = float(record["value"])
            if not math.isfinite(value):
                continue
            robust_z = _robust_z(value, rule)
            if robust_z is not None:
                robust_scores.append(abs(robust_z))
            if _breaches(value, robust_z, rule):
                breaches.append(str(record["record_id"]))
        enough_observations = len(matching) >= rule.required_observations
        triggered = enough_observations and len(breaches) >= rule.minimum_breaches
        reason = (
            "threshold persistence satisfied"
            if triggered
            else "insufficient observations"
            if not enough_observations
            else "threshold persistence not satisfied"
        )
        findings.append(
            RuleFinding(
                rule_id=rule.rule_id,
                source_kind=rule.source_kind,
                measurement=rule.measurement,
                unit=rule.unit,
                observations=len(matching),
                breaches=len(breaches),
                triggered=triggered,
                trigger_record_ids=tuple(breaches),
                maximum_absolute_robust_z=max(robust_scores) if robust_scores else None,
                reason=reason,
            )
        )
    return tuple(findings)


def _matches(record: Mapping[str, Any], rule: RobustRule) -> bool:
    measurement = (
        record.get("measurement_name")
        if rule.source_kind == "iot"
        else record.get("tag_name")
    )
    return bool(
        record.get("source_kind") == rule.source_kind
        and (rule.source_kind != "scada" or record.get("value_type") == "number")
        and record.get("quality_status") == "valid"
        and record.get("jurisdiction") == rule.jurisdiction
        and record.get("basin_id") == rule.basin_id
        and record.get("station_id") == rule.station_id
        and str(measurement) == rule.measurement
        and record.get("unit") == rule.unit
    )


def _robust_z(value: float, rule: RobustRule) -> float | None:
    if rule.baseline_mad == 0:
        return None
    return (value - rule.baseline_median) / (1.4826 * rule.baseline_mad)


def _breaches(value: float, robust_z: float | None, rule: RobustRule) -> bool:
    operating_breach = bool(
        (rule.lower_limit is not None and value < rule.lower_limit)
        or (rule.upper_limit is not None and value > rule.upper_limit)
    )
    robust_breach = bool(
        robust_z is not None and abs(robust_z) >= rule.robust_z_threshold
    )
    absolute_breach = bool(
        rule.absolute_delta_threshold is not None
        and abs(value - rule.baseline_median) >= rule.absolute_delta_threshold
    )
    return operating_breach or robust_breach or absolute_breach


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    converted = float(value)
    if not math.isfinite(converted):
        raise ValueError("optional rule values must be finite")
    return converted

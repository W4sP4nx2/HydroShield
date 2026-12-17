"""Two synthetic risk signals: a rising river, and a disinfectant dip with customer complaints. Neither is ever a finding.

Each case starts on hold. Only evidence that this demo does not have, a field check or a laboratory result, could change that.
The limits are invented. A site supplies its own in configs/site_bands.yaml.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from hydroshield.research_runs import receipt_digest

RIVER_BAND, CHLORINE_BAND, COMPLAINTS = 2.40, 0.40, 3
MET = {"FLOOD-01": "The demo river rule is met. This is a flood signal, not a confirmed flood, so the case stays on hold for a field check.",
       "WATER-01": "The demo rule for a water signal is met. The cause is unknown and no laboratory result exists, so the case stays on hold."}
NOT_MET = "The demo rule for this signal is not met. The case stays on hold until a person has looked at it."


@dataclass(frozen=True)
class Signal:
    case_id: str
    at: str
    readings: tuple[tuple[str, float], ...]  # Time and value, five minutes apart.
    second: tuple[float, float]  # Satellite water extent before and now, in km2. Or usual and current complaints.
    place: str = "SYN-SITE"


SIGNALS = {item.case_id: item for item in (
    Signal("FLOOD-01", "2026-12-07T02:20:00Z", (("02:10", 2.18), ("02:15", 2.45), ("02:20", 2.62)), (1.2, 1.9), "SYN-RIVER-01"),
    Signal("WATER-01", "2026-12-08T14:10:00Z", (("14:00", 0.55), ("14:05", 0.31), ("14:10", 0.26)), (1, 5), "SYN-ZONE-03"))}


def is_met(signal: Signal) -> bool:
    """Two readings in a row past the band, and a second source that points the same way."""
    last = [value for _, value in signal.readings[-2:]]
    before, now = signal.second
    if signal.case_id == "FLOOD-01":
        return min(last) >= RIVER_BAND and now > before
    return max(last) < CHLORINE_BAND and now >= COMPLAINTS


def checks(signal: Signal) -> list[str]:
    """Each comparison that the rule makes, with its numbers."""
    river, (before, now) = signal.case_id == "FLOOD-01", signal.second
    lines = []
    for number, (_, value) in enumerate(signal.readings, 1):
        if river:
            lines.append(f"R{number}: {value:.2f} m is {'above' if value >= RIVER_BAND else 'below'} the {RIVER_BAND:.2f} m limit.")
        else:
            lines.append(f"R{number}: {value:.2f} mg/L is {'below' if value < CHLORINE_BAND else 'above'} the {CHLORINE_BAND:.2f} mg/L limit.")
    agrees = now > before if river else now >= COMPLAINTS
    lines.append(f"W1: water extent {before:g} to {now:g} km2." if river else f"W1: {now:g} complaints, and the rule needs {COMPLAINTS}.")
    return [*lines, f"The second source {'agrees' if agrees else 'does not agree'}.", f"The rule is {'met' if is_met(signal) else 'not met'}.", "Hold set."]


def packet(case_id: str, signal: Signal | None = None) -> dict:
    """The checked facts of one signal case, in the form every agent reads."""
    signal = signal or SIGNALS[case_id]
    river, (before, now) = case_id == "FLOOD-01", signal.second
    name, unit = ("River gauge", "m") if river else ("Online free chlorine", "mg/L")
    facts = {f"R{number}": f"{name} at {at} UTC read {value:.2f} {unit}." for number, (at, value) in enumerate(signal.readings, 1)}
    if river:
        facts["B1"] = f"The demo river band is {RIVER_BAND:.2f} m, for two readings in a row. It is a placeholder that the site must replace."
        facts["W1"] = f"Synthetic satellite water extent grew from {before:g} to {now:g} km2. No satellite method is approved."
    else:
        facts["B1"] = f"The demo chlorine band starts at {CHLORINE_BAND:.2f} mg/L. It is a placeholder that the site must replace."
        facts["W1"] = f"Customers in one zone reported {now:g} taste or odour complaints in two hours. The usual number is {before:g}."
        facts["L1"] = "No laboratory result exists yet."
    facts["C1"] = MET[case_id] if is_met(signal) else NOT_MET
    default = ("REQUEST_FIELD_CHECK" if river else "REQUEST_LAB_SAMPLE") if is_met(signal) else "REQUEST_MORE_EVIDENCE"
    return {"case_id": case_id, "state": "HELD", "facts": facts, "default_action": default,
            "allowed_actions": list(dict.fromkeys([default, "REQUEST_MORE_EVIDENCE"])),
            "evidence_sha256": receipt_digest({**asdict(signal), "readings": [list(row) for row in signal.readings],
                                               "second": list(signal.second), "facts": facts}), "data_class": "SYNTHETIC"}

"""Six small agents. Rules set the limits, the model chooses inside them, a person decides."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from uuid import uuid4

import httpx

from backend import signal_cases
from backend.intake_rehearsal import INTAKE_LIMIT, evaluated_cases

from .cache import ToolCache
from .contracts import EvidenceHandoff, ReadinessReport, VisionHandoff, checked, read
from .findings import findings
from .providers import Providers
from .satellite import ModelUnavailable, SatelliteModel
from .tool_agents import ToolAgents


class AgentInputError(ValueError):
    """Invalid caller input."""


def evidence_agent(case_id: str, cases: dict[str, dict] | None = None) -> dict:
    if case_id in signal_cases.SIGNALS:
        return checked(EvidenceHandoff, signal_cases.packet(case_id))
    case = (evaluated_cases() if cases is None else cases).get(case_id)
    if case is None:
        raise AgentInputError("Unknown case.")
    health, lab = case["sensor_health"], case["laboratory_result"]
    readings = {row["observed_at_utc"]: row for row in case["records"]}
    facts = {}
    for number, at in enumerate(case["expected_times"], 1):
        row, usable = readings.get(at), at not in case["missing_times"]
        facts[f"R{number}"] = (
            f"Scheduled turbidity at {at[11:16]} UTC was {row['value']:g} NTU ({row['record_id']})." if row and usable
            else f"The scheduled {at[11:16]} UTC turbidity reading failed its quality check." if row
            else f"The scheduled {at[11:16]} UTC turbidity reading is missing."
        )
    age = health["age_minutes"]
    facts["S1"] = f"Sensor is {health['state']}. " + (
        "There was no usable reading at the decision. " if age is None
        else f"Last reading was {age:g} min old at the decision. ") + f"The limit is {health['max_age_minutes']} min."
    facts["L1"] = (
        f"Raw-water bench turbidity was {lab['result_value']:g} {lab['result_unit']}, "
        f"marked {lab['interpretation']}."
    )
    qualified = case["state"] == "QUALIFIED"
    facts["C1"] = (
        "The intake rule is met: two valid scheduled readings above 30 NTU." if qualified
        else "The intake rule is not met, so the case stays on hold."
    )
    # A feed fault needs a missing or old reading. Two good readings below the limit only need more evidence.
    default = ("REFER_WATER_QUALITY" if qualified else "CHECK_SENSOR_FEED"
               if case["missing_times"] or health["state"] != "CURRENT" else "REQUEST_MORE_EVIDENCE")
    return checked(EvidenceHandoff, {
        "case_id": case_id, "state": case["state"], "facts": facts,
        "default_action": default, "allowed_actions": list(dict.fromkeys([default, "REQUEST_MORE_EVIDENCE"])),
        "evidence_sha256": case["evidence_sha256"], "data_class": "SYNTHETIC",
    })


def rule_checks(case_id: str, packet: dict, cases: dict[str, dict]) -> list[str]:
    """What the fixed rule compared, with its numbers, for the agent conversation."""
    if case_id in signal_cases.SIGNALS:
        return signal_cases.checks(signal_cases.SIGNALS[case_id])
    if case_id.startswith("SAT-"):
        return [*(packet["facts"][name] for name in ("M1", "M2", "M3") if name in packet["facts"]), "Hold set."]
    case, limit = cases[case_id], INTAKE_LIMIT
    readings = {row["observed_at_utc"]: row["value"] for row in case["records"] if row["observed_at_utc"] not in case["missing_times"]}
    lines = [f"R{number}: {readings[at]:g} NTU is {'above' if readings[at] > limit else 'not above'} the {limit:g} NTU limit." if at in readings
             else f"R{number}: there is no usable reading." for number, at in enumerate(case["expected_times"], 1)]
    health = case["sensor_health"]
    if health["age_minutes"] is not None:
        lines.append(f"S1: the last reading is {health['age_minutes']:g} min old, and the limit is {health['max_age_minutes']} min.")
    met = case["state"] == "QUALIFIED"
    return [*lines, f"The rule is {'met' if met else 'not met'}.", "No hold set." if met else "Hold set."]


class Crew:
    def __init__(self, router: Providers, *, vision: httpx.Client | None = None,
                 satellite: SatelliteModel | None = None,
                 observe: Callable[[dict], None] = lambda event: None,
                 cases: Callable[[], dict[str, dict]] = evaluated_cases) -> None:
        self.router, self.ai, self.cache = router, ToolAgents(router, observe), ToolCache()
        self.satellite = satellite or SatelliteModel()
        self.vision_url = os.getenv("HYDROSHIELD_A2A_URL", "http://127.0.0.1:8765/edge/a2a/v1")
        # A hosted model service shares its status over HTTPS. Its A2A route answers local callers only.
        self.vision_status_url = os.getenv("HYDROSHIELD_VISION_STATUS_URL")
        self.camera_host = "Railway" if ".railway.app" in (self.vision_status_url or self.vision_url) else "this computer"
        self.vision = vision or httpx.Client(timeout=5, trust_env=False)
        self.cases = cases

    def check_case(self, case_id: str) -> None:
        if case_id.startswith("SAT-") or case_id in signal_cases.SIGNALS or case_id in self.cases():
            return
        raise AgentInputError("Unknown case.")

    def evidence_agent(self, case_id: str) -> dict:
        return evidence_agent(case_id, self.cases())

    def rule_checks(self, case_id: str, packet: dict) -> list[str]:
        return rule_checks(case_id, packet, {} if case_id.startswith("SAT-") or case_id in signal_cases.SIGNALS else self.cases())

    def findings(self, case_id: str, packet: dict) -> dict:
        return findings(case_id, packet, {} if case_id.startswith("SAT-") or case_id in signal_cases.SIGNALS else self.cases())

    def sources_disagree(self, case_id: str) -> bool:
        """The sensor is above the limit while the laboratory is not, or the other way round."""
        if case_id.startswith("SAT-") or case_id in signal_cases.SIGNALS:
            return False
        case = self.cases()[case_id]
        return (case["state"] == "QUALIFIED") != (case["laboratory_result"]["interpretation"] == "ABNORMAL")

    def preview(self, case_id: str) -> tuple[dict, bool]:
        """What the fixed rules already say, for the coordinator's plan."""
        return self.evidence_agent(case_id), self.sources_disagree(case_id)

    def _vision_status(self) -> dict:
        """Read the FastAPI model service: its public status route, or a real A2A 1.0 call."""
        if self.vision_status_url:
            from hydroshield import cluster
            if cluster.enabled() and self.vision_status_url in {
                "http://127.0.0.1:8871/edge/v1/vision/readiness", "http://127.0.0.1:8872/edge/v1/vision/readiness"
            }:
                # A readiness probe must never depend on the gateway that is probing it.
                reply = self.vision.get(self.vision_status_url, headers={"X-HS-Proxy": os.environ["HYDROSHIELD_PROXY_KEY"]})
            else:
                reply = self.vision.get(self.vision_status_url)
            reply.raise_for_status()
            return reply.json()
        headers = {"A2A-Version": "1.0", "Content-Type": "application/a2a+json"}
        if token := os.getenv("HYDROSHIELD_A2A_TOKEN"):
            headers["Authorization"] = f"Bearer {token}"
        message = {"messageId": uuid4().hex, "role": "ROLE_USER", "parts": [{"text": "vision-readiness"}]}
        reply = self.vision.post(
            f"{self.vision_url}/message:send", headers=headers, content=json.dumps({"message": message}))
        reply.raise_for_status()
        return reply.json()["message"]["parts"][0]["data"]

    def vision_agent(self) -> dict:
        try:
            # Short codes only: this text becomes a fact the AI reads.
            report = read(ReadinessReport, self._vision_status())
            status, blockers, basis = report.service_status, report.blockers, report.evidence_basis or "none"
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            return self.vision_unreachable()
        if basis == "synthetic_fixture":
            status = "SYNTHETIC_REHEARSAL"
        return self._vision(status, blockers, basis)

    def vision_unreachable(self) -> dict:
        return self._vision("UNREACHABLE", ["MODEL_SERVICE_UNAVAILABLE"], "none")

    def _vision(self, status: str, blockers: list[str], basis: str) -> dict:
        return checked(VisionHandoff, {
            "status": status, "blockers": blockers, "evidence_basis": basis,
            "fact": f"The camera model on {self.camera_host} reports {status}. No image is used in this case.",
        })

    def satellite_agent(self, scene_id: str) -> dict:
        try:
            # The same scene gives the same result. A live image that could not be fetched is tried again next time.
            packet = self.cache.remember("satellite", scene_id, lambda: self.satellite.evidence(scene_id),
                                         keep=lambda found: "saved copy instead" not in found["facts"]["S1"])
            return checked(EvidenceHandoff, packet)
        except ModelUnavailable as error:
            raise AgentInputError(str(error)) from None
        except ValueError:
            raise AgentInputError("Unknown scene.") from None

    def gather(self, case_id: str) -> tuple[dict, dict]:
        if case_id.startswith("SAT-"):
            evidence = self.satellite_agent(case_id)
            status = "RESEARCH_ONLY"
            evidence["facts"]["V1"] = f"The satellite flood model is {status}. It cannot release this hold."
            return checked(EvidenceHandoff, evidence), {"status": status, "blockers": ["MODEL_FAILED_PROMOTION"]}
        evidence, vision = self.evidence_agent(case_id), self.vision_agent()
        evidence["facts"]["V1"] = vision["fact"]
        return checked(EvidenceHandoff, evidence), vision

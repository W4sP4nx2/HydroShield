import unittest

from backend.app.rag.grounding_gate import run_audit_gate
from backend.app.schemas import EvidenceMatch, OperatorAlertCard, VisionResult

TELEMETRY = {"basin_id": "basin-a", "jurisdiction": "city-a"}


def vision(conformal_set=None) -> VisionResult:
    return VisionResult(
        water_fraction=0.7,
        water_probability=0.92,
        conformal_set=conformal_set or ["water"],
    )


def evidence(identifier="SOP-1", score=0.9) -> EvidenceMatch:
    return EvidenceMatch(
        id=identifier,
        score=score,
        basin_id="basin-a",
        jurisdiction="city-a",
        payload={
            "text": "Inspect gauge and notify the duty operator.",
            "allowed_actions": ["Inspect the gauge."],
        },
    )


def visual_evidence(score=0.9) -> EvidenceMatch:
    return EvidenceMatch(
        id="INCIDENT-1",
        score=score,
        basin_id="basin-a",
        jurisdiction="city-a",
        payload={"label": "turbid floodwater"},
    )


class FakeSynthesizer:
    def __init__(self, citation="SOP-1", fail=False):
        self.calls = 0
        self.citation = citation
        self.fail = fail

    async def synthesize(self, telemetry, sop_chunks, visual_matches):
        self.calls += 1
        if self.fail:
            raise RuntimeError("offline")
        return OperatorAlertCard(
            severity="WARNING",
            summary="Waterline change meets the retrieved SOP evidence.",
            cited_sop_ids=[self.citation],
            recommended_actions=["Inspect the gauge."],
        )


class AuditGateTests(unittest.IsolatedAsyncioTestCase):
    async def test_ambiguous_vision_never_calls_ollama(self):
        synth = FakeSynthesizer()
        result = await run_audit_gate(
            TELEMETRY,
            vision(["water", "non_water"]),
            [evidence()],
            [visual_evidence()],
            synth,
        )
        self.assertEqual(result.status, "NEEDS_HUMAN_REVIEW")
        self.assertEqual(synth.calls, 0)

    async def test_low_sop_score_never_calls_ollama(self):
        synth = FakeSynthesizer()
        result = await run_audit_gate(
            TELEMETRY,
            vision(),
            [evidence(score=0.2)],
            [visual_evidence()],
            synth,
            tau_rag=0.62,
        )
        self.assertEqual(result.status, "NEEDS_HUMAN_REVIEW")
        self.assertEqual(synth.calls, 0)

    async def test_verified_evidence_allows_grounded_card(self):
        synth = FakeSynthesizer()
        result = await run_audit_gate(
            TELEMETRY, vision(), [evidence()], [visual_evidence()], synth
        )
        self.assertEqual(result.status, "VERIFIED_ALERT")
        self.assertEqual(result.alert_card.cited_sop_ids, ["SOP-1"])
        self.assertEqual(synth.calls, 1)

    async def test_unknown_citation_is_rejected(self):
        synth = FakeSynthesizer(citation="MADE-UP")
        result = await run_audit_gate(
            TELEMETRY, vision(), [evidence()], [visual_evidence()], synth
        )
        self.assertEqual(result.status, "NEEDS_HUMAN_REVIEW")
        self.assertIsNone(result.alert_card)

    async def test_ollama_failure_degrades_to_review(self):
        result = await run_audit_gate(
            TELEMETRY,
            vision(),
            [evidence()],
            [visual_evidence()],
            FakeSynthesizer(fail=True),
        )
        self.assertEqual(result.status, "NEEDS_HUMAN_REVIEW")

    async def test_missing_visual_precedent_never_calls_ollama(self):
        synth = FakeSynthesizer()
        result = await run_audit_gate(
            TELEMETRY, vision(), [evidence()], [], synth
        )
        self.assertEqual(result.status, "NEEDS_HUMAN_REVIEW")
        self.assertEqual(synth.calls, 0)

    async def test_scope_mismatch_never_calls_ollama(self):
        synth = FakeSynthesizer()
        wrong_scope = evidence()
        wrong_scope.basin_id = "basin-b"
        result = await run_audit_gate(
            TELEMETRY, vision(), [wrong_scope], [visual_evidence()], synth
        )
        self.assertEqual(result.status, "NEEDS_HUMAN_REVIEW")
        self.assertEqual(synth.calls, 0)

    async def test_invented_action_is_rejected_even_with_valid_citation(self):
        synth = FakeSynthesizer()

        async def invented_action(*_):
            synth.calls += 1
            return OperatorAlertCard(
                severity="WARNING",
                summary="Scoped summary.",
                cited_sop_ids=["SOP-1"],
                recommended_actions=["Evacuate the basin."],
            )

        synth.synthesize = invented_action
        result = await run_audit_gate(
            TELEMETRY, vision(), [evidence()], [visual_evidence()], synth
        )
        self.assertEqual(result.status, "NEEDS_HUMAN_REVIEW")


if __name__ == "__main__":
    unittest.main()

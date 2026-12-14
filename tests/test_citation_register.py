from pathlib import Path

from hydroshield.citation_register import load_climate_adaptation_citations


REGISTER = Path("cites/climate_adaptation_ai.yaml")


def test_climate_adaptation_register_contains_verified_frozen_sources() -> None:
    register = load_climate_adaptation_citations(REGISTER)
    assert len(register.records) == 10
    assert register.primary_anchor_id == "2603.06278"
    assert {record.arxiv_id for record in register.records if record.key_resource} == {
        "2603.06278",
        "2610.08819",
        "2601.18897",
    }


def test_key_papers_preserve_hydroshield_runtime_boundaries() -> None:
    register = load_climate_adaptation_citations(REGISTER)
    by_id = {record.arxiv_id: record for record in register.records}
    assert "does not justify an RL agent" in by_id["2603.06278"].transfer_boundary
    assert (
        "outside HydroShield's read-only MVP" in by_id["2610.08819"].transfer_boundary
    )
    assert "not HydroShield's architecture" in by_id["2601.18897"].transfer_boundary
    assert "must not train" in by_id["2403.15091"].transfer_boundary

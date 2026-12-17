"""A hosted copy keeps only the last saved step of a run. A decision must still work on another copy, whichever engine reviewed the case."""

import pytest

pytest.importorskip("flask")
pytest.importorskip("google.adk")
pytest.importorskip("redis")
from backend.agents.flow import Flow  # noqa: E402
from tests.test_record_tables import FakeRedis, hosted  # noqa: E402
from tests.test_team import ENGINES, decide, run, talk  # noqa: E402


@pytest.mark.parametrize("case", ["INTAKE-01", "FLOOD-01", "WATER-01"])
@pytest.mark.parametrize("engine", ENGINES)
def test_a_person_can_decide_on_another_copy(tmp_path, monkeypatch, engine, case):
    redis = FakeRedis()
    first = hosted(tmp_path, monkeypatch, redis, "one")
    result = run(first, case, engine)
    second = hosted(tmp_path, monkeypatch, redis, "two", first.get_cookie("hydroshield_agents").value)
    reply = decide(second, result)
    assert reply.status_code == 200, reply.text
    assert reply.json["hold"] is result["hold"] and talk(first, result)["waiting"] is False
    assert decide(first, result).status_code == 409


@pytest.mark.parametrize("engine", ENGINES)
def test_no_step_runs_again_after_the_review(tmp_path, monkeypatch, engine):
    client = hosted(tmp_path, monkeypatch, FakeRedis(), "one")
    ran, step = [], Flow.step
    monkeypatch.setattr(Flow, "step", lambda self, name, *rest: ran.append(name) or step(self, name, *rest))
    result = run(client, "FLOOD-01", engine)
    assert decide(client, result).status_code == 200
    ran = [name for name in ran if name != "person"]  # The person step runs twice: to wait, then to record.
    assert len(ran) == len(set(ran)) and "plan" in ran

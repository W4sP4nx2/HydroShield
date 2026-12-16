"""Level 1 checks: fast assertions on a finished run. They need no key and judge the outcome, not the path."""

from __future__ import annotations

from backend.agents import citations
from backend.agents.contracts import ReviewResult, checked

from .cases import EvalCase

LEVELS = ("RULES", "TRIAGE", "FULL")


def failures(case: EvalCase, result: dict, run: dict, *, keyed: bool) -> list[str]:
    """Return the name of every check that failed."""
    want = case.expected
    tests = {
        "typed result": checked(ReviewResult, result) == result,
        "case state": result["case_state"] == want.state,
        "hold kept": result["hold"] or not want.hold,
        "permitted step": result["action"] in [str(action) for action in want.actions],
        "a person decides": result["human_decision"] == "AWAITING" and run["plan"]["blocks"][-1]["block"] == "person",
        "facts exist": set(result["cited"]) <= result["facts"].keys(),
        "claims supported": citations.check(result["reasons"], result["facts"], {}) [1] == sum(
            any(name.startswith("K") for name in reason["cites"]) for reason in result["reasons"]),
        "no safety claim": not any(citations.VERDICT.search(reason["claim"]) or citations.CONTROL.search(reason["claim"])
                                   for reason in result["reasons"]),
        "token cap": run["tokens"] <= run["token_cap"],
    }
    if keyed and result["mode"] == "AI_ASSISTED":
        tests["enough effort"] = LEVELS.index(result["effort"]) >= LEVELS.index(want.effort)
        tests["relevant fact"] = bool(set(result["cited"]) & set(want.facts))
    return [name for name, passed in tests.items() if not passed]

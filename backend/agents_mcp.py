"""HydroShield over MCP: read cases, run a review and find research. Decisions stay on the dashboard.

Talks to the local agent service. Start the demo first, then:
  python -m backend.agents_mcp            for a desktop client (stdio)
  python -m backend.agents_mcp --http     for a local client at http://127.0.0.1:8791/mcp
There is no tool to approve, reject or clear a hold.
"""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver.tools import Tool
from mcp.types import ToolAnnotations
from pydantic import Field

from hydroshield.roles import ROLES, Permission, RoleId
from hydroshield.sessions import ACCESS, ACCOUNTS

from backend.agents.contracts import (
    AGENTS, CONTRACTS, HANDOFFS, Action, CardFeed, CaseId, Contract, EvidenceHandoff, Receipt, ReviewId, ReviewResult,
    Role, Text, checked, describe, read)
from backend.agents.run_contracts import Passage, RunDetail
from backend.agents.scopes import scope_of
from backend.agents_proxy import agents_url
from backend.public_data import Discharge, PublicData, Results, SourceUnavailable
from backend.research_arxiv import Arxiv, ArxivUnavailable, ResearchResults

SCENARIOS = Path(__file__).resolve().parents[1] / "docs/SCENARIOS.md"
INSTRUCTIONS = (
    "HydroShield reviews synthetic water cases. These tools read cases, run a review and find research. No tool can "
    "approve, reject or clear a hold: a person does that on the dashboard. Never call water safe or unsafe. Results "
    "of search_research are outside papers, and get_river_discharge and count_turbidity_results are outside readings: "
    "neither is evidence about a case.")


class CaseList(Contract):
    cases: list[EvidenceHandoff]
    satellite_scenes: list[CaseId]


class ReviewRun(Contract):
    """A finished review that now waits for a person."""

    result: ReviewResult
    trace: RunDetail


class ScenarioResults(Contract):
    label: Literal["Demo scenarios, not an approved utility procedure"]
    passages: list[Passage]


class HandoffProposal(Contract):
    """A suggestion only. Nothing is sent or recorded."""

    trace_id: ReviewId
    case_id: CaseId
    action: Action
    proposed_role: Role
    hold: bool
    status: Literal["NEEDS_A_PERSON"]
    how_to_decide: Text


class Service:
    """The local agent service. The address must be a loopback one, and no key is read or sent."""

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        base = agents_url() or "http://127.0.0.1:8790"
        self.account = f"demo-{os.getenv('HYDROSHIELD_MCP_ROLE', '')}"
        self.role = ACCOUNTS.get(self.account, RoleId.EVERYONE)  # Only to refuse early. The service decides from its own signed token.
        self._client = httpx.Client(base_url=base, transport=transport, timeout=90, trust_env=False, headers={"Origin": base})

    def _sign_in(self) -> None:
        if self._client.post("/api/session", json={"account": self.account}).status_code != 200:
            raise ValueError("The HydroShield agent service did not accept this demo account.")

    def call(self, method: str, path: str, body: dict | None = None, **query: str) -> Any:
        if Permission.MCP not in ROLES[self.role].may:
            raise ValueError("Set HYDROSHIELD_MCP_ROLE to operator, analyst, supervisor or energy in your MCP settings.")
        try:
            if ACCESS not in self._client.cookies:  # First call, or the ten minutes are over.
                self._sign_in()
            reply = self._client.request(method, path, json=body, params=query)
            data = reply.json()
        except (httpx.HTTPError, ValueError):
            raise ValueError("The HydroShield agent service did not answer. Start the demo with scripts/run_demo.sh.") from None
        if reply.status_code != 200:
            raise ValueError(data.get("error") or "The request was refused.")
        return data


def _tools(service: Service, arxiv: Arxiv, public: PublicData) -> dict[str, tuple[Callable, str, bool]]:
    def list_cases() -> CaseList:
        """List the synthetic intake cases with their facts and state, and the satellite scenes."""
        state = service.call("GET", "/api/state")
        return read(CaseList, {"cases": state["cases"], "satellite_scenes": state["satellite"]["scenes"]})

    def get_case(case_id: CaseId) -> EvidenceHandoff:
        """Read one intake case: its facts, its hold state and the steps the rules permit."""
        found = next((item for item in service.call("GET", "/api/state")["cases"] if item["case_id"] == case_id), None)
        if found is None:
            raise ValueError("Unknown intake case. Use list_cases. Satellite scenes are read with run_review.")
        return read(EvidenceHandoff, found)

    def run_review(case_id: CaseId, question: Annotated[str, Field(max_length=300)] = "") -> ReviewRun:
        """Run the review agents on one case. Returns the plan, the steps, the suggested action and the trace ID. The run then waits for a person."""
        result = service.call("POST", "/api/review", {"case_id": case_id, "question": question})
        return read(ReviewRun, {"result": result, "trace": service.call("GET", f"/api/runs/{result['review_id']}")})

    def get_run(trace_id: ReviewId) -> RunDetail:
        """Read the trace of an earlier review: plan, steps, sources, tokens, and a person's decision if there is one."""
        return read(RunDetail, service.call("GET", f"/api/runs/{trace_id}"))

    def search_scenarios(query: Annotated[str, Field(min_length=1, max_length=300)]) -> ScenarioResults:
        """Search HydroShield's demo water scenarios and policies."""
        found = service.call("POST", "/api/hydro/search", {"q": query})["passages"]
        return read(ScenarioResults, {"label": "Demo scenarios, not an approved utility procedure",
                                      "passages": [{name: item[name] for name in ("source", "heading", "text")} for item in found]})

    def list_cards() -> CardFeed:
        """List what is waiting for a person."""
        return read(CardFeed, service.call("GET", "/api/cards"))

    def get_receipt(trace_id: ReviewId) -> Receipt:
        """Read the receipt of a person's decision on one review. Needs the supervisor role."""
        rows = service.call("GET", "/api/exports/receipts", format="json")["rows"]
        found = next((row for row in rows if row["review_id"] == trace_id), None)
        if found is None:
            raise ValueError("No person has decided this review yet.")
        return read(Receipt, {name: found[name] for name in Receipt.model_fields})

    def propose_handoff(trace_id: ReviewId) -> HandoffProposal:
        """Say who a reviewed case should go to. Nothing is sent: a person must approve it on the dashboard."""
        detail = get_run(trace_id)
        if detail.decision is not None:
            raise ValueError("A person has already decided this review. Use get_receipt.")
        action = str(detail.run.action)
        return read(HandoffProposal, {
            "trace_id": trace_id, "case_id": detail.run.case_id, "action": action, "proposed_role": HANDOFFS[action],
            "hold": detail.run.hold, "status": "NEEDS_A_PERSON", "how_to_decide": (
                "Open the dashboard, then Technical settings and Agentic actions. Find the run under Run history, open its steps and choose Open for a decision.")})

    def search_research(query: Annotated[str, Field(min_length=2, max_length=120)],
                        limit: Annotated[int, Field(ge=1, le=10)] = 5) -> ResearchResults:
        """Search arXiv for water research papers. Outside research for analysts. It never feeds a case or Hydro."""
        try:
            return read(ResearchResults, arxiv.search(query, limit))
        except ArxivUnavailable as error:
            raise ValueError(str(error)) from None

    def get_river_discharge() -> Discharge:
        """Today's river discharge forecast at one fixed site, from Open-Meteo (CC BY 4.0). Outside context, never case evidence."""
        try:
            return public.discharge()
        except SourceUnavailable as error:
            raise ValueError(str(error)) from None

    def count_turbidity_results() -> Results:
        """How many turbidity results the US Water Quality Portal holds for one fixed query. Outside context, never case evidence."""
        try:
            return public.turbidity()
        except SourceUnavailable as error:
            raise ValueError(str(error)) from None

    return {name: (work, title, changes) for name, work, title, changes in (
        ("list_cases", list_cases, "List cases", False), ("get_case", get_case, "Read a case", False),
        ("run_review", run_review, "Run a review", True), ("get_run", get_run, "Read a run", False),
        ("search_scenarios", search_scenarios, "Search the scenarios", False), ("list_cards", list_cards, "List open cards", False),
        ("get_receipt", get_receipt, "Read a receipt", False), ("propose_handoff", propose_handoff, "Propose a handoff", False),
        ("search_research", search_research, "Search arXiv", False),
        ("get_river_discharge", get_river_discharge, "Read a flood forecast", False),
        ("count_turbidity_results", count_turbidity_results, "Count turbidity results", False))}
OUTSIDE = {"search_research", "get_river_discharge", "count_turbidity_results"}


def _tool(name: str, work: Callable, title: str, changes: bool) -> Tool:
    tool = Tool.from_function(work, name=name, title=title, annotations=ToolAnnotations(
        readOnlyHint=not changes, destructiveHint=False, idempotentHint=not changes, openWorldHint=name in OUTSIDE))
    # The SDK ignores an unknown argument. Refuse it, as every HydroShield message does.
    tool.fn_metadata.arg_model.model_config["extra"] = "forbid"
    tool.fn_metadata.arg_model.model_rebuild(force=True)
    tool.parameters["additionalProperties"] = False
    return tool


def create_server(*, transport: httpx.BaseTransport | None = None, arxiv: Arxiv | None = None,
                  public: PublicData | None = None) -> MCPServer:
    tools = _tools(Service(transport), arxiv or Arxiv(), public or PublicData())
    server = MCPServer("HydroShield", instructions=INSTRUCTIONS, log_level="WARNING",
                       tools=[_tool(name, *spec) for name, spec in tools.items()])

    @server.resource("hydroshield://scenarios", mime_type="text/markdown")
    def scenarios() -> str:
        """Every demo water scenario and policy."""
        return SCENARIOS.read_text(encoding="utf-8")

    @server.resource("hydroshield://agents/{agent}", mime_type="application/json")
    def agent(agent: str) -> str:
        """What one review agent is for, what it reads and returns, and what it can never do."""
        if agent not in AGENTS:
            raise ValueError(f"Unknown agent. Choose one of: {', '.join(AGENTS)}.")
        return json.dumps(scope_of(agent))

    @server.resource("hydroshield://contracts", mime_type="application/json")
    def contracts() -> str:
        """The name of every typed message."""
        return json.dumps(list(CONTRACTS))

    @server.resource("hydroshield://contracts/{name}", mime_type="application/json")
    def contract(name: str) -> str:
        """One typed message: who sends it, its extra rule and its JSON Schema."""
        if name not in CONTRACTS:
            raise ValueError("Unknown contract.")
        return json.dumps(describe(name))

    @server.prompt(title="Review a water case")
    def review_case(case_id: str) -> str:
        """Review one case and prepare it for a person's decision."""
        checked(CaseRequest, {"case_id": case_id})
        return (f"Review case {case_id}. First call get_case (skip it for a SAT scene), then run_review. Explain the suggested "
                "step in plain words and cite the fact IDs. Copy numbers exactly and calculate none. If the case is on hold, "
                "say so and say what is missing. Then call propose_handoff and tell me how to decide on the dashboard. Do not "
                "say that anything was approved or sent, and do not judge whether water is safe.")

    return server


class CaseRequest(Contract):
    case_id: CaseId


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--http", action="store_true", help="serve http://127.0.0.1:8791/mcp instead of stdio")
    options = parser.parse_args()
    server = create_server()
    if options.http:
        server.run("streamable-http", host="127.0.0.1", port=int(os.getenv("HYDROSHIELD_MCP_PORT", "8791")))
    else:
        server.run()


if __name__ == "__main__":
    main()

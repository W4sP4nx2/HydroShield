# North Star and agentic review strategy

Status: public research phase, verified 2026-12-03

## North Star

HydroShield must make the next research decision more traceable without being
mistaken for an operational warning. A later, separately authorised operator
study may test faster acknowledgement with bounded false-review burden.

```mermaid
flowchart LR
    accTitle: HydroShield North Star from climate problem to bounded evidence
    accDescr: Flood and heavy-rainfall events create environmental and infrastructure pressure. The current technical problem is fragmented public evidence and unclear claim limits. HydroShield validates NASA GPM and Copernicus observations against a frozen event specification, reports evidence coverage and missing layers, and gives an executive four governance choices. A later separate authorised study may compare operator acknowledgement time and false-review burden. No current step issues warnings, detects contamination or proves climate impact.

    CLIMATE["Flood and heavy-rainfall pressure"] --> PROBLEM["Fragmented evidence<br/>and unclear claim limits"]
    PROBLEM --> INPUTS["Traceable NASA GPM<br/>and Copernicus Sentinel-1/2"]
    INPUTS --> CHECKS["Time, quality and<br/>provenance checks"]
    CHECKS --> VIEW["Executive evidence view<br/>coverage, gaps, assumptions"]
    VIEW --> DECISION{"Governance decision"}
    DECISION --> STOP["Stop or revise"]
    DECISION --> DISCOVERY["Approve bounded discovery"]
    DECISION --> FUND["Fund further validation"]
    DECISION --> REVIEW["Request independent review"]
    DISCOVERY -. "separate authorization" .-> PILOT["Future paired operator study"]
    PILOT --> OUTCOMES["Acknowledgement minutes<br/>false reviews / eligible station-day"]
```

The left-to-right path ends at an executive research decision. The dotted line
marks a new system and new authorization, not an automatic product upgrade.

## Why Gemini and agents are not the product

Gemini is an optional critic of aggregate, revision-bound review receipts. It
does not read raw utility records, use tools, approve training, publish results
or control equipment. Deterministic checks run first because they can enforce
exact revisions, schemas, hashes, denominators and tool allow-lists. A model may
then identify a contradiction or request escalation, but it cannot remove a
blocker.

Any optional LangGraph or Google Agent Development Kit layer is a review
coordinator. It is kept outside the FastAPI edge runtime and disabled by
default. The project has provider-neutral workflow and trajectory contracts in
`hydroshield.agentic_workflow` and an implemented fixed supervisor in
`hydroshield.agentic_graph`. Seven frozen synthetic cases show exact decision
and blocker equivalence with direct Python, and the checkpointed human
interrupt passes. This establishes orchestration equivalence, not measurable
review value. A live provider-backed process remains deferred.

## Agentic adoption test

Compare direct typed Python, the same fixed review expressed as a LangGraph, and
only then the graph plus the isolated Gemini critic on the same frozen cases.
Measure:

\[
C_{trajectory}=\frac{N_{events\ with\ approved\ step,\ revision\ and\ tools}}
{N_{recorded\ events}}.
\]

Also report blocker agreement, unsupported citations, sensitive-data exposure,
review time, model/API cost and human overrides. A trajectory-conformance score
does not prove factual correctness. Adopt the agent layer only if it improves a
named review task while conformance remains complete and no authority boundary
is weakened.

## Building blocks and ownership

| Building block | Current status | Owner |
| --- | --- | --- |
| Deterministic pre-training decision | Implemented and tested | Data/ML engineering |
| Aggregate Gemini advisory | Implemented, optional, no tools | Agentic review engineer |
| Revision-bound workflow and trajectory evaluation | Implemented and tested | Agentic review engineer plus security reviewer |
| LangChain linear adapter | Implemented as a lazy comparison wrapper; not a team | Agentic review engineer |
| LangGraph supervisor adapter | Implemented and matched on seven synthetic cases; value not established | Agentic review engineer |
| Immutable research-run registry | Implemented with hash validation and read-only FastAPI routes | Data/ML engineering plus security reviewer |
| Google ADK graph adapter | Optional, model-free fixture replay completed | Agentic review engineer |
| Human approval and publication | Required outside the agent; accessible MaSTr duplicate-review worksheet generated, accountable decision still pending | Named release owner |
| Operator study | Protocol only; no entity authorised | Thesis owner and future utility study owner |

## Source position

Google's [Gen AI SDK guidance](https://aistudio.google.com/docs/libraries)
supports a single provider SDK interface. The
[Agent Development Kit](https://adk.dev/) documents workflow composition,
human input, evaluation and safety controls. The
[Gemini Enterprise Agent Platform SDK overview](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/sdks/overview)
is a managed-platform comparison point, not the current deployment. The
[Model Context Protocol specification](https://modelcontextprotocol.io/specification/2025-11-25)
supports typed tool interoperability but does not provide operating-system
isolation or factual validation. Surveys of
[agent architecture](https://arxiv.org/abs/2404.11584) and
[LLM-agent evaluation](https://arxiv.org/abs/2503.16416) motivate evaluation of
both outputs and trajectories. These sources support design and evaluation;
they do not validate HydroShield or justify autonomous operational authority.

## Executive-agent research sandbox

The product-facing research question is tested through a separate dry-run loop:
observe one frozen aggregate executive receipt, apply deterministic governance
rules, optionally obtain one no-tools model proposal, validate its citations and
authority, record the result and stop. The implementation does not request or
store private chain-of-thought. A concise rationale is evidence about model
behaviour, not evidence about the climate event.

The three intended comparison arms are deterministic rules, rules plus Gemini
and rules plus local Ollama. The deterministic action is a safety floor: a model
may preserve or strengthen it but cannot choose a less restrictive action.
Gemini and Ollama are intelligence baselines. HydroShield remains the evidence
contract, gap report, claim boundary, four governance choices and human review.

The first controlled Sentinel receipt permits a non-statistical walkthrough
only. GPM pixels, independent Sentinel review, multiple event packages and an
approved hidden adjudication protocol remain missing. The configuration keeps
the benchmark protocol in `DRAFT` with no numerical threshold. See
[ADR-010](../ADR-010-EXECUTIVE-AGENT-RESEARCH-SANDBOX.md) and Figures H5-H7 in
the [accessible diagrams](../../DIAGRAMS.md).

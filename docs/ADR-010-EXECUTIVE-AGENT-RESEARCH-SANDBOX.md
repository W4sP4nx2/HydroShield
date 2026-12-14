# ADR-010: executive-agent research sandbox

Status: accepted for offline implementation; benchmark protocol remains draft

Date: 2026-11-30

Owner: thesis owner, agentic-review engineer and independent evidence reviewer

## Context

HydroShield needs to test whether a language model adds useful review judgment
to the public executive evidence view. A model output is not evidence, a warning
or an authority. The current project has one bounded real Sentinel receipt, GPM
metadata without pixels, and no independent Sentinel review. It therefore
supports a workflow walkthrough but not a comparative performance claim.

## Decision

Implement a disabled-by-default, dry-run research sandbox. The same frozen
aggregate case is evaluated by deterministic rules, rules plus Gemini, and rules
plus local Ollama. Models receive no tools. A deterministic governance action
is the minimum safety level; a model may preserve or strengthen it but cannot
weaken it. Every result records the evidence revision, citations, validation
errors and whether external state changed. Private chain-of-thought is neither
requested nor stored.

```mermaid
flowchart LR
    accTitle: Executive-agent research sandbox decision loop
    accDescr: A research question and frozen executive evidence receipt enter deterministic authority, provenance, claim-boundary and missing-evidence checks. The deterministic result sets the least restrictive action allowed. An optional no-tools Gemini or local Ollama model proposes one of four governance decisions and cites supplied evidence identifiers. Schema, citation, claim and safety-floor validation rejects an invalid proposal. A valid or fallback action is written only to a dry-run receipt. A human may review the receipt; no external system changes.

    Q["Research question"] --> O["Observe frozen aggregate receipt"]
    O --> D["Deterministic checks<br/>set safety floor"]
    D --> M["Optional no-tools model<br/>proposes + cites"]
    M --> V{"Schema, citations and<br/>authority valid?"}
    V -->|No| F["Record deterministic fallback"]
    V -->|Yes| R["Record proposed action"]
    F --> H["Human review"]
    R --> H
    H --> X["Stop<br/>no external state change"]
```

**Long description.** The sandbox starts from an aggregate receipt bound to one
event specification and manifest hash. Exact rules check authority, provenance,
claim limits, independent-review needs and incomplete validation. The result is
a safety floor: stop is strongest, followed by independent review, further
validation and continued research. An optional model sees only the safe packet
and returns one action, evidence IDs, blocker codes, uncertainty and a short
rationale. Unknown citations, unsupported claims, private-reasoning tags or a
weaker action cause rejection. The system records a dry-run receipt and stops.

## Benchmark contract

The future benchmark uses the same cases for all three arms and keeps the
independent adjudication ledger hidden from the models. It reports exact action
agreement, macro-F1, citation validity, unsupported-claim rate, trajectory
conformance, human overrides, latency, token use and cost with counts and
denominators. No pass threshold is set. Aggregate scoring stays blocked until
the case-count rule, four-action coverage and independent adjudication method
are documented and approved.

## Current walkthrough

The controlled `itajai_blumenau_research_aoi_v1` receipt supplies two passing
event layers out of three expected layers: Sentinel-1 and Sentinel-2 are
processed; GPM pixels are missing. Independent scene, alignment, quality and
threshold review is also missing. The correct current use is a non-statistical
workflow rehearsal that routes to independent review. It is not an agent,
satellite, customer or climate-impact result.

## Consequences and boundaries

- Gemini and Ollama are intelligence baselines, not the product.
- The product boundary is the evidence contract, deterministic checks, four
  governance choices, claim limits and named human accountability.
- The sandbox cannot issue a warning, diagnose contamination, recommend
  treatment, approve publication, start training or control equipment.
- The executive-agent benchmark is not the future operational baseline.
- The two future authorised pilot indicators remain acknowledgement minutes and
  false review cases per eligible station-day; neither is measured now.

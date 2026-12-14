# ADR-002: minimal thesis data lifecycle and ClimateBench v2 disposition

Status: accepted  
Date: 2026-11-27

## Context

HydroShield's thesis asks whether a read-only evidence workflow can shorten the
time from a credible anomaly to operator acknowledgement without exceeding a
pre-agreed review burden. The current repository has fixture-tested contracts,
case evaluation and pilot metrics, but it does not have permissioned utility
data, a target replay, a field baseline or an impact result.

Adding more public datasets or a larger model does not close that evidence gap.
The smallest defensible next implementation is therefore a controlled data
lifecycle from written authority to frozen outcome tables.

[ClimateBench v2.0](https://arxiv.org/html/2610.04558v1) was reviewed as a
possible climate benchmark. It evaluates physics-based, data-driven and hybrid
climate models for regional temperature and precipitation change toward 2050.
Its protocol uses physical entry tests, held-out post-2015 observations,
probabilistic ensemble scoring and out-of-distribution climate experiments.

## Decision

### 1. One authoritative thesis evidence chain

Use one evidence chain and do not create a second implementation in notebooks.
Operationally, the chain is divided into the two independently executable
pipelines and signed connector accepted in
[`ADR-004`](ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md): development produces the
release bundle; the local service consumes it and produces pilot evidence.

```text
written authority
  -> immutable raw files and SHA-256 inventory
  -> source-specific audit and quarantine
  -> source-specific canonical records
  -> frozen station/event groups and outcome definitions
  -> deterministic local replay
  -> /cases/evaluate
  -> operator outcomes + pre-registered eligible station-days
  -> /metrics/pilot/evaluate
  -> frozen metric tables and accessible thesis figures
```

Raw, quarantine, canonical and run artifacts remain in a utility-approved
external location. Git contains only schemas, examples, code, configuration,
tests, decisions and non-sensitive reports. Source records remain separate;
case envelopes carry references instead of a blended multimodal feature table.

### 2. Minimal implementation boundary

The thesis implementation contains only:

1. an authorization receipt and source inventory;
2. immutable source files and a SHA-256 manifest;
3. validation/quarantine receipts for each source;
4. canonical reference records needed by the case contract;
5. a separately pre-registered eligible-station-day table;
6. a deterministic replay set with expected decisions;
7. frozen case and metric outputs; and
8. accessible figures generated from those frozen outputs.

Every quantitative output also carries an equation receipt: metric identifier,
input-table revision, numerator, denominator, grouping/slice, implementation
function and code revision. A formula written only in a paper is not considered
implemented.

Authenticated operational ingestion, a data lake, a feature store, streaming,
workflow orchestration and a general analytics platform are not thesis
prerequisites. They are reconsidered only after a bounded replay proves a need.

### 3. ClimateBench v2 is not the HydroShield benchmark

ClimateBench v2 must not be used to claim HydroShield product validity because
the target, unit of analysis and outputs do not match:

| Dimension | ClimateBench v2 | HydroShield MVP |
| --- | --- | --- |
| Question | Can a climate model credibly project regional temperature and precipitation change toward 2050? | Can a utility review credible anomalies faster without excessive false reviews? |
| Submission | Multi-member climate-model ensembles on a common grid, with standardized climate variables | Scoped sensor, SCADA, laboratory, incident, policy and optional camera references |
| Primary evidence | Physical consistency, held-out observations, paleoclimate and perfect-model tests | Target-utility baseline/shadow cases, acknowledgements, adjudicated reviews and eligible station-days |
| Scores | Probabilistic and distributional climate-model scorecard | Median/p90 acknowledgement time, coverage, false/total reviews and missed events |
| Authority | Climate-model evaluation protocol | Utility-approved pilot protocol and applicable water authority |

The paper also estimates roughly 2,200 simulation-years for its required suite.
That is incompatible with the current 8 GB Mac and zero-budget thesis scope and
would not answer the operational product question even if compute were free.

### 4. Adopt the design principles, not the benchmark label

HydroShield adopts five transferable principles:

- an admissibility gate before performance scoring;
- an explicit, immutable train/tune/test and time boundary;
- provenance declarations that expose possible leakage;
- out-of-distribution slices rather than one aggregate number; and
- a multidimensional scorecard instead of a single leaderboard score.

HydroShield does **not** copy ClimateBench's physical thresholds, CRPS score,
climate variables, ensemble requirements or held-out dates into its product
metrics. ClimateBench data are not target-utility labels.

ClimateBench becomes a direct benchmark only if a future, separately governed
module generates ensemble regional climate projections from forcing scenarios.
That module would need its own product decision, resources, model card and
protocol-compliant outputs; it would remain context for HydroShield rather than
evidence of a drinking-water incident.

## Consequences

- Data-engineering readiness, not model scale, remains the next thesis gate.
- Climate context may be retrieved from authoritative, revisioned sources, but
  it cannot replace utility outcomes or confirm contamination.
- Notebooks stay thin and reproducible; production logic remains in Python.
- Every thesis figure is reproducible from a frozen metric table with source,
  code, policy and protocol revisions.
- Completeness, contract validity, leakage, distribution shift and outcome
  equations are reusable tested functions rather than notebook-only arithmetic.
- Failure to obtain authorization, interpretable source semantics, stable
  outcome definitions or an independent denominator stops or narrows the study.

## Verification

This decision is reflected in:

- [`DATA_ENGINEERING_NEXT_STEPS.md`](DATA_ENGINEERING_NEXT_STEPS.md);
- [`DATA_REQUEST_AND_PILOT_PROTOCOL.md`](DATA_REQUEST_AND_PILOT_PROTOCOL.md);
- [`REQUIREMENTS_TRACEABILITY.md`](REQUIREMENTS_TRACEABILITY.md);
- [`../configs/datasets.yaml`](../configs/datasets.yaml); and
- [`../DIAGRAMS.md`](../DIAGRAMS.md).

## Sources

- Watson-Parris et al., [*ClimateBench v2.0: Probabilistic Climate Model
  Benchmarking*](https://arxiv.org/html/2610.04558v1), arXiv:2610.04558v1,
  3 October 2026. Research preprint; methodological reference only.
- W3C, [Complex Images Tutorial](https://www.w3.org/WAI/tutorials/images/complex/),
  used for short alternatives and structured long descriptions.


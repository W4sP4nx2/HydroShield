# HydroShield implementation plan

[Phase review](docs/PROJECT_PHASE_REVIEW.md) · [MVP architecture](docs/MVP_ARCHITECTURE.md) · [Product requirements](docs/PRODUCT_REQUIREMENTS.md) · [Tests and release criteria](docs/QA_RELEASE_ROADMAP.md)

## Current milestone

The team can demonstrate two synthetic intake decisions, reproduce public camera and satellite measurements, and inspect cited procedures in a local replay. The next product question is whether an operator can verify a case and identify the correct next reviewer more reliably than with the current process. That needs independent evidence from an authorized site.

## Work packages and gates

| Work | Current result | What happens next |
| --- | --- | --- |
| Source and demo | [Worker](frontend/site/worker.js) provides one queue and review API. [Local dashboard](frontend/demo) supports the wider replay. | Rebuild from a clean checkout and run the browser, API and offline tests. Keep all keys on the host. |
| Satellite research | [MNDWI led the US comparison](docs/SATELLITE_EVALUATION.md). The LoRA candidate failed the two-metric criterion. | Keep the candidate offline. Preselect new events for an equal-budget comparison of RGB and infrared inputs. |
| Camera research | [The frozen model](docs/BASELINE.md) missed most water pixels on the lake archive. | Resolve 22 duplicate groups. Refreeze the marine split, obtain authorization, then run the ten-image learning check. |
| Retrieval | [Local Qdrant and Ollama](docs/LOCAL_REPLAY.md) returned a scoped, cited excerpt on fixtures. | Measure retrieval misses, citation errors, abstention and latency on a separately approved procedure set. |
| Customer discovery | The demo shows the proposed handoff. Actual customer demand and time savings remain unmeasured. | Ask a duty operator about the last real feed gap and their current workaround without collecting protected data. |
| Pilot | Approval, a qualified baseline and operator records remain outstanding. | Follow the [one-site protocol](docs/DATA_REQUEST_AND_PILOT_PROTOCOL.md) only after written scope and independent review. |

## Immediate execution order

1. Keep the two synthetic cases fixed. Record whether each reviewer distinguishes an elevated reading from a missed sample and chooses the right escalation.
2. In parallel, obtain the accountable [duplicate review](docs/MASTR1325_DUPLICATE_REVIEW_GATE.md) and reserve independent satellite events. Do not use the held-out US result for model selection.
3. Before testing a utility workflow, agree on source meaning, eligibility, missing-data rules, service capacity and a safe manual fallback. Measure median and p90 acknowledgment time, acknowledgment coverage, missed events and false reviews per eligible station-day. A faster response that increases misses requires revision.
4. Require a signed release and device-level parity, memory, latency and recovery checks before enabling operational analysis. Keep the research package separate from any release approval.

## Notebook boundary

Keep processing, evaluation and access checks in tested modules. Notebooks may orchestrate approved experiments. They cannot grant authorization, change a test split or enable an inference route.

## Verification contract

Follow the [checkout instructions](README.md#verify-a-checkout). Preserve source and input digests, the named reviewer, unresolved limitations and the exact study scope. The [evidence ledger](docs/research/EVIDENCE_CLAIM_LEDGER.md) explains which conclusions each record can support.

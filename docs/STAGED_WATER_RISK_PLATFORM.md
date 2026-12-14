# HydroShield staged water-risk platform

## Thesis claim

HydroShield tests whether a local, read-only, source-contract-validated workflow
can shorten the time from a credible water anomaly to operator acknowledgement
without creating an unacceptable false-review burden. It routes a **possible
water-quality incident**; it does not declare a contaminant, compliance status,
health effect, or plant action.

## Evidence roles

| Evidence | Permitted role | Prohibited inference |
| --- | --- | --- |
| Online sensor | Early-warning trigger with unit/calibration/quality | Confirmed contaminant identity by itself |
| SCADA | Read-only operational trigger/context | Autonomous control or causal diagnosis |
| Laboratory | Method- and sample-specific evidence | Automatic public-health action |
| Camera | Optional visible-water/flood context | Chemical or microbial contamination |
| Climate | Rainfall, drought, river/event context | Site-specific water-quality conclusion |
| Approved policy | Effective scoped actions and escalation rules | A measurement or cross-jurisdiction authority |

Each stream is validated separately. Only immutable record references join the
case; raw modalities are not concatenated into a single model table.

## Decision path

1. Assign `case_kind`: `WATER_QUALITY_INCIDENT` or `FLOOD_CONTEXT`.
2. Validate every supplied source for scope, timestamp, revision, quality, and
   source-specific metadata. Both case assemblers use the inclusive lookback
   ending at the case time for evidence references and triggers. A laboratory
   result is available once its report has been issued by that time. Confirm
   observation clocks and any publication or ingestion delays in the
   authorized site study.
3. For a water-quality case, require at least one frozen IoT/SCADA detector
   trigger or valid abnormal laboratory interpretation with an approved decision
   basis. Record presence alone is not a trigger. Camera and climate are optional context.
4. For a flood-context case, require accepted camera evidence or climate
   evidence explicitly marked `TRIGGERED` with a decision basis.
5. Assemble a reference-only exact-station case envelope. Invalid supplied
   evidence fails closed.
6. Require an approved, effective policy after deterministic jurisdiction and
   basin filtering. Only then may local retrieval and bounded formatting run.
7. Validate every citation and action. Any failure routes to a human.

The case always carries the claim ceiling
`RISK_SIGNAL_ONLY_HUMAN_AND_LAB_CONFIRMATION_REQUIRED`.

## Outcome model

The primary climate-resilience outcome is median anomaly-onset-to-operator-
acknowledgement minutes, reported with p90 and acknowledgement coverage. The
operational burden outcome is false review cases per pre-registered eligible
station-day, excluding only documented planned outages. Waterline
Boundary F1 within three pixels is a technical release gate only when the camera
module is deployed; the proposed 0.82 threshold is not a measured result.

## Current state

Contracts, case assembly, metrics, local runtime components, and fixture tests
exist. Target-utility data, target-site masks, a trained/released model, an
approved policy corpus, an edge benchmark, and a shadow-pilot result do not.
See the [canonical PRD](PRODUCT_REQUIREMENTS.md), [data request](DATA_REQUEST_AND_PILOT_PROTOCOL.md),
and [traceability matrix](REQUIREMENTS_TRACEABILITY.md).

## Scientific and regulatory boundary

EPA drinking-water rules and analytical-method resources distinguish regulated
contaminant determinations from general early-warning surveillance. HydroShield
therefore treats online signals as triage evidence and reserves confirmation for
approved measurements and responsible humans.

- [EPA Water Quality Surveillance and Response](https://www.epa.gov/waterresilience/water-quality-surveillance-and-response)
- [EPA Online Water Quality Monitoring](https://www.epa.gov/waterresilience/online-water-quality-monitoring-resources)
- [EPA drinking-water analytical methods](https://www.epa.gov/dwanalyticalmethods/learn-about-drinking-water-analytical-methods)
- [EPA National Primary Drinking Water Regulations](https://www.epa.gov/ground-water-and-drinking-water/national-primary-drinking-water-regulations)

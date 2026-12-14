# Target-utility data request and shadow-pilot protocol

Status: request required before model or impact claims  
Mode: read-only shadow evaluation; no plant commands

For a concise outreach draft, see the [English utility evidence request](UTILITY_EVIDENCE_REQUEST.md). The draft is not an authorization and must be completed and reviewed before use. A [Portuguese version](UTILITY_EVIDENCE_REQUEST_PT.md) is also available.

## 1. Authorization packet

The utility data owner must provide a signed scope naming the stations, sources,
research purpose, permitted compute locations, retention/deletion dates,
authorized users, export restrictions, and whether de-identified data may be
used for training. Security, privacy, workforce, and records-retention review
must be complete before intake.

## 2. Required raw data

| Package | Minimum fields | Why required |
| --- | --- | --- |
| Station registry | jurisdiction, basin, station, asset/tag IDs, timezone, coarse location, commissioning/retirement dates | Exact scope and denominator |
| Online sensors | raw timestamp, receipt timestamp, measurement, value, unit, calibration revision, quality/maintenance flags, detection range | Detect and audit early-warning anomalies |
| SCADA/historian | timestamp, asset/tag, value/state, engineering unit, historian revision, missing/bad-quality flags | Read-only operating context |
| Laboratory | sample/record ID, collection and report times, location, analyte, result, unit, method, detection/reporting limits, qualifier, lab and chain-of-custody reference | Confirmatory evidence and label provenance |
| Incident and sampling log | onset estimate, detection source, review/acknowledgement times, sampling/order/escalation times, disposition, confirmed/missed event, outage/service notes | Outcomes and adjudication |
| Policy/SOP corpus | policy ID, exact scope, revision, effective dates, approver, source URI, content hash, allowed actions | Governed retrieval |
| Climate/hydrology | timestamp, source/revision, rainfall/river/drought variable, unit, spatial linkage, quality flag | Event and seasonal context |
| Optional camera | original frame/clip, UTC time, camera/sequence ID, lens/geometry changes, frame hash, quality flags, reviewed mask/ignore regions, reviewer and label-map revision | Flood context and optional vision gate |

Never request passwords, SCADA write credentials, unbounded network captures,
or personal data not necessary for the evaluation.

## 3. Coverage and raw-format rules

- Request the native export plus a documented data dictionary; do not accept
  screenshots as the system of record.
- Preserve raw values and original units. Transformations create a new immutable
  derivative with code version and checksum.
- Cover at least one complete baseline period that includes comparable seasons;
  include known flood/drought/anomaly periods when records exist.
- Preserve entire incidents and adjacent windows in a single split. Group by
  site, device/camera, sequence, and event before any sampling.
- Include normal operations, maintenance, outages, sensor drift/failure, missing
  communications, and hard-negative weather/lighting conditions.
- Record gaps rather than forward-filling them silently.

No universal row count makes the study sufficient. Sufficiency is established
by the number of independent stations/events, condition coverage, label quality,
missingness, and learning-curve stability. The current public Water Potability
table lacks site, time, units, method, and provenance and cannot satisfy this
protocol.

## 4. Pilot definitions to freeze before replay

| Item | Pre-registered definition |
| --- | --- |
| Anomaly onset | Earliest timestamp an adjudicator determines the defined evidence condition was present; method recorded per case |
| Operator acknowledgement | First authenticated operator action showing the case was opened/accepted, excluding automated delivery receipts |
| Review episode | One case ID; repeated frames or alerts for the same episode do not multiply burden |
| Station-day | A station with the expected observation opportunity during one UTC day; planned exclusions declared in advance |
| False review | A routed review adjudicated as not requiring operator review under the frozen reference protocol |
| Missed event | A reference event for which no eligible HydroShield case was routed inside the frozen response window |

## 5. Evaluation design

1. Record the seasonal/historical current-workflow baseline using the same
   timestamp and eligibility definitions that will be used in the pilot.
2. Freeze station/event groups, policy versions, cases, adjudication rules and
   the target-site test set before replay.
3. Have the same qualified role review matched incident cases through the
   current workflow and the separate HydroShield evidence view. Counterbalance
   order where practical and use separate sessions or a suitable washout period
   to reduce memory and learning effects.
4. Run HydroShield without changing plant control or public communications.
   Do not reveal the reference outcome until both matched reviews are complete.
5. Have blinded or independent adjudicators resolve ambiguous labels where
   feasible; report agreement, disagreements and unresolved cases.
6. For each paired case, retain both acknowledgement times and report the
   median of `T_current - T_HydroShield` with its case count and an interval when
   the sample supports one. Also report median and p90 acknowledgement time,
   acknowledgement coverage, and all unacknowledged cases by condition.
7. Report false and total reviews per eligible station-day, missed events,
   sampling/escalation records, outages, and technical gates by role, site,
   weather, lighting, connectivity and case source. Shift counts are descriptive
   only and do not replace the registered station-day denominator.
8. Let the participating utility set an acceptable review-burden threshold only
   after the baseline and definitions are documented. No universal threshold is
   assumed.
9. Attribute service-hour changes only when the audit trail shows that a
   HydroShield case changed operator action. Otherwise report association only.

The current project may rehearse these calculations with public or synthetic
case metadata. A rehearsal must be labelled as method testing and cannot produce
a time-savings, workload, customer-value or climate-impact estimate.

## 6. Stop rules

Stop or suspend when source provenance becomes untraceable, exact-scope joins
cannot be verified, review burden exceeds the operator's written budget, a
camera/geometry change invalidates calibration, an unsupported contamination or
health claim is emitted, cross-jurisdiction evidence appears, or operators
report unsafe confusion.

## 7. Immediate request

Before opening Kaggle or training a model, request a small, permissioned schema
sample from each available source plus its data dictionary and authorization
record. Run only the local contract and missingness audit. Expand the export
after the data owner signs the audit findings and grouped pilot design.

ClimateBench v2 files are not part of this request. They evaluate climate-model
projections and cannot replace local rainfall/river context, utility source
records, operator outcomes or the eligible-station-day registry. Its evaluation
principles are handled in
[`ADR-002`](ADR-002-MINIMAL-DATA-ENGINEERING-AND-CLIMATEBENCH.md).

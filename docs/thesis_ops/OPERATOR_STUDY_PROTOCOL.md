# Future authorised operator study protocol

Status: protocol draft; no entity, participant, baseline or result exists

## Research question

For the same independently prepared incident cases, does a separate authorised
HydroShield evidence view reduce the time to a qualified acknowledgement
without increasing false-review burden?

This question cannot be answered by public satellite data, synthetic operators
or software tests. The current phase may rehearse the calculation and data
checks only.

## Authorization before recruitment

The participating entity must approve:

- a named study owner, operational owner, data owner and safety/ethics reviewer;
- the exact participant roles and informed participation process;
- the incident cases, evidence sources and allowed computing environment;
- access, retention, deletion, publication and withdrawal rules; and
- a person who may stop the study immediately.

The public executive dashboard remains separate. Utility, laboratory, SCADA,
incident and identity records must not be added to it.

## Baseline and definitions

Before HydroShield is introduced, record the existing review process over a
predefined, seasonally comparable period. Freeze these definitions:

| Item | Required definition |
| --- | --- |
| Anomaly onset | Earliest independently adjudicated time when the declared evidence condition was present |
| Acknowledgement | First authenticated human action showing that the case was opened and accepted for review; automated delivery is excluded |
| Eligible station-day | Named station and UTC date with the expected review opportunity; planned exclusions declared in advance |
| False review | Routed case adjudicated as not requiring operator review under the frozen reference protocol |
| Incident case | One dependency-grouped episode; repeated frames or alerts do not multiply the case count |

## Paired study design

1. Build one frozen set of independently prepared cases, including normal,
   ambiguous, missing-data and known-event examples.
2. Each participating role reviews matched cases through the current workflow
   and through the HydroShield evidence view.
3. Counterbalance workflow order where practical. Use separate sessions or a
   suitable washout period to reduce memory and learning effects.
4. Do not show the reference outcome before both reviews are complete.
5. Record start, acknowledgement, disposition, requested action, missing
   evidence and review comments with the same definitions in both conditions.
6. Have an independent adjudicator label false reviews, misses and unresolved
   cases. Preserve disagreements.
7. Report per-role and per-case results; do not hide slow or unacknowledged
   cases.

For paired case (i), define:

\[
d_i=T_{current,i}-T_{HydroShield,i}.
\]

Report the median paired difference with the case count and a confidence
interval when the sample supports it. The principal outcome remains the median
time from anomaly onset to operator acknowledgement, in minutes. Report p90,
acknowledgement coverage and unacknowledged cases beside it.

The burden outcome remains:

\[
F_{review}=\frac{N_{false\ review\ cases}}
{|D_{eligible\ station-days}|}.
\]

Shift-level counts may be shown as descriptive workload, but they must not
replace the pre-registered eligible-station-day denominator. The utility sets
an acceptable burden only after the baseline is measured. No numerical
threshold is declared now.

Both outcomes are **future authorised pilot indicators - not yet measured**.

## Public-data rehearsal

Before a utility study, use public or synthetic case metadata only to verify:

- timestamp parsing and missing acknowledgement handling;
- paired-case identifiers and counterbalancing fields;
- eligible-station-day construction;
- numerator and denominator retention;
- confidence-interval and slice-report code; and
- a report that labels every value as rehearsal data.

A successful rehearsal proves that the method runs. It does not estimate time
savings, workload, demand or climate benefit.

## Stop rules

Stop or hold when authorization is incomplete, case provenance is unclear,
definitions change after results are seen, participants report unsafe
confusion, order effects cannot be separated, the burden denominator is not
auditable, private records enter the public dashboard, or an AI output is used
as an operational instruction.

# ADR-014 LeakDB for hydraulic anomaly transfer

**Status** Accepted for offline research.

## Decision

Use the pinned KIOS LeakDB release to assess whether one passive
night-flow rule transfers between two simulated distribution networks.
Calibrate on early Net1 validation days and reserve Hanoi as an entire
network holdout. Report later Net1 test scenarios as the reference for
within-network performance. One scenario-year at 30-minute cadence is
the source unit. A synthetic network and its scenario-day are the
geographic and temporal units for evaluation.
[Publisher](https://huggingface.co/datasets/KIOSCoE/LeakDB) ·
[Source study](https://ojs.library.queensu.ca/index.php/wdsa-ccw/article/view/12315).

The benchmark supplies hydraulic flow and simulator leak labels. The
evaluator retains only the inputs needed for an offline daily review
candidate. The threshold is fixed before the Hanoi score. Measure event
recall, time to detection and false reviews per 100 whole normal
scenario-days. The daily schedule and the simulator’s coverage constrain
those denominators. BATADAL remains a separate defensive OT replay.

Keep utility performance pending until an authorized site supplies sensor
coverage, maintenance context and independently adjudicated incident
outcomes. This study supports another offline replication only.
[Score and reproduction](thesis_ops/HYDROSHIELD_WATER_WORKFLOW_PILOT.md#night-flow-anomaly-screening-on-a-reserved-network).

## Follow-up with field repair records

Replay the Net1 threshold on all six districts in the publisher's
anonymized Cyprus release. Use measured entries from the raw inlet-flow
files and discard publisher-marked replacements. Reduce the irregular
five-minute readings to half-hour medians, then apply the same daily
minimum and preceding 14-night reference. Keep all Cyprus districts out of
threshold selection.

The verification unit is one calendar-day repair-log record per district.
Use only network or hidden leaks marked as repaired or replaced. Count
one review in the preceding seven calendar days at most once. The publisher
also derives period labels from flow drops. Use its repair log directly
to avoid using the evaluated flow series to define the reference labels.
The log timestamp has no verified onset or completion semantics. Report
pre-log associations and review workload outside marked windows. The
public log does not establish the absence of a leak on unmarked days.
[Publisher release](https://github.com/KIOS-Research/Leakage-Repairs-Dataset/tree/43b601ae7286fa4e450d4fe31201a1ce37f64ff6) ·
[Publisher's alignment method](https://github.com/KIOS-Research/Leakage-Repairs-Dataset/blob/43b601ae7286fa4e450d4fe31201a1ce37f64ff6/preprocessing/leak_detector.py#L71-L105).

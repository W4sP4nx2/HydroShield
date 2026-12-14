# ADR-016 · Test the frozen turbidity forecasts on another estuary

## Research question and decision

Would the same model and the same review policy identify new turbidity rises at a second station? This is a public research replication. A sensor crossing is an observable reference, separate from an independently verified intake case or an operator response.

Use the [USGS Louisiana estuary observations](https://api.waterdata.usgs.gov/ogcapi/v0/collections/continuous?f=html) for calendar 2025 UTC. Exclude the training site. Consider stations with a primary 63680 FNU series, statistic 00011, approved observations and native 30-minute spacing. Rank by approved counts before reading measurement values. Within the candidate inventory, USGS-07380249 leads with 13,980, followed by USGS-073802512 with 13,572 and USGS-07380330 with 8,807. Require at least 10,000 observations and check the full grid. The timestamp-only audit disqualified Caminada Pass because its reporting grid includes quarter-hour phase changes. USGS-073802512 has 13,572 half-hour timestamps, all at :00 and :30. Select this site. No choice depends on a sensor value or a model result.

## What stays fixed

Use the [Empire Waterway protocol](ADR-015-USGS-RISE-STUDY.md), original frozen model manifest and the 60.3 FNU cutoff learned from 2023 at Empire. Keep both LoRA networks, both base networks, both logistic models, current reading, recent change, per-method calibration triggers, tie handling, one review per UTC day per method per horizon and all success criteria unchanged. Apply the rules separately at the new site. Give no credit for repeated warnings on one transition. Charge unknown outcomes to the workload. Count misses among reachable crossings and report observations with inadequate history separately. Retain all five methods, both horizons, the retrospective top 5% diagnostic, and paired resampling by seven-day blocks. If any observations are revised, repeat the frozen policy without them.

Restrict raw inputs to the publisher's pinned series, coordinates, units, UTC clock, approved status and reviewed qualifiers. Preserve missing times as gaps. Never use a later reading to fill one. Provisional readings may appear as explicitly labelled public context only. No model is called on a fresh measurement. The [USGS latest observation service](https://api.waterdata.usgs.gov/ogcapi/v0/collections/latest-continuous?f=html) warns that publication may lag collection. The replay clock represents observation time. A research threshold has no site-specific operational authority.

## Meaning and limits

This replication tests generalization at another site, in the same region, during a year already seen at a different site. A difference in local turbidity distribution can affect both the burden and recall. A near-zero number of rises limits inference even with abundant samples. Freeze the evidence and keep historical and latest observations separate. No weight or threshold selection follows from this evaluation. A future operational trial would require the approved intake rule, site-specific measurements and arrival times, action capacity, independent outcomes and human review.

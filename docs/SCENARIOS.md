# HydroShield water scenarios

These are demo scenarios. The water cases, readings and policy rules are synthetic. The two satellite scenes are real public images. Nothing here is an approved utility procedure.

## Water policies: which demo policies are there?

There are five demo water policies. The turbidity policy sets the 30 NTU limit. The sensor policy says when a reading is too old. The approval policy says who acknowledges and refers a case. The response time policy allows 60 minutes. The decision policy keeps a person in charge of every step.

## Turbidity policy: what is the intake rule?

The demo policy limit for raw-water turbidity is 30 NTU. A case needs review when two valid scheduled readings, five minutes apart, are both above 30 NTU. The policy belongs to the synthetic intake station only. A utility must approve its own limit.

## Sensor policy: when is a reading too old?

The latest reading must be at most two minutes old when the decision is made. An older reading makes the sensor stale, and the case goes on hold. A missing scheduled reading also keeps the case on hold. A laboratory result cannot replace a missing online reading.

## Approval policy: who can acknowledge and refer a case?

The duty operator acknowledges a case that meets the intake rule. Only the duty supervisor can approve a referral. A water-quality referral goes to the water-quality analyst and needs the acknowledgement first. A sensor-feed referral goes to the OT lead and needs no acknowledgement. Every referral is simulated.

## Response time policy: how fast must a case be acknowledged?

The demo counts a case as on time when it is acknowledged within 60 minutes. INTAKE-01 is acknowledged 12 minutes after it qualifies. INTAKE-02 cannot be acknowledged, so it counts as a miss. The result is 1 of 2 cases, and the group of cases stays on hold.

## Decision policy: who makes the decision?

Fixed rules decide which steps are allowed. The triage agent can pick only one of those steps. The challenger agent can add a hold but can never remove one. A person approves or rejects the step. HydroShield cannot judge drinking-water safety or control equipment. Those decisions belong to the utility and its qualified laboratory.

## INTAKE-01: why does this case need review?

Two scheduled raw-water turbidity readings are above the 30 NTU demo limit: 34 NTU at 09:00 UTC and 38 NTU at 09:05 UTC. The sensor is current, the intake pump is running and the bench lab result is 35 NTU. The intake rule needs two valid scheduled readings above the limit, so the case qualifies at 09:05. The duty operator acknowledges it at 09:17. The duty supervisor then approves a simulated handoff to the water-quality analyst.

## INTAKE-02: why is this case on hold?

INTAKE-02 is on hold because its evidence is incomplete. The 10:00 UTC reading was 36 NTU, but the 10:05 UTC reading is missing. The last value is five minutes old and the limit is two minutes, so the sensor is stale. The historian is repeating the last value. The bench lab result is 18 NTU. One valid reading does not meet the intake rule. The supervisor can refer the feed fault to the OT lead, and the water case stays on hold.

## FLD-01: why does the river level need review?

The synthetic river gauge read 2.18 m at 02:10 UTC, 2.45 m at 02:15 UTC and 2.62 m at 02:20 UTC. The demo flood rule needs two readings in a row, five minutes apart, at or above 2.40 m. The last two readings meet it, so the case needs review by the field verification lead. The limit is an example, and local river conditions decide what a real event means.

## SAT-01 and SAT-02: why are satellite scenes on hold?

Both are Sentinel-2 images of a flood in the USA on 22 May 2019. SAT-01 is one of the closest matches: the AI water map overlaps the expert label by 57.9% and the MNDWI water index by 73.4%. SAT-02 shows the most false water: the AI water map overlaps 38.7% and the index 87.9%. Every satellite scene stays on hold for a satellite analyst, because no satellite method is approved.

## Raw water quality at the intake

The synthetic intake shows a river level of 2.62 m, an intake flow of 235 L/s and an intake turbidity of 38 NTU. All three readings are current. The status is operator review. The duty operator confirms the level, the flow and the calibrated turbidity together, then applies the intake rule.

## Drinking water quality at the plant

The synthetic plant shows a finished-water turbidity of 0.30 NTU and a free chlorine residual of 0.55 mg/L. The E. coli laboratory result is pending, so the status is verification pending. The water-quality analyst keeps process readings separate from laboratory results. These values say nothing about whether real water can be drunk.

## Wastewater quality at the outfall

The synthetic outfall shows an effluent flow of 118 L/s and an effluent pH of 7.2. The BOD laboratory result is out of date, so the status is evidence hold. The water-quality analyst checks the outfall, the sample time and the licensed reporting period.

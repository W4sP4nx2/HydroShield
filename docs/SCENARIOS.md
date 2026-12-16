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

Fixed rules decide which steps are allowed. The triage agent can pick only one of those steps. The challenger agent can add a hold but can never remove one. A person approves or rejects the step. An approval never releases a hold. Only new evidence does. Every result is a risk signal that a person or a laboratory must confirm. HydroShield cannot judge drinking-water safety or control equipment. Those decisions belong to the utility and its qualified laboratory.

## INTAKE-01: why does this case need review?

Two scheduled raw-water turbidity readings are above the 30 NTU demo limit: 34 NTU at 09:00 UTC and 38 NTU at 09:05 UTC. The sensor is current, the intake pump is running and the bench lab result is 35 NTU. The intake rule needs two valid scheduled readings above the limit, so the case qualifies at 09:05. The duty operator acknowledges it at 09:17. The duty supervisor then approves a simulated handoff to the water-quality analyst.

## INTAKE-02: why is this case on hold?

INTAKE-02 is on hold because its evidence is incomplete. The 10:00 UTC reading was 36 NTU, but the 10:05 UTC reading is missing. The last value is five minutes old and the limit is two minutes, so the sensor is stale. The historian is repeating the last value. The bench lab result is 18 NTU. One valid reading does not meet the intake rule. The supervisor can refer the feed fault to the OT lead, and the water case stays on hold.

## FLD-01: why does the river level need review?

The synthetic river gauge read 2.18 m at 02:10 UTC, 2.45 m at 02:15 UTC and 2.62 m at 02:20 UTC. The demo flood rule needs two readings in a row, five minutes apart, at or above 2.40 m. The last two readings meet it, so the case needs review by the field verification lead. The limit is an example, and local river conditions decide what a real event means.

## FLOOD-01: why is the flood signal on hold?

FLOOD-01 is a synthetic flood signal for the agents. The river gauge read 2.18 m at 02:10 UTC, 2.45 m at 02:15 UTC and 2.62 m at 02:20 UTC. Two readings in a row are past the demo river band of 2.40 m. The synthetic satellite water extent grew from 1.2 to 1.9 km2. Both sources point the same way, but no satellite method is approved and nobody has checked the river. The case stays on hold, and the supervisor can ask the field verification lead to check the river. The band is a placeholder that the site must replace.

## WATER-01: why is the water contamination signal on hold?

WATER-01 is a synthetic signal that could have several causes. It does not show that water is contaminated. Online free chlorine read 0.55 mg/L at 14:00 UTC, 0.31 mg/L at 14:05 UTC and 0.26 mg/L at 14:10 UTC. Two readings in a row are below the demo band of 0.40 mg/L. Customers in one zone reported 5 taste or odour complaints in two hours, when 1 is usual. No laboratory result exists, so the case stays on hold. The supervisor can ask the qualified laboratory for a confirmation sample. The band is a placeholder, and only the laboratory and the utility can say what the signal means.

## Flood and water contamination: what does a signal mean?

A signal is a reason for a person to look, never a finding. The demo rule for FLOOD-01 and WATER-01 needs two readings in a row past a placeholder band and a second source that points the same way. The agents can suggest a field check, a laboratory sample or more evidence. They can't confirm a flood or contamination, issue a warning or judge health or compliance.

## SAT-01 and SAT-02: why are satellite scenes on hold?

Both are Sentinel-2 images of a flood in the USA on 22 May 2019. SAT-01 is one of the closest matches: the AI water map overlaps the expert label by 57.9% and the MNDWI water index by 73.4%. SAT-02 shows the most false water: the AI water map overlaps 38.7% and the index 87.9%. Every satellite scene stays on hold for a satellite analyst, because no satellite method is approved.

## Raw water quality at the intake

The synthetic intake shows a river level of 2.62 m, an intake flow of 235 L/s and an intake turbidity of 38 NTU. All three readings are current. The status is operator review. The duty operator confirms the level, the flow and the calibrated turbidity together, then applies the intake rule.

## Drinking water quality at the plant

The synthetic plant shows a finished-water turbidity of 0.30 NTU and a free chlorine residual of 0.55 mg/L. The E. coli laboratory result is pending, so the status is verification pending. The water-quality analyst keeps process readings separate from laboratory results. These values say nothing about whether real water can be drunk.

## Wastewater quality at the outfall

The synthetic outfall shows an effluent flow of 118 L/s and an effluent pH of 7.2. The BOD laboratory result is out of date, so the status is evidence hold. The water-quality analyst checks the outfall, the sample time and the licensed reporting period.

## Roles: what does each role do in the demo?

The demo has five roles. Everyone can look around and ask questions. The operator acknowledges a case that meets the intake rule. The supervisor approves or rejects a referral. The water-quality analyst compares the readings, the lab result and the satellite maps. Energy and control reads the sensor-feed status and plant alarms, and controls nothing. An auditor or a buyer can use the Everyone role. No role can release a hold. A person picks their own role in the demo, so it is not a security check.

## Analyst view: what should a water-quality analyst compare?

In INTAKE-01 the turbidity rises from 34 NTU to 38 NTU in five minutes, and the bench lab result of 35 NTU lies between them. The online and lab values agree that turbidity is above the 30 NTU demo limit. In INTAKE-02 the online value is 36 NTU and the bench lab result is 18 NTU, so they disagree. The analyst should not draw a trend from INTAKE-02, because a scheduled reading is missing.

## Auditor view: what does the audit record show?

Each recorded decision leaves a receipt. It lists the time, the reviewer's name, the case, the chosen step, the hold state, the cited facts and the decision. It also holds a SHA-256 fingerprint of the evidence and one of the receipt itself, so an accidental change can be spotted. The receipt is not signed, so it does not prove who wrote it. Names are typed in and not verified, because the demo has no user accounts. The audit record covers simulated steps only.

## Buyer view: what can a buyer evaluate?

A buyer can try the two intake cases, ask about the demo policies, record a decision and inspect its receipt. The demo has no real utility data, no approved utility procedure and no completed utility pilot. Before a pilot, a utility must supply its own limits, roles and test data. The demo makes no claim about savings or regulatory compliance.

## ALERT-01: how does alert escalation work?

This is an example alert plan for INTAKE-01. The alert opens at 09:05 UTC, when the case qualifies. The duty operator is reminded after 30 minutes. After 45 minutes without an acknowledgement, the alert escalates to the duty supervisor. The 60 minute response limit ends at 10:05 UTC. In the demo the operator acknowledges at 09:17, so nothing escalates. The demo lists alerts on the page and does not send messages or run these timers.

## Alert fatigue: how are repeated alerts handled?

In this example, the stale sensor in INTAKE-02 repeats the same fault 12 times in one hour. The plan groups the repeats into one open alert with a count of 12, so the operator sees one task. Grouping never closes an alert and never removes a hold. A new fault type or a higher priority opens a separate alert.

## Energy and control: what can this role see?

This role sees the sensor-feed status and the alarms that the plant systems report. SCADA is the plant control system, and HydroShield reads it as context only. HydroShield controls no pump, valve or setpoint. It has no energy meter data, so it can't report kWh, pump energy or energy savings. The role can't approve, refer or release a water case.

## ALARM-01: what happens when two plant alarms arrive together?

In this example, SCADA reports the stale turbidity sensor at 10:05 UTC and a communication fault at the intake station at 10:06 UTC. They are two separate read-only alarms. The OT lead checks both with the utility's own procedure. Neither alarm confirms the other or says anything about the water. INTAKE-02 stays on hold until its missing evidence arrives.

## Load shedding: does an energy request release a hold?

No. An energy request, such as load shedding, is not evidence about the water, so it can't release a hold. HydroShield takes no energy requests and sends no command to the plant. Those decisions belong to the utility and its own procedure.

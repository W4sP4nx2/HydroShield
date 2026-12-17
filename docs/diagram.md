# HydroShield: how agents message each other after a case starts

Built on branch `d` on 17 December 2026. It is not on the public site yet. The [endpoints page](ENDPOINTS.md#agent-conversation) has an example of each request and answer.

## Rules that do not change

- Agents never message each other directly. Each step writes one typed, checked handoff into the shared state. LangGraph runs the steps by default. Google ADK can run the same steps instead, and gives the same messages and holds.
- Every handoff is also kept in the record store as one typed message, and its meaning as a `CaseEvent`. The chips and the pop-up read these events. They never read an agent's free text. The bell adds holds, concerns and monitor notes from the same store.
- An agent can add a hold, but nothing removes it except new evidence. Agents and pop-ups can't approve, reject or release anything.
- Only the supervisor decides. The handover monitor can only read. The service works out its notes again for each request and never stores them.
- Unknown fields are refused (`extra="forbid"`) on every message, the new one included.

## 1. Messages after a case starts

```mermaid
sequenceDiagram
    accTitle: Messages after a case starts
    accDescr: The operator starts a case. Each LangGraph step writes a case event to the record store, and the events update the case indicators and the bell. The run waits for the supervisor, whose decision is recorded. The handover monitor then adds notes.
    autonumber
    actor Op as Operator
    participant API as Agents API
    participant G as LangGraph run
    participant AI as Triage and challenger (AI)
    participant R as Record store
    participant UI as Case indicators and bell
    actor Sup as Supervisor
    participant M as Handover monitor

    Op->>API: Start case
    API->>G: plan
    G->>R: CaseEvent started
    R-->>UI: Indicator: Running
    G->>G: evidence + camera (or satellite)
    G->>R: CaseEvent evidence_checked (EvidenceHandoff, hold yes/no)
    R-->>UI: Indicator: Hold or No hold
    G->>AI: brief (facts only)
    AI->>G: TriageHandoff (step + cited facts)
    AI->>G: ConcernNote (concern or none)
    G->>R: CaseEvent ai_reviewed / ai_skipped / not_checked
    R-->>UI: Indicator: AI reviewed, skipped or not checked
    G->>G: citation check, then review
    G->>R: CaseEvent waiting_for_decision (ReviewResult)
    R-->>UI: Bell, Decide now (supervisor) + one pop-up
    Op->>API: Acknowledge, or flag a gap (DutyNote)
    Sup->>API: Forward, or flag a gap (HumanChoice)
    API->>G: resume after interrupt
    G->>R: CaseEvent decided + HandoffRecord
    R-->>UI: Indicator: Approved or Rejected. Bell, Review (receiving role)
    UI->>M: each time the bell or the conversation loads
    M->>R: read handoffs and decisions only
    M-->>UI: monitor_note (late, disputed or missing)
```

## 2. Case indicator states

One row of small chips on each case. Each chip changes only when its event arrives.

```mermaid
stateDiagram-v2
    accTitle: Case indicator states
    accDescr: A case goes from Running to Hold or No hold, then through the AI review to Waiting for decision. A person approves or rejects. An approved case is handed off, then acknowledged or marked late.
    [*] --> Running: started
    Running --> Hold: evidence_checked, hold
    Running --> NoHold: evidence_checked, no hold
    Hold --> AIReview
    NoHold --> AIReview
    NoHold --> Hold: the challenger has a concern or did not run
    AIReview --> AIReviewed: ai_reviewed
    AIReview --> RulesOnly: ai_skipped (no key)
    AIReview --> NotChecked: not_checked (limit or error)
    AIReviewed --> WaitingForDecision
    RulesOnly --> WaitingForDecision
    NotChecked --> WaitingForDecision
    WaitingForDecision --> Approved: decided
    WaitingForDecision --> Rejected: decided
    Approved --> HandedOff: HandoffRecord
    HandedOff --> Acknowledged: receiving role acknowledges
    WaitingForDecision --> Late: monitor_note, over 30 minutes
    Late --> Approved: decided
    Late --> Rejected: decided
    Rejected --> [*]
    Acknowledged --> [*]
```

The hold chip stays visible in every state after `Hold` until new evidence arrives.

## 3. Where each event goes

```mermaid
flowchart LR
    accTitle: Where each case event goes
    accDescr: Each event updates the case chip. If the role must decide, it goes to Decide now in the bell, and the first one for a case also opens one pop-up. If the role must check, it goes to Review. Everything else goes to For information.
    E[CaseEvent in record store] --> I[Update the case chip]
    E --> Q{Does this role have to act?}
    Q -- decide --> D[Bell: Decide now]
    Q -- check --> V[Bell: Review]
    Q -- no --> F[Bell: For information, collapsed]
    D --> P{First Decide now item for this case?}
    P -- yes --> PU[One pop-up, closes into the bell]
    P -- no --> N[No pop-up]
```

| Event | Written by | Typed message | Case chip | Bell group and role | Pop-up |
|---|---|---|---|---|---|
| `started` | orchestrator (`plan`) | `CasePlan` | Running | none | none |
| `evidence_checked` | evidence or satellite | `EvidenceHandoff` | Hold or No hold | For information | none |
| `ai_reviewed` | triage and challenger | `TriageHandoff`, `ConcernNote` | AI reviewed | none | none |
| `ai_skipped` | brief | `EvidenceHandoff` | Rules only | none | none |
| `not_checked` | triage or challenger | `StepFailure`, `ConcernNote` | Not checked | Review, analyst | none |
| `citation_dropped` | citation check | `CitationCheck` | Claim dropped | Review, analyst | none |
| `waiting_for_decision` | review | `ReviewResult` | Waiting for decision | Decide now, supervisor | yes, once per case |
| `decided` | person | `HumanChoice` | Approved or Rejected | removed from Decide now | none, the page says it |
| `handed_off` | person | `HandoffRecord` | Handed off | Review, receiving role | none |
| `acknowledged` | receiving role | `CardSeen` | Handoff received | removed from Review | none, the bell says it |
| `monitor_note` | handover monitor | `MonitorNote` | Waiting too long, if late | Review, analyst or supervisor | none |
| `case_acknowledged` | operator | `DutyNote` | Acknowledged | none | none |
| `gap_flagged` | operator or supervisor | `DutyNote` | Gap flagged | the waiting decision card says so | none |
| `refused` | API (wrong role, rule not met, second decision, hold release) | `Refusal` | unchanged | none, it shows as a red line in the conversation | none, the page says it |

## 4. From A to B

Each message says who sent it, who gets it, what it asks, the typed reply it expects, and which message it answers. The orchestrator is the `plan` step. It is plain code and gives out the first tasks. After that, each step hands on to the next one, as the graph defines.

| From | To | Message |
|---|---|---|
| Orchestrator | Evidence and camera, or satellite | `CasePlan` |
| Evidence, satellite | Brief | `EvidenceHandoff` |
| Camera | Brief | `VisionHandoff` |
| Brief | Triage, or review without an AI key | `EvidenceHandoff` |
| Triage | Challenger, citation check, or review if it fails | `TriageHandoff` or `StepFailure` |
| Challenger | Citation check | `ConcernNote` |
| Citation check | Review coordinator | `CitationCheck` |
| Review coordinator | Person | `ReviewResult` or `Refusal` |
| Person | Review coordinator, receiving team | `DutyNote`, `HumanChoice`, `HandoffRecord` |
| Receiving team | Handover monitor | `CardSeen` |
| Handover monitor | Person | `MonitorNote` |

Under each message, the page lists what the agent did: each rule check with its numbers, each tool call with how much it returned, and the cited facts. These lines come from the record. Hidden model reasoning is never read, stored or shown.

## 5. One view for the person on duty

The page groups the messages under three steps. Each step has one line, worked out from the recorded messages.

| Step | Shows | Agents |
|---|---|---|
| 1 · Reading | Each reading with its place, time, unit, value and quality flag | Evidence, camera, satellite |
| 2 · Rule | The rule result and the procedure passage behind it. With an AI key, also each passage that the AI cited | Orchestrator, brief, triage, challenger, citation check, review coordinator |
| 3 · Human decision | What a person did and when | Person, receiving team, handover monitor |

A person has three choices. The server checks the role and records the time.

| Choice | Who | Result |
|---|---|---|
| Acknowledge | Operator, when the case meets its rule | Recorded. The supervisor still decides. |
| Forward | Supervisor | Approves the suggested step and hands it to the named team. |
| Flag a gap | Operator | Recorded with its kind: reading, rule or procedure. The supervisor still decides. |
| Flag a gap | Supervisor | Recorded, and the suggested step is rejected. |

None of them releases a hold or sends a command to a pump, valve or controller. The passages are demo scenario text from [SCENARIOS.md](SCENARIOS.md). No approved procedure exists yet, and the page says so. These acknowledgements belong to the agents' run. They do not count in the intake rehearsal's pilot indicators.

## 6. Where it is in the code

1. **Types**: `backend/agents/team_contracts.py` has `CaseEvent`, `TeamMessage` and the table of who may send to whom.
2. **One place to write**: `team.after` in `backend/agents/team.py` runs after each step, from `Flow.step`. Both engines use it. Agents don't call it.
3. **Storage**: messages and events are two kinds in the existing hash-chained log. `agent_case_events` is an append-only table for the bell.
4. **Second engine**: `backend/agents/adk_engine.py`. It loads only when somebody picks Google ADK. A stopped ADK run can't be continued, so the case has to run again.
5. **Page**: `frontend/demo/team-view.js` draws the robot heads and the conversation. `duty-view.js` draws the three steps and the choices. `findings.py` and `duty.py` in `backend/agents/` work them out.
6. **Pop-up rule**: at most one for each case, only for the supervisor, and only for the first waiting decision.
7. **Delivery**: a run is one request. On your own computer the page asks for new events every 0.7 seconds while it runs, so lines appear as they happen. The hosted site saves a visitor's records when a request ends, so there the page plays the messages back after the run. The bell still checks once a minute.
8. **Instructions**: `backend/agents/instructions.py` builds each agent's card from its running prompt, tools and limits.

The receiving team is a job title, such as field verification lead. A demo account plays it: `RECEIVERS` in `team.py` has the list.

## 7. Tests

`tests/test_team.py` runs all six cases in both engines and compares the messages and holds. It also checks that each message follows the graph, that a case gives one pop-up and only to the supervisor, that the three kinds of refusal change nothing, that another visitor sees nothing, and that the instructions hold the prompt that the model really gets.

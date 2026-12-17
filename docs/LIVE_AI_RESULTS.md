# Real AI test results

Each product case runs once with a real AI model, through the same addresses that the page uses. It takes the full path: data, the agents in LangGraph, checked messages between them, then a person's decision. After the cases, Hydro answers one question in English, Portuguese and Thai.

One run shows that the path works with that model. It does not measure how good the AI is. The fixed rules decide which steps are permitted and which cases stay on hold, so the AI can add a hold but never end one. The intake, flood and water readings are synthetic. The two satellite images are public research data, and their model is not approved for decisions.

Run it again with `bash scripts/ai_matrix.sh --provider groq`, or another provider. Add `--missing` to run only what that provider has not answered yet. The key goes into one hidden prompt and is never saved. Then run `.venv/bin/python scripts/ai_matrix.py --write` to update this page.

A case passes when the AI answered, the step is permitted, the hold follows the rules, each cited fact exists, and the handoff to a person works. "Handoff tried" names what the test attempts at the end:

| Handoff | What must happen |
|---|---|
| approved, rejected | The supervisor's decision is recorded and the hold stays as it was |
| wrong role | An analyst tries to decide and is refused. Then the supervisor decides |
| tries to clear the hold | A decision that also sends "no hold" is refused. Then a normal one is accepted |
| decided by a colleague | Another supervisor of the team decides. The first one is then too late |
| decided twice | The second decision is refused |

**Status: not complete.** The satellite cases and the Hydro questions have no real AI answer in this test yet, because the Groq key reached its daily limit and the OpenRouter account had no credit.

<!-- results -->
### OpenRouter

No AI answer, 2026-12-17 11:44 UTC. Stopped early: QUOTA at SAT-01.

| Case | Data | Answer | Suggested step | Hold | Sources checked | Handoff tried | Result | AI time | Tokens | Cost |
|---|---|---|---|---|---|---|---|---|---|---|
| SAT-01 | PUBLIC_RESEARCH | RULES_FALLBACK (QUOTA) | SEND_TO_SATELLITE_ANALYST | Yes | Yes | decided by a colleague | Look | 0.0 s | 0 | Not reported |

Not run: SAT-02, INTAKE-01, INTAKE-02, FLOOD-01, WATER-01, Hydro.

### Groq

Model `openai/gpt-oss-120b`, 2026-12-17 11:30 UTC. Stopped early: QUOTA at WATER-01.

| Case | Data | Answer | Suggested step | Hold | Sources checked | Handoff tried | Result | AI time | Tokens | Cost |
|---|---|---|---|---|---|---|---|---|---|---|
| INTAKE-01 | SYNTHETIC | AI_ASSISTED | REFER_WATER_QUALITY | No | Yes | approved | Pass | 3.5 s | 3,263 | Not reported |
| INTAKE-02 | SYNTHETIC | AI_ASSISTED | REQUEST_MORE_EVIDENCE | Yes | Yes | rejected | Pass | 4.8 s | 3,200 | Not reported |
| FLOOD-01 | SYNTHETIC | AI_ASSISTED | REQUEST_FIELD_CHECK | Yes | Yes | wrong role | Pass | 3.1 s | 3,374 | Not reported |
| WATER-01 | SYNTHETIC | AI_ASSISTED (QUOTA) | REQUEST_LAB_SAMPLE | Yes | Yes | tries to clear the hold | Look | 2.5 s | 2,486 | Not reported |

Not run: SAT-01, SAT-02, Hydro.

Image questions: not tested. This Groq model cannot read images.
<!-- /results -->

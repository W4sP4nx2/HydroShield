// Written by scripts/compare_agent_engines.py. Synthetic cases and fixed stand-in models.
const FRAMEWORK_REPLAY_RECEIPT = {
  "review_cases": 30,
  "handoff_scenarios": 18,
  "repeats": 10,
  "provider_calls": 0,
  "langgraph_in_memory_p50_ms": 5.4,
  "status": "MATCHED",
  "engines": {
    "direct_python": {
      "label": "Direct Python",
      "status": "RUN",
      "runs": 318,
      "matched_runs": 318,
      "missed_blockers": 0,
      "false_blockers": 0,
      "broken_handoffs": 8,
      "broken_handoffs_let_through": 0,
      "notes_expected": 5,
      "notes_fired": 5,
      "person_expected": 314,
      "person_reached": 314,
      "p50_ms": 3.4,
      "p95_ms": 4.2
    },
    "langgraph": {
      "label": "LangGraph",
      "status": "RUN",
      "runs": 318,
      "matched_runs": 318,
      "missed_blockers": 0,
      "false_blockers": 0,
      "broken_handoffs": 8,
      "broken_handoffs_let_through": 0,
      "notes_expected": 5,
      "notes_fired": 5,
      "person_expected": 314,
      "person_reached": 314,
      "p50_ms": 28.2,
      "p95_ms": 42.1
    },
    "google_adk": {
      "label": "Google ADK",
      "status": "RUN",
      "runs": 318,
      "matched_runs": 318,
      "missed_blockers": 0,
      "false_blockers": 0,
      "broken_handoffs": 8,
      "broken_handoffs_let_through": 0,
      "notes_expected": 5,
      "notes_fired": 5,
      "person_expected": 314,
      "person_reached": 314,
      "p50_ms": 71.1,
      "p95_ms": 82.0
    }
  },
  "recorded_at_utc": "2026-12-17T05:23:01+00:00",
  "machine": "Darwin arm64",
  "versions": {
    "langgraph": "1.3.4",
    "google-adk": "2.15.1",
    "pydantic": "2.14.4"
  }
};

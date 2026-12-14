# Requirements traceability matrix

This matrix prevents the product claim, implementation, experiments, and thesis
report from drifting apart. `Implemented` means code or documentation exists;
it does not mean field effectiveness is proven.

| Requirement | Product evidence | Implementation evidence | Verification | State |
| --- | --- | --- | --- | --- |
| FR-01/02 source contracts | PRD sections 5-7; `configs/evidence_contract.yaml` | `src/hydroshield/evidence_contract.py` | `tests/test_evidence_contract.py` | Implemented on fixtures |
| FR-03 water-quality trigger without camera | PRD section 3; `configs/staged_water_risk.yaml` | frozen rule findings in `case_engine.py`; explicit abnormal lab interpretation; staged trigger IDs | sensor-only, normal/abnormal lab, and camera-only tests | Implemented on fixtures |
| FR-04 optional camera context | PRD section 3 | `vision_context_status` in case envelope | degraded/absent camera tests | Implemented on fixtures |
| FR-05 exact-scope reference join | PRD FR-05 | `assemble_case_envelope` | cross-station negative test | Implemented on fixtures |
| FR-06 policy gate | PRD FR-06 | effective-policy validation and `rag_eligible` | policy and case tests | Implemented on fixtures |
| FR-07 fail closed | PRD FR-07 | validation reports, review state, backend audit gate | negative-path unit tests | Partially implemented; end-to-end red team missing |
| FR-08 two headline outcomes | PRD section 4 | `acknowledgement_time_summary`; explicit-denominator `false_reviews_per_station_day` | metric unit tests | Implemented; pilot data missing |
| FR-09 grouped vision split | PRD FR-09 | manifest/group audit pipeline | manifest tests | Implemented; target data missing |
| FR-10 vision release gate | PRD section 4 | evaluation and ONNX parity modules | unit tests only | Candidate artifact and benchmark missing |
| FR-11 human authority | PRD sections 1, 3, 6 | claim ceiling and no command integration | case tests; operator protocol pending | Architecture fixture-tested; field protocol missing |
| FR-12 governed ledger payload | PRD FR-12; ADR-011 | `backend/app/audit.py` typed proposal, exact digest and hash chain | governed-write, expiry, replay and role-separation tests | Implemented on fixtures; managed identity missing |
| FR-13 pilot metrics endpoint | PRD FR-13 | `POST /metrics/pilot/evaluate` | API test with missing acknowledgement, false review and missed event | Calculation fixture-tested; persistence absent; bearer authentication only when configured, so the authentication requirement remains open |
| FR-14 controlled manifest | PRD FR-14 | manifest builder/auditor, SHA-256 verification, authorization/quality/split fields | data-contract and leakage tests | Implemented; target manifest missing |
| Data readiness gate | PRD sections 7-8; readiness walkthrough | `readiness.py`; blocked example receipt | hard-gate tests | Implemented; target receipt missing |
| Model readiness gate | Equations sections 4-6 | `telemetry.py`; signed detector/calibration/evaluation artifacts | persistence, zero-MAD and tamper tests | Implemented; approved artifact missing |
| Service readiness gate | Readiness walkthrough | HMAC release validation; `/health`, `/ready`, `/cases/evaluate` | health-only, signed-release and API tests | Implemented; approved release missing |
| Minimal thesis data lifecycle | ADR-002; data-engineering next steps | existing manifest, contract, case and pilot-metric modules | Full fixture test suite; target replay required | Architecture fixture-tested; external gates missing |
| ClimateBench v2 disposition | ADR-002; research-source register | `configs/datasets.yaml` records method-only role | Document/config review; no ClimateBench score claimed | Accepted as design reference, not product benchmark |
| FR-15 mathematical data contract | maths reference; product-thesis equations; data-engineering plan | tested data-quality, telemetry and pilot-metric functions | `tests/test_data_engineering_math.py`, notebook, metric, readiness and API tests | Implemented on fixtures; frozen target metric receipt missing |
| FR-16 NIST CSF current/target profile | PRD FR-16; ADR-003 | `configs/nist_csf_profile.yaml` | `tests/test_security_profile.py` | Profile implemented; owner approval and target evidence missing |
| FR-17 deny-by-default identity and audit | PRD FR-17; ADR-003; ADR-011 | hashed token registry, least-privilege roles, approval separation and SQLite hash chain | role, unauthorized-write, exact-digest, expiry and replay tests | Implemented for local research; managed identity, revocation service and security review missing |
| FR-18 governed RAG corpus and index | PRD FR-18; ADR-003 RAG contract | deterministic chunks, exact-scope pre-filter, index/corpus manifests and citation/action gates | lineage and cross-scope fixture tests; poisoning, revocation and target relevance suite incomplete | Implemented on fixtures; no approved utility corpus |
| FR-19 fallback, recovery and incident response | PRD FR-19; ADR-003 availability contract | fail-closed state and deterministic path exist | Fault injection, manual fallback, backup/restore, incident exercise and measured RTO/RPO missing | Critical pilot gap |
| FR-20 capacity and tenant boundary | PRD FR-20; ADR-011 deployment profiles | non-root read-only Docker profile and single-process local research stack | Named-profile load envelope and cross-tenant isolation test missing | Critical pilot gap |
| FR-22 governed optional agents | PRD FR-22; ADR-011 | direct Python baseline, optional LangChain adapter, local stdio MCP client/server and disabled Ollama | MCP client, role and governed-write fixture tests; runtime and red-team suite incomplete | Research architecture implemented; no agent-benefit result |

## Promotion rule

No thesis result may be described as field impact unless its data row includes a
named site, period, denominator, baseline definition, revision set, missingness,
and operator adjudication. Public proxy scores remain labelled exploratory.

The server process may be healthy while analysis remains unavailable. Only a
valid approved release bundle changes service state from `NOT_READY` to `READY`.
That release state is necessary but not sufficient for a pilot: FR-16 through
FR-20 also require their own revision-bound security, RAG, recovery and capacity
evidence.

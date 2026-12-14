# Indicator release checklist · v5

**Scope** Local research demo for a reviewer comparing supervised turbidity classifiers against current FNU. An engineer verifies the build. A reviewer independently checks the evidence. An operator must validate usefulness in a separate study. Keep the original LoRA weights frozen and the independent review requirement in force.

## Dependencies and build identity

Counts apply to separate, overlapping profiles. The 13 December 2026 inventory is a baseline for comparison.

| Profile | What is controlled | Check |
| --- | --- | --- |
| Research | [17 direct declarations](../../pyproject.toml), 2 exact. [125 external lock entries](../../uv.lock). | The local Python 3.12 environment passed dependency consistency for 176 installed distributions. Hugging Face Hub was 1.33.0 versus 2.5.0 in the lock. Resolve or isolate this drift before claiming an exact rebuild. |
| Edge | [9 direct](../../backend/requirements-edge.txt), [51 hash-locked](../../backend/requirements-edge.lock.txt), 49 installed in each tested Linux profile (`outputs/EDGE_DEPENDENCY_LOCK_QA_2026-12-10.json`). | Rebuild the edge runtime separately. Keep training packages out of the server. |
| Other profiles | [74 Colab packages](../notebooks/requirements-colab-cu130.lock.txt), 72 pins plus 2 hashed wheels. [5 optional agent pins](../notebooks/requirements-agents.txt). | The A2A SDK client runs separately. PEFT 0.22.0 was installed for the formatter outside the project lock. The rise models use local PyTorch LoRA layers. |

- [ ] Rebuild from the [dashboard runbook](../INTAKE_REHEARSAL.md#build-and-inspect-the-product). Record source identity, receipt and model hashes, Python, OS, browser, versions, command, results, elapsed time and skips. Use disposable state. Any changed digest needs a fresh check.
- [ ] Confirm both HTML files are identical. Verify the receipt's schema, evidence digest and whole-file digest against discovery. A matching revision means the dashboard and agent reference the same research result. Historical forecasts, a recent public observation and operational approval remain separate.

## Verification run

Run in the populated research environment. Browser tests need Playwright and a compatible Chromium. Record missing prerequisites as unverified. This run uses temporary output paths and leaves the original evidence intact.

```sh
cd "$HOME/Desktop/HydroShield"
qa_dir=$(mktemp -d)
export PYTHONPATH=src:.:tests PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
uv pip check --python .venv/bin/python
cmp frontend/demo/HydroShield-product-demo.html outputs/HydroShield-product-demo.html
shasum -a 256 outputs/HydroShield-product-demo.html outputs/HydroShield-public-study-v5.json \
  outputs/Station-replay/shared/summary.json outputs/Station-replay/shared/metrics.csv outputs/Station-replay/shared/upstream.csv
.venv/bin/python tests/verify_external_rise.py --data-root ../HydroShield-data --output "$qa_dir/independent.json"
cmp "$qa_dir/independent.json" outputs/Station-replay/HydroShield-independent-check.json
.venv/bin/python tests/verify_upstream_monthly.py "$qa_dir/matched.csv"
cmp "$qa_dir/matched.csv" outputs/Station-replay/upstream/monthly/matched.csv
.venv/bin/python -m pytest -o addopts='' -q -ra -p no:cacheprovider
.venv/bin/python tests/run_a2a_indicator_profile.py --source outputs/HydroShield-public-study-v5.json --shared-summary outputs/Station-replay/shared/summary.json --seconds 180 --output "$qa_dir/profile.json"
.venv/bin/python tests/verify_shared_reviews.py --root outputs/Station-replay/shared \
  --models ../HydroShield-data/models/usgs-rise-study-v1 --output "$qa_dir/shared.json"
cmp "$qa_dir/shared.json" outputs/Station-replay/shared/independent.json
.venv/bin/python tests/verify_cap_conflicts.py
.venv/bin/python tests/verify_shared_upstream.py
```

| Gate | Exit evidence |
| --- | --- |
| Independent replay | [Independent verifier](../../tests/verify_external_rise.py) reproduces Hackberry results and all trace fields from raw observations and frozen artifacts. Zero differences. [Delay tests](../../tests/test_rise_delay.py) recount both stations, all seven delays, gaps, midnight rollover and repeats. |
| A2A and routing | Run the [SDK smoke](../A2A_AGENT_CONTRACT.md#independent-client-test) with v5, a disposable bearer and a new server. Anonymous invocation must return 401. Verify authorized parity, disabled operations and unsupported version errors. Cross-session routing must fail. A completed proposal remains pending human approval with no audit action. |
| Revision and cache | Check **Technical settings → Agent contracts** on v5. Start another disposable server using an approved v4 packet with the v5 dashboard and verify a visible mismatch. During a valid v5 process, test changed bytes and another approved revision using disposable copies. Both must return 503. Confirm stable discovery and successful recovery with the original bytes. Clear stale details on failed refresh. |
| Load and recovery | The local ASGI profile checks sequential, concurrent, burst and one-minute sustained requests. Require zero incorrect responses and no reused response IDs. Record p50, p95 and maximum latency. Long endurance, inference throughput and network latency require separate measurements. |
| Browser | Check 1440, 390 and 320 px widths, keyboard focus, deep links, reload, station changes and unavailable inputs. Keep the chart free of future readings before reveal. Gaps must withhold scores. The optional current observation never triggers inference. Run the [human alpha](DASHBOARD_ALPHA_UAT.md) separately. |

## Delay and workload reference

In **Indicators → Review timing**, select Hackberry Bay. Verify that **Equal reviews each month** is the default. At zero delay LoRA and current FNU give 36 and 41 early warnings for 146 reviews each at 30 minutes, then 68 and 70 for 137 reviews each at two hours. Select the 30-minute delay button. Confirm 0 and 0, then 35 and 31. False reviews stay at 109 and 104, then 66 and 64. [Monthly comparison](../../tests/fixtures/public/Station-replay/delay/monthly.csv)

Select **Original daily selections** and check all seven delay buttons against this table. Count distinct warnings arriving **strictly before** the crossing among 310 reachable rises. Each row holds selections fixed. Arrival exactly at the crossing leaves zero warning time. Neither a late detection nor an unknown becomes a false review.

| Method and horizon | Reviews | 0 min | 15 min | 30 min | 45 min | 60 min | 90 min | 120 min |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| LoRA · 30 min | 164 | 39 | 39 | 0 | 0 | 0 | 0 | 0 |
| Current FNU · 30 min | 147 | 41 | 41 | 0 | 0 | 0 | 0 | 0 |
| LoRA · 2 h | 138 | 69 | 69 | 35 | 35 | 21 | 9 | 0 |
| Current FNU · 2 h | 147 | 73 | 73 | 32 | 32 | 19 | 11 | 0 |

The [two LoRA schedules](../../tests/fixtures/public/Station-replay/delay/joint.csv) overlap 97 times. Their 302 selections give 205 distinct times on 164 UTC days, including 41 days with two checks. Empire should show 46 distinct times on 40 days. [Reassigning reviews by receipt day](../../tests/fixtures/public/Station-replay/delay/sensitivity.csv) is a separate simulation. At 30 minutes of delay, **Daily cap at receipt** should show 35 early warnings each in the two-hour window. **Equal reviews for the year** should show 35 and 29. These are simulated delays. Actual arrival times remain unknown. Compare equal review counts before ranking methods.

## Outstanding decisions

| Priority and assumption | Owner and estimate after prerequisites arrive | Evidence needed |
| --- | --- | --- |
| P1 · People can read the indicators | QA and product owner, 1–2 days for checks and one week for alpha | Human results for the five core and three v5 tasks. Zero unintended actions. Record help, time and failed tasks. |
| P1 · Forecasts add warning time | Data steward and independent ML reviewer, 2–5 days to freeze a study design | Verify arrival clocks and high-flow coverage. Require more detections at equal workload without extra false or unknown reviews on fresh evidence. Prior feature limitations (`outputs/Station-replay/upstream/README.md`) |
| P0 for field use · Operators benefit | Seqwater and study owner, 1–2 days to reconcile authorized inputs, then 2–4 weeks for a scoped shadow study after approval | Validate six record types (`outputs/Seqwater-Mt-Crosby-reply-checklist.md`) and both workflows. Target ≥25% lower median acknowledgement delay with preserved coverage and no increase in misses or false reviews per eligible day. |

Keep any affected scope on hold for open S0 or S1 defects. Record impact, urgency, reproduction steps, planned and actual dates, owner, retest and regression results using the [QA roadmap](../QA_RELEASE_ROADMAP.md#defect-triage-leakage-and-release-slippage). A passed local test cannot certify human acceptance, provider quality or field readiness.

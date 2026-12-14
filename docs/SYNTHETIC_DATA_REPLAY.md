# Data handoff into pre-training review

Run this offline before changing a reviewer, source schema or orchestration
dependency. The input is a known fictional IoT schedule and normalized
observations. The replay exercises the same six reviewers as the pre-training
control plane. It measures review logic and data handling.

## Run the replay and evaluate changes

From the source workspace, using the existing environment with LangGraph:

```zsh
cd "$HOME/Desktop/HydroShield"
replay_dir="$(mktemp -d)"
uv run --no-sync python -m hydroshield.cli.replay_pretraining \
  --input configs/pretraining_replay.synthetic.json --registry "$replay_dir"
uv run --no-sync pytest -q tests/test_pretraining_replay.py tests/test_agent_benchmark.py
```

The [fixture](../configs/pretraining_replay.synthetic.json) yields
`FIXTURE_PASS` with six passing reviewers and `training_permitted=false`.
A review hold writes a hash-verified receipt and exits 1. A malformed packet
exits 2. The receipt records both engines' agreed disposition, counts, blocker
codes, and evidence, split and equation digests. It holds no raw readings.

| Step | What enters the control plane | Effect on the pipeline |
| --- | --- | --- |
| Freeze the expected schedule | Observation IDs, UTC timestamps, dependency groups and train/calibration/test roles | Defines the denominator before rows arrive. Groups crossing roles block review. |
| Inject normalized observations | Strict Pydantic fixture schema, one reading per scheduled slot, unit `1`, range 0–1, exact timestamp | Missing rows reduce completeness. Duplicate, unknown, invalid or mistimed rows are unusable and yield a hold. Shape or caller-supplied authority fields fail intake. |
| Derive receipts | Canonical input SHA-256, complete/valid counts, frozen split audit and population stability index (PSI) on train vs calibration | Direct Python and fixed LangGraph must agree on all six reviewer findings. PSI is diagnostic. An empty diagnostic split is held without filling values. |
| Check the disposition | `FIXTURE_PASS` or `HOLD`, matching evidence and report digests | No fixture can set human approval or reach the trainer. Separate reviewer cases test forbidden tools and aggregate-only Gemini output. |

The tests specify expected blockers before running either engine. They exercise
missing readings, units, timestamps, duplicate and unknown IDs, split leakage,
an empty diagnostic split, drift, schema failures and forged approval. Use
the [frozen matched benchmark](PRETRAINING_MULTI_AGENT_REVIEW.md) for the
older receipt-level cases. Matching behavior across the engines verifies
the wiring. A provider evaluation needs independently reviewed cases.

## Next inputs for each track

1. **MaSTr1325.** Finalize the human decision on all 22 flagged groups. Use the
   [duplicate-review workflow](MASTR1325_DUPLICATE_REVIEW_GATE.md) to refreeze
   the reviewed manifest. Generate fresh data and project ZIPs, register their
   hashes with the approved authorization, then verify the exact inputs in
   Colab. Run smoke, ten-image overfit, calibration-selected training, parity,
   locked test and a named-device benchmark.
   [Colab runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md).
2. **Satellite.** Keep Sentinel/IMERG receipts on the public evidence branch.
   Freeze the date window, granularity, reference extent and independent
   event grouping before attempting a separate flood eval.
   [MVP architecture](MVP_ARCHITECTURE.md).
3. **Water, wastewater and defensive OT data.** Start from the authorized
   source inventory. Freeze station/time/tag contracts and an expected
   schedule by scope before loading observations. Compute local quality
   and split receipts from those records. Require a separately authorized
   real-data adapter and human scope review before any provider experiment.
   [Readiness walkthrough](DATA_MODEL_SERVICE_READINESS.md).
4. **Provider evaluation.** Once an independently adjudicated case set is
   frozen, compare Gemini's tool-free critic against the deterministic review.
   Measure missed and false blockers, unsupported citations, override rate,
   latency and cost. Use OpenRouter on separately approved cited presentation
   inputs and measure summary/translation fidelity and cache behavior.
   [Provider and gate decision](ADR-013-ADVISORY-PROVIDERS-AND-TRAINING-GATES.md).

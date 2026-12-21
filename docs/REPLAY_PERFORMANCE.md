# Replay performance and evaluation checklist

Open [Technical settings → System overview](http://localhost:8765/#system) and expand **Evaluation checklist**. The table compares the same workload on two engines. Refresh rereads an existing local report. It never starts a build or sends sensor records to a provider.

## Reproduce the local check

Use the checkout's Python 3.12 environment and Rust 1.97.1 with Cargo, rustfmt and Clippy. The private environment setting `RUST_VERSION` and [toolchain pin](../src/replay-rs/rust-toolchain.toml) agree on 1.97.1. The [Cargo manifest](../src/replay-rs/Cargo.toml) declares 1.97 as the minimum compiler series. The build checks the actual compiler against the exact pin and any exported version. The public environment template leaves values blank. See the [Rust documentation](https://doc.rust-lang.org/stable/) and [Cargo compiler compatibility reference](https://doc.rust-lang.org/stable/cargo/reference/rust-version.html).

Run these commands in the repository root. The evaluation requires the existing public Queensland CSV under the named data directory. The script verifies the pinned file digest and FNU unit before use. It does not download data or train models.

```sh
.venv/bin/python -B scripts/build_replay.py
HYDROSHIELD_REPLAY_ENGINE=python .venv/bin/python -B -m pytest -q tests/test_intake_capture.py tests/test_intake_replay.py tests/test_buoy_windows.py tests/test_colmslie_workload.py tests/test_intake_comparison.py tests/test_attach_intake_reviews.py tests/test_build_intake_base.py
HYDROSHIELD_REPLAY_ENGINE=rust .venv/bin/python -B -m pytest -q tests/test_intake_capture.py tests/test_intake_replay.py tests/test_buoy_windows.py tests/test_colmslie_workload.py tests/test_intake_comparison.py tests/test_attach_intake_reviews.py tests/test_build_intake_base.py
.venv/bin/python -B -m pytest -q tests/test_replay_worker.py tests/test_replay_performance_browser.py
.venv/bin/python -B scripts/evaluate_replay.py --data-root "$HOME/Desktop/HydroShield-data" --repeats 7
npm --prefix frontend test
bash scripts/run_demo.sh --keep
```

The browser test needs Playwright and Chromium. Check for skipped tests. The Rust comparison tests require the built worker. Keep a running local dashboard open and use **Refresh** if only the evaluation changed. After changing the Python service or browser source, restart with `--keep` to retain review records.

If the full browser suite is missing the offline review pages, run `.venv/bin/python -B scripts/prepare_review_views.py --data-root "$HOME/Desktop/HydroShield-data"`. It checks the saved evidence and rebuilds missing HTML in `outputs/Local-review/`. It refuses to replace different pages or approve a review.

## What changed

| Path | Previous cost | Change | Invariant |
| --- | --- | --- | --- |
| [Capture](../src/hydroshield/evaluation/intake_capture.py) | Rebuilt the elapsed grid and all episodes on every arrival. Doubling synthetic slots from 1,024 to 2,048 took a single reference run from 0.51 to 2.11 s. | The [Rust scan](../src/replay-rs/src/arrivals.rs) maintains disjoint high runs and previously surfaced window ranges. A batch at one ingestion time is applied together. Only newly high positions can introduce a qualifying window. | The replay exposes an offer only at its eligible arrival tick. A late conflicting version never rewrites an earlier offer. Python rechecks supporting readings before constructing a receipt. |
| [Historical replay](../src/hydroshield/evaluation/turbidity_replay.py) | Each overlapping persistence window scanned up to its entire width repeatedly. | [Rust](../src/replay-rs/src/main.rs) adds the incoming state and removes the outgoing one. Work grows linearly with the number of slots. | Missing or held data take precedence. Equality depends on the configured comparator. Gaps break an episode. |
| [Verified event lookup](../src/hydroshield/evaluation/intake_replay.py) | Every event visited every candidate episode twice. | Binary search finds the first possible episode. Check its predecessor for carry-in and its successor for ambiguity. | Search bounds remain inclusive. Disjoint episodes stay in chronological order. Missing evidence leaves the clock unresolved. |
| [Buoy preparation](../src/hydroshield/evaluation/buoy_windows.py) | Repeated dictionary creation, twelve timestamp lookups for each origin and feature work repeated across horizons. | Project only required CSV columns, scan each partition's availability grid with Rust, and reuse causal features for the two horizons. | Discard every repeated timestamp here, preserve native FNU, fit the cutoff on base data only, and never cross a split with a history or target. |

The [worker bridge](../src/hydroshield/evaluation/replay_worker.py) uses a short-lived local process and a versioned binary pipe. No third-party Rust crates, network, API keys, source identifiers, raw readings, or case texts are required. A frame includes a four-byte HSR1 marker, a one-byte operation, a little-endian 32-bit width and the payload. W carries one state byte per slot. A carries 32-bit slot transitions and eligible tick markers. The response contains window codes or ordered pairs of tick and qualification positions. The frame limit is 64 MiB and the worker timeout is 15 seconds. Invalid responses, timeouts and unexpected exits stop the request.

## Evaluation contract

The [runner](../scripts/evaluate_replay.py) alternates the engine order and discards one warm-up per engine. Each timed run includes Python orchestration, worker startup, the pipe and result reconstruction. Building, fixture generation, output hashing and report writing are outside the timer. Input parsing is included for the public CSV. The reference uses the current Python path with the same shared preprocessing. Gains include algorithm changes and cannot be attributed entirely to language choice.

| Workload | Required evidence | Minimum Python median divided by Rust median |
| --- | --- | --- |
| 2,048 synthetic one-minute slots | Identical sealed receipt, including supporting records, offer order, timestamps and identifiers. Match the pre-change digest. | 5× |
| 65,536 synthetic slots, width 60 | Identical slot and window counts and episode boundaries. Differential tests also compare complete objects. | 1.05× |
| 68,158 pinned public rows | Identical 30 and 120 minute feature sets, labels, sample order and split summaries. Match the pre-change digest. | 1× |

Every measured output must agree. [Report validation](../src/hydroshield/evaluation/replay_report.py) recomputes checks from the sample times and hashes. It records the median and nearest-rank p95. With seven samples p95 is the slowest sample. Use more repetitions and an idle machine for capacity planning. A failed threshold or mismatch returns a nonzero exit. A dated report in `runs/` preserves raw times. The last completed report is published atomically to `tmp/replay-engine/evaluation.json`. The local route `GET /demo/replay/performance` checks the worker and source fingerprints and returns only aggregate metrics. Hosted deployments cannot use that route.

## Local measurements

The run on 20 December 2026 at 11:34 UTC used macOS on arm64, Python 3.12.3 and Rust 1.97.1. All three workloads passed. Each pair of columns gives median and p95 elapsed times in milliseconds over seven measured runs per engine. These figures describe this machine and workload. The dashboard reads the latest matching report independently.

| Workload | Python median | Python p95 | With Rust median | With Rust p95 | Median speedup |
| --- | ---: | ---: | ---: | ---: | ---: |
| Arrival replay | 3,459.768 | 4,287.613 | 32.520 | 38.467 | 106.39× |
| Rolling windows | 124.485 | 126.562 | 72.408 | 77.431 | 1.72× |
| Public buoy preparation | 692.498 | 788.717 | 531.121 | 607.640 | 1.30× |

## Checklist for a change

- [ ] Confirm the pinned compiler, locked offline build, formatting, warning-free Clippy and Rust unit tests. Do not publish the binary or local environment.
- [ ] Verify the input file, permission, unit, schedule, cutoff, local dates and split boundaries. Stop if a required input is unavailable.
- [ ] Compare Python and Rust on strict and inclusive thresholds, width one, delayed arrivals, tied arrivals, exact duplicates, conflicts, missing readings, ineligible dates, mature follow-up and records arriving beyond the cutoff.
- [ ] Check causal views and identical sealed receipts. A missing sensor reading stays on hold. No laboratory measurement, model output or reviewer may fill a missing slot.
- [ ] Require parity and all median targets. Review raw timings and p95. Recheck after any source, compiler or binary change.
- [ ] Verify the dashboard on mobile and desktop, stale-report fallback, signed roles and the separate operator and supervisor actions. Rehearse the [product walkthrough](WALKTHROUGH.md) on isolated demo records.
- [ ] Preserve unresolved evidence and report any skipped tests separately. Hardware, validation coverage, costs, independent review and pilot value require their own evidence before deployment.

## Use and rollback

`HYDROSHIELD_REPLAY_ENGINE=auto` is the default. It requires a matching passed report and uses Rust for captures with at least 128 rows or more than 4,096 scheduled slots, historical grids of at least 16,384 slots, and public partitions with at least 4,096 usable readings. Smaller workloads stay in Python to avoid process startup. `python` forces the reference path for a comparison or rollback. `rust` requires a current build for every batch and is intended for validation before automatic selection. An unknown mode is an error. No process accepts a path, command or query from the browser.

These checks cover processing behavior on one development computer. The optional worker requires the source checkout and its local build. The Python fallback still rescans history during capture. The worker holds a bounded input frame and in-memory interval indexes. Python still materializes validated rows, output objects and historical grids. Hashes detect drift within the trusted local workspace and do not attest independent approval. The tests do not establish operational throughput, model accuracy, station independence, true arrival times for archived data, or the value of an operator pilot. See [current limitations](CURRENT_LIMITATIONS_AND_NEXT_STEPS.md) and the [specification](../spec.md).

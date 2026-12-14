# Colab upload handoff

## Current local training snapshot

The current source package binds the verified ZIPs, authorization and LoRA
rank to each named Colab run. Warm checkpoint selection uses a fixed set
of reference masks with a scored boundary. The package retains split-scoped checks and reserves the
locked evaluation attempt before opening test files. Package record (`../HydroShield-data/colab/prepared-source-2026-12-12-fixed-calibration-boundary/PROJECT_PACKAGE.json`)

Run the matching source-only T4 preflight notebook (`../HydroShield-data/colab/prepared-source-2026-12-12-fixed-calibration-boundary/hydroshield_colab_archive_t4_preflight.ipynb`)
with the sibling `HydroShield-project.zip`. This preflight uses generated
inputs and can run before the visual review is complete. The older Drive T4
receipt covers the archive identified in the next section.

Once the visual review is complete, the local refreeze command (`../HydroShield-data/colab/prepared-source-2026-12-12-fixed-calibration-boundary/LOCAL_REFREEZE.md`)
prepares a reviewed data archive against the same source ZIP. Check the
JSON downloaded from the source-only preflight against the prepared archive.

```sh
prep="$HOME/Desktop/HydroShield-data/colab/prepared-source-2026-12-12-fixed-calibration-boundary"
archive_tag="$(.venv/bin/python -c 'import json, sys; print(json.load(open(sys.argv[1]))["archive_sha256"][:8])' "$prep/PROJECT_PACKAGE.json")"
uv run --offline --no-sync python -m hydroshield.cli.verify_colab_preflight \
  --prepared-dir "$prep" \
  --receipt "$HOME/Downloads/COLAB_CUDA_RANK8_PREFLIGHT_${archive_tag}.json"
```

The verifier checks the exact ZIP, lock, test, Python, pinned PyTorch wheels,
CUDA and tested ranks. It emits the receipt digest for the handoff log. Keep
that output with the original Colab run evidence. The check establishes local
consistency for generated-image resume evidence. Before gradient work, the
training notebook must separately verify the reviewed data, input registry
and owner authorization in the live runtime.

### Prepare the local Colab upload

After the refreeze, run this from the Desktop source workspace. Use the
existing issued authorization and a new output directory on the Mac.

```sh
data="$HOME/Desktop/HydroShield-data"
prep="$data/colab/prepared-source-2026-12-12-fixed-calibration-boundary"
archive_tag="$(.venv/bin/python -c 'import json, sys; print(json.load(open(sys.argv[1]))["archive_sha256"][:8])' "$prep/PROJECT_PACKAGE.json")"
uv run --offline --no-sync python -m hydroshield.cli.prepare_colab_upload \
  --prepared-dir "$prep" \
  --reviewed-dir "$data/mastr1325/reviewed-${archive_tag}" \
  --authorization "$data/colab/RUN_AUTHORIZATION.json" \
  --output "$data/colab/upload-${archive_tag}"
```

The command binds the project ZIP to the local refreeze, verifies the data
ZIP and its review evidence, and checks the owner authorization against the
archived profile and manifest. The destination contains a matching training
notebook, a local handoff receipt, and an `upload/` directory containing the
three inputs and their new `COLAB_INPUTS.json`. Stage only the four files in
`upload/` and use the notebook from the same handoff. The local receipt
authorizes no gradient work.

Pass `--t4-receipt` to record a successful source-only run for that ZIP when
available. The training notebook performs the exact live T4 preflight and
input verification before any gradient stages, including when a source-only
receipt is available. If staging fails before publication, fix the cause and
retry with the same fresh destination. A successful handoff remains immutable.

## Earlier staged rank-8 snapshot

The saved rank-8 notebook and Drive version 12 preserve the first staged
MaSTr1325 exploratory snapshot. The T4 preflight exercised uninterrupted and resumed
training at ranks 0 and 8 on generated images using Python 3.12.13, PyTorch
2.14.1+cu130 and CUDA 13.0. The receipt and staged project ZIP share SHA-256
`a77c61333a1fa5ec4089caf9a8f7ed2dc28fcc998aae9584e083e8a797bddb41`.
The notebook uses Colab runtime 2026.07 and a separate persistent Drive run
directory. Its training switches were saved off.
[Rank-8 notebook](https://colab.research.google.com/drive/1mFBrxiqLGHVF5oAPT8nJtvr0Y4U60TIX) ·
[Private Drive inputs](https://drive.google.com/drive/folders/1OYvE7l3-RznUifj0r1sLtKLtzWdZVeqd)

| Gate | Observed evidence | Next action |
| --- | --- | --- |
| Human duplicate review | The controlled directory contains the draft for 22 groups covering 63 flagged frames. Python validation rejects the draft. | Complete and export the reviewer worksheet with the accountable identity and a visual decision for every group. |
| Refreeze and registry | The existing dataset archive predates the review and lacks the post-review receipt. | Use the bound decision to create a new reviewed data archive and registry. |
| Exact source used for refreeze | The staged ZIP, cloud receipt and T4 receipt agree. The helper extracts and verifies this immutable source in a private temporary directory. | Use the prepared helper with the exported decision. A new training snapshot needs its own hashes and T4 receipt. |
| Live CUDA and reviewed input checks | The generated-image resume preflight passed at rank 8. | Verify the registered project, reviewed dataset and authorization in the selected Colab runtime before any audited MaSTr stage. |

The preparation directory is
`~/Desktop/HydroShield-data/colab/prepared-lora8-2026-12-09-ready/`.
It contains the stage receipts, the exact ZIP, the notebook, the existing owner
authorization and the helper. The helper reads the archived training code and
config from the verified ZIP. Updates to the local intake pilot documentation
are independent of that training snapshot.

Open the resumable reviewer worksheet (`../HydroShield-data/mastr1325/duplicate-review/review_worksheet_resumable.html`)
or [the running dashboard](http://127.0.0.1:8765/#duplicate-review). Export
`DUPLICATE_REVIEW_DECISION.json` and point the helper at the actual export:

```bash
prep="$HOME/Desktop/HydroShield-data/colab/prepared-lora8-2026-12-09-ready"
bash "$prep/finish_review.sh" "$HOME/Downloads/DUPLICATE_REVIEW_DECISION.json"
```

The helper snapshots the exported decision and checks the duplicate review
against the staged training revision. It builds the reviewed bundle, archive
and registry in a private temporary directory. Once every verification passes,
it publishes the complete handoff under `after-review/` with a macOS atomic
rename that refuses an occupied destination, including an empty directory
created by a concurrent process. The refreeze log names its archive receipt
relative to the published directory. An unsuccessful run before publication
removes its temporary directory so the same command can be retried.

The staged ZIP's 464 files verified and the unsigned draft failed before a
handoff directory was created. An isolated fixture failed on an authorization
revision mismatch after refreeze, then published a complete handoff on retry
with its matching fixture authorization. Two concurrent fixture attempts
published one complete directory, and a subsequent invocation preserved its
file hashes. The actual MaSTr1325 handoff is waiting for the exported review.

The shell fixture uses a disposable home directory and synthetic inputs. It
checks eight cases, including cleanup and retry after failures in finalization,
refreeze and input verification. At the publication step it creates a competing
empty directory immediately before the system call and checks that the
directory survives. Run it on macOS with the same `prep` variable as above.

```bash
python3 tests/run_colab_review_retry_fixture.py "$prep/finish_review.sh"
```

Stage `HydroShield-project.zip`,
`HydroShield-segmentation-data.zip`, `RUN_AUTHORIZATION.json` and
`COLAB_INPUTS.json` together. Verify the inputs and manifest in the saved Colab
notebook. Keep `LORA_RANK = 8`,
`RUN_NAME = 'mastr1325-segformer-b0-lora8-exploratory-v1'` and
`OUTPUT_MODE = 'drive'`. Run the shape smoke test and ten-image overfit before
main training. The overfit gate requires finite nonzero gradients and water IoU
at least 0.95 on ten distinct training groups.

[Human review procedure](MASTR1325_DUPLICATE_REVIEW_GATE.md) ·
[Canonical notebook](notebooks/hydroshield_colab_gpu_segmentation.ipynb) ·
[Runtime and training order](COLAB_GPU_SEGMENTATION_RUNBOOK.md#run-order) ·
Earlier Drive version 11 report (`outputs/HydroShield-colab-readiness.md`)

## Upload contract

| Local input | Upload name | Contains | Rebuild when | Never contains |
| --- | --- | --- | --- | --- |
| `artifacts/colab/HydroShield-project.zip` | `HydroShield-project.zip` | Tested Python, config, docs and canonical notebook | Any active `.py`, `.yaml`, `.md`, test or notebook changes | Raw data, `.env`, caches, virtual environments, model outputs |
| External data bundle | `HydroShield-segmentation-data.zip` | Audited manifest, MaSTr1325 images, masks, source receipt and experiment scope | A source archive, mask, manifest, split or receipt changes | Kaggle tabular CSVs, private utility imagery, model weights |
| External owner decision | `RUN_AUTHORIZATION.json` | Exact dataset/model revisions, evidence tier, intended use, approver, timestamp and four accepted decisions | Any named input, terms, purpose or approver changes | API keys, fabricated approval, blank identity/date fields |
| External input registry | `COLAB_INPUTS.json` | SHA-256 bindings for the project ZIP, data ZIP and authorization receipt | After either ZIP or the authorization receipt changes | Training permission, results or a hash of itself |

Do not upload a trained model as an input. Colab writes checkpoints, reports,
safetensors and ONNX candidates under `runs/segformer-b0/` after the gates pass.
Those are outputs and stay unpromoted until parity, Mac performance and human
release review pass.

## Two supported upload routes

### Route A: Google Drive

Place the three executable inputs plus their external registry under:

```text
MyDrive/HydroShield/input/
├── HydroShield-project.zip
├── HydroShield-segmentation-data.zip
├── RUN_AUTHORIZATION.json
└── COLAB_INPUTS.json
```

Keep `INPUT_MODE = 'drive'` and `OUTPUT_MODE = 'drive'`. This route preserves
inputs, checkpoints and reports between Colab sessions. If Google reports input
credential propagation failure, do not weaken the gate; use Route B for inputs
while retaining Drive outputs.

### Route B: Colab session storage

1. Set `INPUT_MODE = 'browser_upload'` in the first cell but keep
   `OUTPUT_MODE = 'drive'`.
2. Open Colab **Files** and choose **Upload to session storage**.
3. Upload the same four files. The notebook detects them in `/content`; if
   they are absent, it opens its own browser chooser.
   With `PERSIST_BROWSER_INPUTS_TO_DRIVE = True`, it also copies those exact
   files into `MyDrive/HydroShield/input` for the next session.
4. Keep all run switches false until the GPU, hashes, manifest and
   authorization cells pass.
5. Confirm that `OUTPUT_ROOT` is under
   `MyDrive/HydroShield/runs/<RUN_NAME>`. `DOWNLOAD_BROWSER_OUTPUTS = True` is an
   optional local backup; session storage is not the persistence mechanism.

## What is ready now

| Check | Evidence | Status |
| --- | --- | --- |
| Project ZIP integrity | Deterministic packager plus ZIP test | Passed |
| Data ZIP integrity | Archive test plus real manifest smoke | Passed |
| Session-storage upload and unpack | `COLAB_LIVE_TEST.json` outside Git | Passed |
| Tesla T4 visibility | Live Colab receipt | Passed |
| Unauthorized receipt stops execution | Live negative-path receipt | Passed |
| Owner authorization | Exact noncommercial thesis receipt approved by `0xrav`; SHA-256 `a83110c…5555` | Passed |
| Vision cleaning and visual EDA | 1,325-row receipt, zero degraded frames and nine reverse-normalized overlays | Passed |
| Duplicate/similarity review | AI recommendation plus a Pydantic decision template bound to all 22 contact sheets, the 63 flagged samples, source CSV and summary by SHA-256 | Human acceptance pending; AI recommendation cannot finalize it |
| Ten-image selection independence | Deterministic seed selects ten train-only singleton `group_id` values; trainer enforces this invariant | Passed |
| Current three-input verification | External registry plus matching project, data and authorization hashes validated before extraction and again through Pydantic | - |
| Ten-image GPU overfit | No gradient run exists | - |
| Warm training and diagnostic evaluation | Overfit gate has not passed | - |
| Capture-independent generalization | MaSTr1325 capture groups are unavailable | - |

`Passed` means the named evidence exists. A `-` means it is not proven.
The source package receipt above identifies the current local ZIP. The upload
helper generates an external registry for that specific archive and its
reviewed data and authorization.

## Local evidence and requests

The generated project archive is under `artifacts/colab/`. The dataset ZIP,
authorization request, issued receipt, input inventory and live negative-path
receipt are kept outside Git under `~/Desktop/hydroshield-data/colab/`:

```text
hydroshield-data/colab/
├── HydroShield-segmentation-data.zip
├── RUN_AUTHORIZATION.request.json
├── RUN_AUTHORIZATION.json
├── COLAB_INPUTS.json
├── COLAB_LIVE_TEST.json
└── TRAINING_STATUS.json
```

The `.request.json` file is deliberately non-executable. The issued
`RUN_AUTHORIZATION.json` is valid only for the exact dataset, checkpoint,
evidence tier, noncommercial thesis purpose, approver identifier and timestamp
that it records. It does not prove cleaning, training or evaluation. If any
named input or purpose changes, create a new request and issue a new receipt;
never edit or overwrite the existing one. The project config already pins the
candidate revision, so a receipt change does not require another notebook
upload unless the code or config also changed.

## What learning means in this experiment

The first executable experiment is supervised binary semantic segmentation,
not reinforcement learning. Its active objective is two-class cross-entropy
plus soft Dice, optimized with AdamW. Water IoU and three-pixel Boundary F1 are
evaluation metrics; they are not rewards. An SDF boundary term is a later
one-change-at-a-time ablation and must not be silently added to the baseline.
The first gradient evidence is the ten-image overfit gate. Only after that gate
passes may the trainer use the 1,065 exploratory training images. Before the
overfit gate, a named reviewer must accept or exclude every row in the 22-group
duplicate-review pack and the manifest/data archive must be regenerated if any
sample is excluded. Selecting ten samples outside those groups reduces local
risk but does not close the dataset-level review. The 131-image
calibration role controls reference-supported Boundary F1 early stopping. The 129-image test role
stays sealed until a separately locked final evaluation.

Use the [human duplicate-review gate](MASTR1325_DUPLICATE_REVIEW_GATE.md) rather
than editing the source review CSV in place. Its finalizer binds the accountable
reviewer, UTC time, four attestations, all group/sample partitions and the exact
contact-sheet hashes. The resulting receipt still returns
`training_permitted=false`; it is one input to the refreshed data bundle and
live Colab verification, not permission by itself.

After the human receipt exists, run
`hydroshield-refreeze-mastr-bundle` as documented in the duplicate-review gate.
The command refuses an existing output path, reproduces the bound decision
receipt, removes only explicitly excluded sample IDs, rebuilds the manifest and
visual EDA, and writes a deterministic `HydroShield-segmentation-data.zip`.
Its archive receipt remains `training_permitted=false`; use that new archive
hash when issuing the next external input registry.

## Change decision

- Change training code, preprocessing, equations, tests or notebook control:
  update the local project, rebuild the **project ZIP**, then generate a new
  external **input registry** for that exact archive.
- Change images, masks, source revisions, grouping or split evidence: rebuild
  the **data ZIP** and its receipts.
- Change model checkpoint, terms, intended use or evidence ceiling: issue a new
  **authorization receipt**. Never edit an old approval in place.
- Finish a run: preserve **results** separately; do not feed them back as raw
  training data without a new provenance and leakage review.

Resume a named notebook run with the same three registered file hashes and
LoRA rank in its `RUN_INPUTS.json`. Start a fresh run name when any of them
changes or when older model outputs lack a binding. Keep the original run
directory for review. [Notebook run order](COLAB_GPU_SEGMENTATION_RUNBOOK.md#run-order)

# Colab GPU segmentation runbook

Short description: the local HydroShield project and a permissioned image/mask
bundle pass through manifest, learnability and grouped-evaluation gates before
producing an unpromoted ONNX candidate.

This is the active public vision runbook. The notebook is the
[Colab GPU segmentation notebook](notebooks/hydroshield_colab_gpu_segmentation.ipynb);
the decision and AutoLabeler limit are in
[ADR-007](ADR-007-COLAB-GPU-AND-AUTOLABELER-BOUNDARY.md).

## Current truth

| Required evidence | Implemented contract | Proven on real project data |
| --- | --- | --- |
| Shared RGB/mask preprocessing | Yes; edge and training import the same module | 10-image real-data smoke passed 2026-11-27 |
| MaSTr image/mask structural audit | Yes; 1,325 pairs, valid dimensions/labels, zero corrupt pairs | 2026-11-27 external receipt |
| Image/mask cleaning and visual EDA | Revision-bound full-manifest audit and reverse-normalized overlays | Passed locally for 1,325 rows; zero degraded frames, nine overlays, no condition tags |
| Image/mask training-manifest audit | Yes; checks authority, hashes, mask values, groups and duplicates | Passed for the exploratory manifest; capture groups remain missing |
| AutoLabeler fail-closed triage adapter | Yes; output contract and fixture tests | No real triage import; it is not a mask source |
| Colab NVIDIA orchestration notebook | Isolated, hash-locked 2026.07 T4 profile and mandatory synthetic resume preflight. MaSTr learning switches default off. | The current T4 receipt records passing resume tests for full-model and rank-8 on 32-pixel generated fixtures. Rank-8 T4 receipt (`../HydroShield-data/colab/prepared-lora8-2026-12-09-ready/COLAB_CUDA_RANK8_PREFLIGHT_2026-12-09.json`) |
| Strict external run authorization | Yes; data/model revisions, identity, timestamp and four decisions | Passed for the exact noncommercial thesis run approved by `0xrav` |
| Mixed precision and gradient accumulation | Yes; CUDA-only AMP and effective batch control | - |
| Ten-image overfit receipt | Yes; report and same-manifest gate | - |
| Resumable checkpoint | Schema v2 binds inputs, settings and runtime and restores RNG, samplers, optimizer, scaler and model selection | Generated-data CPU resume passed for full-model, rank-2 and rank-8 fixtures. T4 resume coverage includes the current rank-8 profile. |
| Rank-8 adapter and merged ONNX export | Adapter merge, checkpoint reload, logits, embedding and mask parity | A full-resolution CPU smoke passed for both planned batch profiles using the pinned pretrained encoder and generated labels. The FP32 export matched the probe mask. Real-data fit and parity remain pending. |
| Grouped train/calibration/test dataset | Contract exists | Exploratory similarity split only; capture groups remain missing |
| Pinned checkpoint candidate | Exact revision in config; permission stays external | Passed |
| Owner-approved checkpoint receipt | Strict external receipt validator | Passed; SHA-256 `a83110c…5555` |
| Trained public model and held-out metrics | Evaluation code exists | - |
| ONNX parity and 8 GB Mac benchmark | Utilities exist | - |

A dash means the project has no run evidence. It does not mean failure.

The next controlled run is supervised binary pixel segmentation with rank-8
LoRA. The RGB frames and pixel masks provide the targets for cross-entropy
and soft Dice. The fixed NVIDIA SegFormer-B0 encoder supplies pretrained
features, and attention query/value adapters and the binary decoder learn
from those masks. A frame-level triage label has a separate review role.
[Model decision](ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md)

The active bundle still needs an accountable decision for 22 duplicate groups
covering 63 frames and the resulting `POST_REVIEW_REFREEZE.json` with its
hash-bound manifest and evidence. The notebook, lifecycle graph and direct
MaSTr1325 gradient entry point verify that receipt. The optional Gemini critic
and OpenRouter formatter run outside the job.
[Duplicate review](MASTR1325_DUPLICATE_REVIEW_GATE.md) ·
[Provider and gate decision](ADR-013-ADVISORY-PROVIDERS-AND-TRAINING-GATES.md).

The public MaSTr files pass both structural and visual EDA gates. The frozen EDA
receipt covers all 1,325 rows and reports zero sensor-degraded frames plus nine
reverse-normalized overlays. Publisher condition tags are absent for all rows,
and the archives do not expose capture-group identifiers, so the current split
cannot prove generalization. The separate exploratory bundle can run
learnability checks while carrying an explicit no-generalization claim ceiling.

## Full-resolution rank-8 engineering check

The CPU smoke used the pinned NVIDIA B0 weights, a binary decoder and generated
images. The ten-image batch and the warm profile's four microbatches of four
images each produced one finite, nonzero optimizer update at 512 × 512. The
428,034 trainable parameters include the attention adapters and decoder.
Peak process RSS was 2.24 GB on that Mac. The FP32 ONNX export was 16.25 MB.
Its maximum logit difference was about 0.000001 and the probe mask matched.

The FP16-weight variant was 7.60 MB, within the 8 MB limit. Its output parity
failed and its restored probe mask disagreement was 0.212% against the 0.100%
limit. Per-output-channel INT16 weight storage is also available in the
current verifier. Its generated-input CPU parity receipt is linked in the
[QA roadmap](QA_RELEASE_ROADMAP.md#full-resolution-rank-8-smoke).
The reviewed-data T4 learnability run and ONNX qualification still require
their own evidence.
Full-resolution receipt (`outputs/HYDROSHIELD_PRETRAINED_RANK8_QA_2026-12-10.json`)

```sh
PYTHONPATH=src:. .venv/bin/python tests/run_pretrained_segformer_smoke.py \
  --model-dir "$HOME/Desktop/HydroShield-data/models/segformer-b0-pretrained" \
  --training-config configs/kaggle_train.yaml --output /tmp/pretrained-rank8-smoke.json
```

Choose a fresh output path. The harness verifies the local weights, uses
generated inputs and discards the temporary adapter, checkpoint and exports.

## One notebook, two logical pipelines

Only
[`hydroshield_colab_gpu_segmentation.ipynb`](notebooks/hydroshield_colab_gpu_segmentation.ipynb)
is uploaded for the active GPU run. Keeping a second training notebook would
duplicate state, preprocessing and failure rules. AutoLabeler is instead an
optional upstream review tool whose output is consumed by a tested Python
adapter.

```mermaid
flowchart LR
    accTitle: AutoLabeler review and SegFormer learning handoff
    accDescr: Unlabelled images may be classified by AutoLabeler only to create a quarantined whole-image review queue. A human creates and verifies pixel masks and supplies provenance and dependency groups. The manifest audit is the only bridge to the canonical Colab GPU segmentation notebook, which produces unpromoted model evidence and artifacts.

    U["Unlabelled image pool"] --> A["Optional AutoLabeler<br/>whole-image suggestions"]
    A --> Q["Hash-bound triage CSV<br/>excluded + quarantined"]
    Q --> H["Human mask annotation<br/>and review"]
    H --> V{"Mask, provenance, rights<br/>and group metadata valid?"}
    V -->|No| Q
    V -->|Yes| M["Versioned manifest.csv<br/>reviewed image-mask pairs"]
    M --> G["One canonical Colab GPU<br/>segmentation notebook"]
    G --> E["Smoke + overfit + train<br/>calibrate + locked test"]
    E --> O["Candidate weights + reports<br/>not yet a product release"]
    O -. "novel/uncertain frames" .-> U
```

### Why AutoLabeler is review-only but still part of the product

| Product use | Allowed | Why |
| --- | --- | --- |
| Rank a large unlabelled pool so humans inspect useful frames first | Yes | This reduces annotation search effort without inventing pixel labels. |
| Surface class disagreement, fallback predictions and low confidence | Yes | These are useful review-priority and drift signals. |
| Create a water/non-water segmentation mask | No | A whole-image class contains no pixel boundary or shoreline geometry. |
| Enter its class directly into `manifest.csv` as ground truth | No | The segmentation loss expects an aligned mask; doing this would train the wrong target. |
| Authorize training or model promotion | No | Rights, provenance, grouping, evaluation and release are separate human-governed gates. |
| Continue the active-learning loop after deployment | Yes, review-only | Novel or disputed frames may return to annotation, but retraining starts a new versioned run. |

The adapter makes this boundary machine-readable: every row has a blank
`mask_path`, `split=excluded`, `quality_status=quarantined`,
`training_eligible=false`, unverified provenance, and input/output SHA-256
values in its receipt. That is not a weakness. It prevents confirmation bias
and makes the human-reviewed mask the explicit interface between the two
pipelines.

### Is the connection sufficient today?

It is sufficient for the existing **publisher-labelled MaSTr1325 baseline**,
because those images already have human-authored pixel masks and can bypass
AutoLabeler. It is not sufficient for a future unlabelled customer image pool:
the repository has no annotation UI, no completed human mask-review batch and
no customer capture-group metadata. Those are data operations, not another
training notebook. Until they exist, AutoLabeler can prioritize review but
cannot increase the supervised training set.

## Accessible pipeline

<figure>
<figcaption><strong>Figure 1: HydroShield public vision learning path.</strong>
Local code and a permissioned pixel-mask dataset enter Colab, pass fail-closed
data and learnability gates, and return an unpromoted candidate plus evidence.
<a href="#figure-1-long-description">Read the structured description.</a>
</figcaption>

```mermaid
flowchart LR
    accTitle: HydroShield Colab GPU segmentation learning path
    accDescr: Local project code and a separate authorized image-mask bundle are audited before a ten-image overfit gate. The current exploratory route returns diagnostics that cannot establish generalization; a future capture-grouped route may evaluate an independent test. Any returned ONNX remains blocked until parity and Mac benchmarks pass.

    A["Local project ZIP<br/>no data or secrets"] --> C["Colab T4 GPU<br/>ephemeral checkout"]
    B["Authorized data ZIP<br/>images + masks + manifest"] --> D{"Manifest audit"}
    R["Authorization receipt<br/>dataset + checkpoint revisions"] --> D
    C --> D
    D -->|"fail"| H["Stop and preserve report"]
    D -->|"pass"| E{"Cleaning + visual EDA<br/>receipt complete?"}
    E -->|"fail"| H
    E -->|"pass"| S["Shape smoke check"]
    S --> O{"10-image overfit<br/>IoU at least 0.95 + finite gradients"}
    O -->|"fail"| H
    O -->|"pass"| Q{"Evidence tier"}
    Q -->|"current exploratory"| T0["Mixed-precision learning<br/>similarity-guard split"]
    T0 --> E0["Calibration/test diagnostics<br/>no generalization claim"]
    Q -. "future capture groups" .-> T1["Grouped train + calibration"]
    T1 --> E1["One independent grouped-test evaluation"]
    E0 --> X["Safetensors + FP32 ONNX<br/>unpromoted"]
    E1 --> X
    X --> P{"ONNX parity + Mac<br/>latency/RSS + release review"}
    P -->|"fail"| H
    P -->|"pass"| M["Eligible model bundle"]
    AL["AutoLabeler CSV"] --> AR["Whole-image triage review only"]
    AR --> HR["Human mask review queue"]
    HR -. "reviewed masks require normal provenance" .-> B
```
</figure>

<a id="figure-1-long-description"></a>

### Figure 1 long description

1. The project ZIP contains tested code, configs and the notebook. It excludes
   `.venv`, raw data, artifacts, caches and secrets.
2. The separate data ZIP contains images and pixel masks. The current public
   bundle has similarity groups, not verified capture groups. An external
   authorization receipt pins the dataset and checkpoint.
3. The manifest gate checks required fields, files, SHA-256 values, mask
   mapping, group isolation and duplicates. A failure stops the run.
4. The cleaning and visual-EDA gate records corrupt/sensor-quality slices,
   condition coverage and reverse-normalized mask overlays. The initial EDA
   passed. Repeat it against the exact post-review manifest.
5. The smoke gate validates tensor and logit shapes without a quality claim.
6. The ten-image overfit gate tests whether the model can learn a fixed,
   seeded sample from ten distinct training groups. Keep the complete overfit
   directory. Warm training verifies the report and artifact receipt against
   the current manifest, refreeze, training config, data contract and
   authorization. It checks the gradient and loss history and recomputes
   pooled water IoU from the ten frames. The CUDA profile requires at least
   0.95 water IoU. A failed overfit leaves its diagnostic report and exits
   before exporting. Warm checkpoints bind the verified overfit receipt for
   resume. Reviewed training and calibration frames and masks are verified
   against their manifest hashes when read.
7. The current exploratory transfer-learning route keeps identical perceptual
   hashes together, but its calibration and test diagnostics are not
   capture-independent. A future grouped route requires verified capture groups
   before its test can support a generalization statement.
8. Weights and ONNX return as candidates. They remain ineligible for the edge
   service until numerical parity, Mac resource and release reviews pass.
9. AutoLabeler is a side input to human review only. Its adapter forces blank
   masks, quarantined quality, the excluded split and training ineligibility.
   Only a separately reviewed image-mask manifest can enter training.

## What to provide

For the compact file-by-file decision, use the
[Colab upload handoff](COLAB_UPLOAD_HANDOFF.md).

Place these files in `MyDrive/HydroShield/input/`:

```text
HydroShield/input/
├── HydroShield-project.zip
├── HydroShield-segmentation-data.zip
└── RUN_AUTHORIZATION.json
```

No `dataset/train` or `dataset/test` directory is expected in the repository.
The real image/mask bundle stays outside Git, and `manifest.csv` assigns logical
`train`, `calibration` and `test` roles. Physical split folders would duplicate
the authority and make group leakage easier to hide.

### Why the common `flow_from_directory` example does not apply

| Concern | Folder-classification example | HydroShield segmentation path |
| --- | --- | --- |
| Prediction target | One class for the whole image | One water/non-water label for every pixel |
| Label source | Parent folder name | Reviewed mask file paired by `manifest.csv` |
| Loader | `flow_from_directory(..., class_mode="categorical")` | Manifest-backed paired image/mask dataset |
| Resize | One interpolation path for the image | RGB uses bilinear; masks use nearest-neighbour only |
| Split authority | Separate physical train/test folders | Logical `train`, `calibration`, `test` roles plus one `group_id` per dependency group |
| Leakage risk | Similar images may be copied across folders | Duplicate and group audits stop cross-split reuse |
| Correct output | Class probabilities | Segmentation logits and a shoreline mask |

Using the screenshot's categorical loader would discard the pixel masks and
train the wrong problem. A directory tree is optional storage organization; it
is never evidence that cleaning, grouping or evaluation is correct.

The dataset ZIP must have one of these layouts:

```text
segmentation-data/
├── manifest.csv
├── images/
└── masks/
```

or:

```text
segmentation-data/
├── sample_index.csv
├── SOURCE_RECEIPT.json
├── images/
└── masks/
```

Use
[`configs/run_authorization.example.json`](../configs/run_authorization.example.json)
as the external receipt template. Set `authorized` to true only after the
dataset terms, exact model revision, intended use and approver are real. Every
entry in `decision_required` must also be true; the trainer validates the
receipt directly and records its SHA-256 in the training report.

If Drive input access fails with Google credential propagation, set
`INPUT_MODE = 'browser_upload'` in the first notebook cell and keep
`OUTPUT_MODE = 'drive'`. Upload the three executable inputs plus the external
`COLAB_INPUTS.json` hash registry when Colab prompts;
the notebook still writes checkpoints and reports under
`MyDrive/HydroShield/runs/<RUN_NAME>`. Use `OUTPUT_MODE = 'local'` only for a
disposable diagnostic and download it before closing the runtime. Neither route
weakens or bypasses authorization.

The reviewed index needs `sample_id`, `site_id`, `camera_id`,
`sequence_id`, `group_id`, `condition_tags`, `file_path`,
`mask_path`, `label_provenance`, `quality_status`, `split` and
`split_rationale`. Paths are bundle-relative. Every group belongs to exactly
one of `train`, `calibration` or `test`.

## Audit the official MaSTr1325 archives

Keep downloads and receipts outside the repository. From the project root:

```bash
PYTHONPATH=src:. .venv/bin/python -m hydroshield.pipelines.prepare_mastr1325 \
  --bundle-root "$MASTR_ROOT/bundle" \
  --image-archive "$MASTR_ROOT/source/MaSTr1325_images_512x384.zip" \
  --mask-archive "$MASTR_ROOT/source/MaSTr1325_masks_512x384.zip" \
  --output-root "$MASTR_ROOT/audit"
```

The command writes `sample_inventory.csv`, `SOURCE_RECEIPT.json` and
`DATA_READINESS.json`. It exits non-zero for a missing pair, archive mismatch,
decode failure, unexpected dimensions or unexpected mask label. It never emits
`sample_index.csv` or a training manifest because the official archives do not
contain verified dependency groups.

Create the external contact-sheet review pack:

```bash
PYTHONPATH=src:. .venv/bin/python \
  -m hydroshield.pipelines.build_mastr_duplicate_review \
  --bundle-root "$MASTR_ROOT/bundle" \
  --audit-root "$MASTR_ROOT/audit" \
  --output-root "$MASTR_ROOT/duplicate-review"
```

The command writes `DUPLICATE_REVIEW.csv`, a JSON summary and one contact sheet
per identical-dHash group. Review statuses start as `pending`; the generator
does not infer capture groups or authorize a split.

Build the explicit exploratory bundle only when learnability evidence is the
named objective:

```bash
PYTHONPATH=src:. .venv/bin/python \
  -m hydroshield.pipelines.prepare_mastr_exploratory \
  --bundle-root "$MASTR_ROOT/bundle" \
  --audit-root "$MASTR_ROOT/audit" \
  --output-root "$MASTR_ROOT/exploratory-bundle" \
  --contract configs/data_contract.yaml
```

This produces `manifest.csv`, `manifest_audit.json` and
`EXPERIMENT_SCOPE.json` alongside copied images, masks and source receipts. It
keeps identical-dHash samples together. It does not create capture groups or
make calibration/test metrics independent evidence.

## Create the clean local project archive

From the project root on the Mac:

```bash
PYTHONPATH=src:. .venv/bin/python \
  -m hydroshield.pipelines.package_colab_project \
  --project-root . \
  --output artifacts/colab/HydroShield-project.zip
```

The deterministic packager writes a fresh `PACKAGE_MANIFEST.json`. It excludes
`outputs/`, `artifacts/`, controlled-data folders, raw and processed data,
symbolic links, caches, virtual environments and secrets. It retains
`.env.example`. Run the archive and CUDA checks from this package. Run the
dashboard's generated-report checks from the local source workspace.
Use the verified project archive and separate permitted data archive in
the Colab input handoff.

## Run order

1. Open the canonical notebook in Colab and select a single T4 GPU with past
   runtime **2026.07** (Linux x86-64, Python 3.12.13). The isolated project
   [lockfile](notebooks/requirements-colab-cu130.lock.txt) pins PyTorch
   `2.14.1+cu130`, torchvision `0.29.1+cu130` and their dependencies by hash.
   Keep
   `INPUT_MODE = 'drive'` unless Drive input credential propagation fails; then
   use `browser_upload` with the same four files. Keep
   `OUTPUT_MODE = 'drive'` for every gradient run so checkpoints survive
   runtime loss.
2. Run setup and the authorization and preflight cell. Setup copies the
   registered inputs into a fresh runtime-local directory and opens only
   that copy. Before preflight writes any result, the notebook binds the
   verified project ZIP, data ZIP, authorization receipt and LoRA rank in
   `RUN_INPUTS.json` in the selected run directory. The notebook checks the
   installed lock and compares uninterrupted and resumed training using
   generated RGB and masks and randomly initialized weights with SegFormer-B0
   projection widths. CUDA AMP and two data-loader workers match the current
   runtime path. At rank 8 it checks ranks 0 and 8. At rank 0 it checks the full
   model. It writes the selected rank, tested ranks, lock hash and test hash
   to `CUDA_RESUME_PREFLIGHT.json` only after successful testing. Batch order
   and model selection must match. GPU floating-point state is checked at
   absolute tolerance `1e-5` and relative tolerance `1e-4`.
3. Keep `LORA_RANK = 8` and `RUN_NAME = 'mastr1325-segformer-b0-lora8-exploratory-v1'`
   for the selected supervised run. An optional full fine-tune comparison uses
   rank 0 and its own directory. Verify the reviewed manifest and the
   refreeze audit and EDA receipts with every training switch still false.
   The notebook saves `training_config.yaml` in the run directory and
   refuses to replace it with a different profile. The execution cell checks
   that the selected rank matches the passed preflight and the bound
   configuration, and that the configuration bytes still match. Use that exact
   file when resuming, exporting or evaluating the run.
4. Set `RUN_SMOKE = True`; restart and run all.
5. Return the smoke switch to false, set `RUN_OVERFIT = True`; restart and run
   all. The notebook refuses this gradient run unless `OUTPUT_MODE = 'drive'`.
   Inspect loss, gradients, overlays and the report.
6. When the overfit gate passes, switch it off and enable only `RUN_TRAIN`.
   The trainer checks the overfit report against the manifest, base revision,
   LoRA rank and accelerator. Restart and run all.
7. If Colab disconnects after committing a checkpoint, reconnect with the
   same registered input files, profile and Drive run. Enable only the
   interrupted overfit or warm training stage and set
   `RESUME_TRAINING = True`. The execution cell rechecks `RUN_INPUTS.json`
   before any model stage. If the registered inputs or rank change, choose a
   new `RUN_NAME`. Existing model outputs or checkpoints without a binding
   also require a new run name. Rerun attachment and preflight when you
   change the run name or output mode in a live notebook. The latest completed
   checkpoint restores model, optimizer, AMP scaler, selection state and RNG
   at the saved epoch boundary. Work after that boundary is replayed. A change
   to the manifest, checkpoint identity, data contract, training settings or
   runtime causes a stop. Legacy checkpoints lack RNG state and require a
   fresh run directory.
8. Once warm training has saved the candidate, turn off training and resume.
   Enable only `RUN_LOCKED_TEST_AND_VERIFY_EXPORT` with Drive outputs and the same
   authorization, reviewed bundle, and registered input hashes. The notebook
   verifies the exports on calibration frames first. The evaluator
   reserves one locked evaluation with SHA-256 identities for the
   checkpoint and each eligible ONNX graph before reading test files.
   A file audit failure after reservation leaves the attempt at `STARTED`
   for review and a retry against that run is refused.
   For a CLI run in the authorized runtime, use:

   ```python
   subprocess.run(
       [
           TRAIN_PYTHON, "-m", "hydroshield.pipelines.evaluate_segformer_candidate",
           *common, *authorized, "--run-dir", str(TRAIN_DIR),
       ],
       cwd=REPO_ROOT,
       check=True,
   )
   ```

   The evaluator triggers `verify_segformer_export` if the parity report is
   missing. To inspect parity before starting the test, run that module on its
   own with `--manifest` and `--run-dir`. It selects up to three calibration
   groups by sample ID and compares logits, embeddings, and restored masks.
   The absolute tolerance is 0.0001, the relative tolerance is 0.001, and the
   maximum mask disagreement is 0.1%. Both compact variants store Conv and
   MatMul weights in reduced precision and reconstruct FP32 weights for
   inference. The verifier records FP16 as `compact_export` and INT16 with
   per-output-channel scaling as `int16_export`. Each variant enters the
   locked test roster when it passes verification and its graph is smaller
   than 8,000,000 bytes.

   The current source verifies and copies checkpoint config and weights before
   model loading. Parity runs on verified FP32 ONNX bytes and derives both
   compact variants from that same export. Calibration uses the exact manifest
   and image bytes checked against their hashes. Changes detected after dossier
   validation stop the affected step before it issues a successful receipt.
   When an existing parity report is used, the evaluator checks its checkpoint,
   source manifest and training dossier digests and validates the measured
   probes before opening the locked test.

   `locked_test_report.json` contains the checkpoint diagnostics plus an
   evaluation per ONNX digest. The ONNX masks are scored against the original
   image grid using the application's inference path. The same frozen frames
   and valid label pixels also score four fixed masks. Review each variant's
   water-IoU and Boundary F1 margins in `onnx_baseline_deltas`.
   [Baseline rules and metrics](evaluation_contract.md#fixed-baselines-in-the-one-time-onnx-evaluation).
   The reservation remains
   after a failure or interruption, so a second attempt in that run directory
   is rejected. Keep the locked report and `onnx_verification/report.json`
   together, and use the hash-bound tensor for the named-device
   [benchmark](DATA_MODEL_SERVICE_READINESS.md#colab-camera-run).

   Return the warm run and benchmark receipt to the approved local
   workspace. Use the [candidate handoff command](DATA_MODEL_SERVICE_READINESS.md#package-one-onnx-candidate-for-review)
   to bind the selected ONNX to its preprocessing, locked metrics and
   device benchmark for review.


### Run the synthetic T4 preflight with a project checkout only

Use the notebook and ZIP paired in the [current local training snapshot](COLAB_UPLOAD_HANDOFF.md#current-local-training-snapshot).
Open that notebook in Colab, select a T4 and past runtime 2026.07, then choose
the matching verified project archive when prompted. The notebook verifies
and extracts the exact ZIP, provisions
its pinned environment, and runs the generated-image resume tests at ranks
0 and 8. Its downloaded JSON binds the passed result to the ZIP SHA-256.
This notebook can run before the MaSTr1325 review and dataset refreeze.

To check the environment and test digests directly, run the following from
the project root in the pinned Colab runtime:

```bash
export PYTHONPATH="src:."
python -m hydroshield.pipelines.colab_cuda_runtime provision /content/hydroshield-synthetic-venv
/content/hydroshield-synthetic-venv/bin/python -m hydroshield.pipelines.colab_cuda_runtime \
  preflight /content/CUDA_RESUME_PREFLIGHT.json --lora-rank 8
```

The project-only command can run before the duplicate review and defaults to
the rank in `configs/kaggle_train.yaml` when `--lora-rank` is omitted. Its
receipt covers only the synthetic resume comparison on that runtime. MaSTr
training requires the exact external input registry, authorization and reviewed
refreeze.

## CUDA, native TPU and LoRA

Use `configs/kaggle_train.yaml` with `hydroshield.pipelines.train_segformer_mvp`
for the verified Colab CUDA profile. Use `configs/colab_tpu_train.yaml` with
`hydroshield.pipelines.train_segformer_tpu` on one native TorchTPU device.
The archived TPU notebook is historical. Use the commands below and the
runtime-specific setup documented by PyTorch. TPU epoch resume currently lacks
accelerator RNG capture. Start a fresh TPU run if interrupted.
[PyTorch platform setup](https://docs.pytorch.org/get-started/additional-platforms/)

On the selected native TPU session, run the generated-image check from the
unpacked project root. The receipt records one optimizer step with finite
gradients and verifies updates to the decoder and the LoRA projections. It uses
generated tensors and no pretrained weights. The CLI checks the device before
it can write a TPU receipt.

```sh
export PYTHONPATH="src:."
python -m hydroshield.pipelines.train_segformer_tpu preflight --output /content/TPU_PREFLIGHT.json
```

Start from a human-reviewed, refrozen manifest and the matching external run
authorization. Keep the full fine-tune and the LoRA variant in distinct output
directories. The notebook binds its selected config inside the run directory.
For the CLI, use the same `bind-training-config` command shown below. A rank of
8 freezes the encoder's original weights, adds
low-rank query/value updates, and trains the binary head. Both stages must use
the same rank, manifest and accelerator type. Each warm run writes the adapter
and head tensors, a merged standard SegFormer checkpoint, and the bound artifact
dossier. [LoRA for semantic segmentation](https://huggingface.co/docs/peft/main/task_guides/semantic_segmentation_lora)

```sh
runner=hydroshield.pipelines.train_segformer_tpu
config="$run/training_config.yaml"
python -m hydroshield.pipelines.colab_cuda_runtime bind-training-config \
  configs/colab_tpu_train.yaml "$config" 8
# For CUDA, use hydroshield.pipelines.train_segformer_mvp and its CUDA config.
python -m "$runner" overfit --manifest "$manifest" --contract configs/data_contract.yaml \
  --config "$config" --authorization "$authorization" --output-dir "$run/overfit"
python -m "$runner" train --manifest "$manifest" --contract configs/data_contract.yaml \
  --config "$config" --authorization "$authorization" \
  --overfit-report "$run/overfit/overfit_report.json" --output-dir "$run/train" --export-onnx
```

For the same reviewed calibration rows, run the
[fixed-baseline comparison](evaluation_contract.md#reviewed-mastr1325-calibration-baselines)
with the returned training dossier. It reads the calibration role only and
can run locally with the exact training configuration.

The CUDA profile selects its warm checkpoint on `target_boundary_f1`.
Check the reference sample IDs and group count in `early_stopping`, and
the unsupported-interface count alongside pooled water IoU and dry-scene
false positives. An empty reference set stops fitting. Use a new Colab run
name if the default name is already bound to an older source archive.
The ten-image overfit receipt must bind to the same training configuration
as the warm run.

The shared evaluator scores the checkpoint and verified ONNX variants against the
sealed test role after calibration-based selection. For a runtime receipt use
`python -m hydroshield.evaluation.benchmark_onnx --run-dir "$run/train" --output "$run/runtime.json" --threads 4`.
The benchmark validates the locked ONNX metrics and calibration tensor hash
before timing. Its latency and RSS describe CPU inference on that named device.
The training report records the accelerator and fitting wall time separately.

## Broken-pipe checks

| Pipe | Command or receipt | Expected output | Current gap |
| --- | --- | --- | --- |
| Local image/mask input | `hydroshield.manifest audit --check-duplicates` | `ok: true`, three non-empty split roles | Passed for exploratory bundle; not a generalization split |
| Public-source identity | `SOURCE_RECEIPT.json` and archive SHA-256 | Pinned release, terms and attribution | Passed for inspected MaSTr archives; receipt is external |
| Public image/mask structure | `prepare_mastr1325` | 1,325 valid pairs, expected labels, no exact duplicates | Passed on 2026-11-27 |
| Perceptual-duplicate review | `build_mastr_duplicate_review` | Every flagged group reviewed; decision and reviewer recorded | 22 dHash groups / 63 samples pending review |
| Dependency isolation | Manifest `group_id` audit | Zero groups in multiple splits | MaSTr capture groups not recovered |
| Model authority | `RUN_AUTHORIZATION.json` | Exact dataset/checkpoint commits, approver identifier, offset timestamp and four accepted decisions | Passed for the pinned noncommercial thesis run |
| AutoLabeler import | `hydroshield.autolabeler_review` | Hash-bound triage CSV with blank masks, excluded/quarantined state and `training_eligible=false` | Upstream license unresolved; no code vendored and no real triage batch reviewed |
| Shape smoke | `smoke/smoke_report.json` | `(10,3,512,512)` input, binary/ignore mask, finite logits | Passed locally on real MaSTr bundle 2026-11-27 |
| Image-quality EDA | condition summary, overlay pack and revision-bound receipt | Corrupt/sensor slices, mask alignment and condition coverage reviewed | Passed: 1,325 rows, zero degraded frames, nine overlays; condition tags remain missing |
| Learnability | `overfit/training_report.json` | IoU at least 0.95, finite non-zero gradients | No GPU gradient run |
| Calibration selection | `train/training_report.json` | Per-epoch calibration metrics, early-stopping state and restored best epoch | No GPU run |
| Artifact lineage | `artifact_manifest.json` plus `preprocessing_contract.json` | Hash-bound source manifest, authorization, configuration, safe weights, processing contract and optional ONNX | Implemented and unit-tested; no real run receipt yet |
| Final evaluation | `evaluate_segformer_candidate` and `locked_test_report.json` | One test-role evaluation after selection | No controlled result yet |
| Edge candidate | `onnx_verification/report.json` and local CPU benchmark | Checkpoint/export digest binding, logit, embedding and mask parity, p95 latency, RSS and model bytes | Fixture verified. Trained candidate pending. |

### Compare a minimum warm duration

The trainer supports an optional `warm_training.early_stopping_min_epochs`
integer. Set a value such as the one below in a separate experiment profile
while keeping the same epoch budget, calibration metric, patience and minimum
improvement in both arms.

```yaml
warm_training:
  early_stopping_min_epochs: 8
```

Add this key to the existing `warm_training` section. The value must fit
within the epoch budget and requires patience when greater than one.
Scoring, best-checkpoint tracking and the patience counter start at epoch
one. After scoring the configured minimum epoch, the trainer can stop if
patience is exhausted. The default is one and uses the existing resume
identity. A different minimum changes that identity.

Compare separate runs with the same frozen training and calibration groups
and predeclared seeds. Each profile needs its own overfit receipt because
the receipt binds the full configuration file. Use fresh run directories.
For Colab, the opt-in experiment requires a source package containing this
trainer revision and its exact-package T4 verification. Use calibration
to measure the paired quality and compute differences before locking a
candidate.
Generated comparison and rerun (`outputs/HydroShield-rank8-qa/warm-duration/README.md`)

## Required decisions before training or re-training

1. Preserve the audited MaSTr archive pair and its external source receipt. The
   current Kaggle water-quality, cyber-security and water/air-quality CSVs are
   not substitutes for segmentation images and masks.
2. Use the generated exploratory scope only for learnability diagnostics. A
   generalization claim still requires real sequence/capture groups or a
   separately sourced independent test. Do not invent groups.
3. Decide whether the work is research-only or must remain compatible with
   commercial use. The current receipt authorizes research-only use.
4. Approve the exact candidate revision
   `489d5cd81a0b59fab9b7ea758d3548ebe99677da` only for a named noncommercial
   research run after accepting its NVIDIA terms and ADE/ImageNet provenance.
   It remains blocked for product or commercial use.
5. Name the Drive destination and decision owner in the external receipt.
6. Complete the revision-bound image-quality EDA and overlay receipt. The
   current model-use receipt does not waive this evidence gate.

For the pinned experiment, the owner decision now exists. The cleaning/visual
EDA receipt, current-runtime input-hash verification and gradient gates do not.
Until those remaining inputs exist, the correct Colab outcome is a stopped,
well-explained pipeline, not a trained model. Any change to the dataset,
checkpoint, terms, purpose or evidence ceiling requires a fresh request and a
new receipt rather than editing the current receipt.


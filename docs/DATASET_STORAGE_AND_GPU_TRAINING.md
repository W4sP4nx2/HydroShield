# Archived TensorFlow dataset and GPU transfer-learning alternative

The supported PyTorch path is the
[Colab GPU segmentation runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md). This file
is retained because it documents the archived MobileNetV2/TensorFlow ablation;
its `.keras` output is not the HydroShield model authority.

Status: implementation-ready, data missing. HydroShield has training code and
contracts but no permitted image/mask dataset, real grouped manifest, trained
weights or deployable model artifact.

## Short description

Keep immutable dataset archives outside Git, copy or extract them to the GPU
runtime's local disk, derive logical train/calibration/test partitions in one
manifest, train a compact MobileNetV2 U-Net, evaluate the untouched test split,
and return only hashes, reports, checkpoints and candidate artifacts.

```mermaid
flowchart LR
    accTitle: HydroShield dataset storage and GPU training flow
    accDescr: An immutable permitted dataset archive lives outside Git. Colab Drive or a private Kaggle dataset transfers it to local runtime storage. One manifest assigns whole site or capture-sequence groups to train, calibration, test, or excluded partitions. Audit and shared preprocessing precede smoke, ten-image overfit, frozen-encoder transfer learning, fine-tuning, calibration evaluation, and one untouched test evaluation. Only reports, hashes, checkpoints, and a candidate model return for separate ONNX parity and human promotion.

    STORE["Controlled archive outside Git"] --> COPY["Extract to local GPU disk"]
    COPY --> MANIFEST["manifest.csv with grouped logical splits"]
    MANIFEST --> AUDIT{"Authority, path, mask, hash and leakage audit"}
    AUDIT -->|Fail| HOLD["HOLD and repair the bundle"]
    AUDIT -->|Pass| SMOKE["Tensor and forward-pass smoke test"]
    SMOKE --> OVERFIT["Ten-image overfit gate"]
    OVERFIT --> FROZEN["Frozen MobileNetV2 encoder"]
    FROZEN --> TUNE["Fine-tune final encoder layers"]
    TUNE --> CAL["Calibration split for model selection"]
    CAL --> TEST["Untouched grouped test evaluation once"]
    TEST --> RETURN["Return reports, hashes, checkpoints and .keras candidate"]
    RETURN --> EDGE["Separate ONNX conversion, parity and Mac profile"]
```

### Structured long description

1. A public, sanitized or explicitly authorized dataset archive is stored in a
   controlled location outside the repository.
2. Colab copies the archive from Drive and extracts it under `/content`; Kaggle
   exposes a private dataset under `/kaggle/input`. Training never streams image
   batches from Drive.
3. One `manifest.csv` references relative image and mask paths. Its `split`
   column assigns complete site, camera or capture-sequence groups to `train`,
   `calibration`, `test` or `excluded`.
4. The manifest and shared preprocessing audits run before TensorFlow reads a
   batch. Failed authority, provenance, path, mask or group checks stop the run.
5. A smoke pass precedes the ten-image overfit diagnostic. Warm training first
   freezes the ImageNet-pretrained MobileNetV2 encoder, then fine-tunes its last
   layers with a lower learning rate.
6. The calibration split controls early stopping. The grouped test split is
   evaluated once after model selection.
7. Checkpoints, learning curves, environment receipts and the `.keras`
   candidate return to controlled storage. ONNX conversion, provider parity,
   the 8 GB Mac profile and human promotion remain separate gates.

## Where the missing dataset belongs

| Location | Purpose | Allowed content |
| --- | --- | --- |
| Controlled local or external storage | Source-of-record archive | Immutable public, sanitized or explicitly authorized image/mask ZIP; license, source revision and SHA-256 receipt. Keep outside Git. |
| Google Drive | Colab transfer and resumable checkpoints | `MyDrive/HydroShield/datasets/segmentation/<dataset>/<revision>/dataset.zip` and `MyDrive/HydroShield/checkpoints/tensorflow/<run_id>/`. |
| Colab VM | Fast temporary training reads | Extract the selected ZIP to `/content/hydroshield-data`; write temporary outputs to `/content/hydroshield-tensorflow`. The VM is disposable. |
| Private Kaggle dataset | Kaggle input | The same immutable bundle mounted read-only below `/kaggle/input`; only when its license and authorization permit Kaggle. |
| HydroShield repository | Schemas and non-sensitive receipts only | Manifest example, contracts, configs, tests, aggregate reports and hashes. No private target data or real path identifiers. |
| `artifacts/` after return | Candidate evidence | Human-reviewed reports and promoted artifacts only. A notebook file or checkpoint is not automatically promoted. |

## Canonical dataset bundle

```text
hydroshield-segmentation/
├── manifest.csv
├── sample_index.csv          # optional manifest source, not a second split
├── SOURCE_RECEIPT.json
├── images/
│   ├── site_a/sequence_001/frame_000001.jpg
│   └── site_b/sequence_014/frame_000002.jpg
├── masks/
│   ├── site_a/sequence_001/frame_000001.png
│   └── site_b/sequence_014/frame_000002.png
└── README.txt                 # optional human notes; not source authority
```

Physical `train/` and `test/` directories are deliberately unnecessary. The
manifest is the split authority. Every `group_id` must occur in exactly one
logical split, and the group must represent a real dependency unit such as a
site, camera or capture sequence.

### Build the missing manifest without `train/` and `test/` folders

When the permitted archive has image/mask files but no manifest, create a
reviewed `sample_index.csv` at the bundle root. Its header is:

```csv
sample_id,site_id,camera_id,sequence_id,group_id,condition_tags,file_path,mask_path,label_provenance,quality_status,split,split_rationale
```

Each `file_path` and `mask_path` must be relative to the bundle root. Record a
real dependency unit in `group_id`, then pre-register that whole group as
`train`, `calibration`, `test` or `excluded`. Do not assign individual frames
randomly. `SOURCE_RECEIPT.json` supplies the dataset-level authority:

```json
{
  "dataset": "binary",
  "source_revision": "replace-with-publisher-revision",
  "license_id": "replace-with-reviewed-license",
  "authorization_status": "public_data"
}
```

Build and audit the portable manifest before creating the Drive ZIP:

```bash
uv run python -m hydroshield.manifest build-indexed \
  --root /approved/path/hydroshield-segmentation \
  --index /approved/path/hydroshield-segmentation/sample_index.csv \
  --receipt /approved/path/hydroshield-segmentation/SOURCE_RECEIPT.json \
  --contract configs/data_contract.yaml \
  --output /approved/path/hydroshield-segmentation/manifest.csv \
  --check-duplicates
```

The command hashes every image and mask, rejects absolute or escaping paths,
validates the mask mapping and fails on group or duplicate leakage. It replaces
the final manifest only after the audit passes. The Colab notebook exposes the
same operation behind `BUILD_MANIFEST_FROM_INDEX = False`; change it only after
reviewing the index and source receipt. Kaggle input is read-only, so upload a
bundle that already contains its audited manifest.

## Minimal transfer-learning architecture

| Part | Decision | Reason |
| --- | --- | --- |
| Input | `512 × 512 × 3` ImageNet-normalized RGB | Reuses the train/serve preprocessing contract. |
| Encoder | MobileNetV2, `alpha=0.5`, ImageNet weights | Smaller and cheaper than Inception for a first spatial baseline. |
| Decoder | Four skip-connected upsampling stages plus full-resolution refinement | Preserves shoreline geometry. |
| Output | One tensor, `water_logits`, shape `[B, 512, 512, 1]` | Binary pixel segmentation. A flattened softmax classifier cannot produce a shoreline mask. |
| Phase 1 | Freeze the encoder for three warm-training epochs | Tests the decoder before altering pretrained features. |
| Phase 2 | Fine-tune the last 30 encoder layers at a lower learning rate | Limits compute and catastrophic forgetting. |
| Memory | Mixed precision, batch 4 and four-step gradient accumulation | Fits a free T4-class runtime while preserving an effective larger batch. |
| Checkpoint | Keras `ModelCheckpoint` plus `BackupAndRestore` | Supports interrupted free-runtime sessions. |

SatMAE is not the first implementation. It remains a later GPU ablation after
the compact baseline establishes a reproducible grouped scorecard. QLoRA is for
the optional language formatter and is not used for pixel segmentation.

## Train, calibration and test responsibilities

| Partition | Permitted use | Prohibited use |
| --- | --- | --- |
| Train | Fit decoder and permitted encoder layers; training-only augmentation. | Threshold or final score selection. |
| Calibration | Early stopping, threshold selection and model comparison. | Reporting as unseen test performance. |
| Test | One grouped evaluation after the candidate and thresholds are frozen. | Repeated tuning or manual cherry-picking. |
| Excluded | Quarantine bad, unauthorized, ambiguous or conflicting records. | Silent reassignment to improve metrics. |

### Scaled thesis execution

Scale computation without weakening the test claim:

- **Smoke:** two rows, one forward pass, no performance claim.
- **Overfit:** exactly ten training image/mask pairs, no augmentation, no test
  claim.
- **Warm transfer learning:** MobileNetV2 `alpha=0.5`, batch four and four-step
  gradient accumulation.
- **Final test:** keep every pre-registered test group. Do not randomly sample
  convenient test rows after results are visible. If the first public benchmark
  must use fewer groups, freeze that smaller group list in the manifest before
  training and label the result a development benchmark rather than target-site
  validity.

## Runtime controls

- TensorFlow must see a GPU before training. The runtime receipt records
  TensorFlow, CUDA, cuDNN, policy and visible devices.
- `tf.data` reshuffles training rows, batches and prefetches from local disk.
  `pin_memory=True` remains enabled in the separate PyTorch CUDA loader.
- Mixed precision is enabled; the output logits stay `float32`.
- Gradient accumulation is configured in the optimizer rather than by inflating
  the physical batch.
- Checkpoints may write to Drive, but source images do not stream from Drive.
- cuDF, cuML and CUDA XGBoost are not dependencies of the segmentation path.
  The NVIDIA notebook contains one off-by-default tabular accelerator cell for
  a future, separately justified grouped benchmark: `%load_ext cudf.pandas`,
  `%load_ext cuml.accel`, and XGBoost with `device="cuda"` plus
  `tree_method="hist"`. Run it in a fresh runtime before pandas/scikit-learn
  imports. The current 3,276-row public water-quality table remains a CPU
  diagnostic because transfer overhead would dominate this small workload.

## Next steps

1. Download one permitted official image/mask source and freeze its revision,
   license and archive hash.
2. Store the immutable bundle outside Git using the layout above.
3. Derive real site/camera/sequence groups from publisher metadata; never invent
   random pseudo-groups.
4. Reserve complete groups for train, calibration and test before inspecting
   scores.
5. Run the manifest audit and reverse-normalized overlay.
6. Run smoke, ten-image overfit, frozen-encoder and fine-tuning gates in order.
7. Inspect loss and water-IoU curves for underfitting or overfitting.
8. Freeze the candidate, evaluate the untouched test partition once and return
   the evidence bundle.
9. Convert only a passing candidate to ONNX, compare frozen-input logits, and
   profile the real Mac before any service promotion.

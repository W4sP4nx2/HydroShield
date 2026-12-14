# HydroShield data contract

The contract validates permitted metadata and paired masks before training. It does not download datasets, infer missing metadata, or create random splits.

## Manifest columns

| Column | Rule |
| --- | --- |
| `sample_id` | Unique stable identifier. |
| `modality` | `image` or `tabular`. |
| `dataset` | Key selecting a declared source mask mapping for image rows. |
| `source_revision` | Immutable dataset or export revision. |
| `license_id` | Reviewed license or permission record identifier. A URL alone is not approval. |
| `site_id` | Physical or public-dataset collection site. Required. |
| `group_id` | Leakage unit such as a camera sequence, capture session, or site. One group may occur in only one split. |
| `condition_tags` | Observed tags when available. Blank values produce a warning and are excluded from subgroup claims. |
| `file_path`, `content_sha256` | Image or tabular file plus its lowercase SHA-256 digest. Hand-authored relative paths resolve from the manifest; the Kaggle builder emits absolute attached-session paths. |
| `authorization_status` | `public_data`, `synthetic_fixture`, or `permissioned_target`; unknown authority fails the gate. |
| `label_provenance` | Publisher annotation, approved laboratory interpretation, utility adjudication, or synthetic-fixture origin. |
| `quality_status` | `accepted` or `quarantined`; quarantined rows must use the `excluded` split. |
| `split` | `train`, `calibration`, or `test`. |
| `split_rationale` | Frozen site/sequence/event/time-block reason for the assignment. |
| `camera_id` | Required for image rows. A public-dataset camera identity may be a stable logical ID. |
| `sequence_id` | Required for image rows and used to construct a defensible group. |
| `event_id` | Optional reviewed event identifier scoped to a site. The indexed builder preserves it. |
| `mask_path` | Required for image rows, with the same path rule as `file_path`. |
| `calibration_scale` | Optional positive metres-per-pixel value. Physical units must not be reported when it is blank or unvalidated. |
| `record_locator` | Required when multiple tabular samples refer to one table file; identifies the source row or stable record key. |

Tabular rows share the source, site, group, and split fields but do not require camera or mask columns. Repeated references to one table file require unique `(file_path, record_locator)` pairs. Feature transformation state must later be fitted on training groups only. The current foundation intentionally does not implement telemetry imputation or scaling.

## Mask policy

`configs/data_contract.yaml` declares source values explicitly. An unknown value fails the audit. RGB color masks also fail until the source palette has a reviewed color mapping; the code never guesses from color channels.

- MaSTr1325: source water value `1`, background values `0` and `2`, ignore values `4` and `255`.
- FloodNet: only the explicit `Water` class is mapped to water. Flooded-building and flooded-road classes are not silently treated as open-water pixels.
- Binary fixtures: `0` background, `1` water, `255` ignored.

After mapping, the only valid values are:

```text
0   background / non-water
1   visible water
255 ignored or uncertain
```

## Leakage checks

The schema rejects duplicate sample IDs, duplicate primary file paths, and any `group_id` spanning more than one split. With `--check-duplicates`, the file audit also rejects byte-identical images and visually identical dHash images across splits. The dHash threshold defaults to zero to avoid turning a heuristic into an undocumented data-deletion rule.

For permissioned target images, a physical site, camera and capture sequence must stay in one of the training, calibration or test roles. If the reviewed index supplies an event ID, images from that event at the same site must stay in one role across cameras. These checks apply even when the rows have different group IDs. A reviewer must still identify dependencies spanning sites or events and assign a shared group ID. Verify capture IDs, rights and provenance against source records during admission.

MaSTr1325 represents one collection location, so it cannot by itself prove leave-one-site-out generalization. Its sequences must be grouped conservatively. A random frame split is not acceptable.

## Commands

Build a source-specific image manifest after attaching a dataset in Kaggle:

```bash
python -m hydroshield.manifest build-image \
  --root /kaggle/input/mastr1325 \
  --image-root /kaggle/input/mastr1325/images \
  --mask-root /kaggle/input/mastr1325/masks \
  --dataset mastr1325 \
  --source-revision OFFICIAL_REVISION \
  --license-id REVIEWED_LICENSE_RECORD \
  --site-id koper \
  --camera-id usv-camera \
  --sequence-id SEQUENCE_ID \
  --group-id SEQUENCE_ID \
  --split train \
  --authorization-status public_data \
  --label-provenance publisher_annotation \
  --split-rationale sequence_reserved_for_train \
  --output /kaggle/working/manifest.csv
```

Audit schema, paths, masks, and cross-split duplicates:

```bash
python -m hydroshield.manifest audit \
  --manifest /kaggle/working/manifest.csv \
  --contract configs/data_contract.yaml \
  --check-duplicates \
  --output /kaggle/working/manifest_audit.json
```

A nonzero exit is a failed data gate. The report is evidence only for the rows and files it actually checked.

The builder verifies that every discovered image and mask stays under `--root`, then emits absolute Kaggle paths because `/kaggle/input` and `/kaggle/working` are sibling directories. If a manifest is copied to another machine, rebase those paths deliberately; do not silently reuse stale Kaggle paths.

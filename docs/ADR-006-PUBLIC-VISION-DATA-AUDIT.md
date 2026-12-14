# ADR-006: Public vision data and checkpoint audit

Status: archive audit complete; grouped training and evaluation not authorized  
Review date: 2026-11-27  
Question: Which public image-and-mask data can support a reproducible early
waterline-context study, and which evidence is still missing?

## Decision boundary

We will audit RIWA alongside MaSTr1325. Neither is accepted yet as an independent
fixed-camera utility test. We keep a reserved external test set and verify
source, scene and duplicate independence before measuring it. If capture groups
cannot be recovered, a random split may be used only for an explicitly labelled
exploratory diagnostic; it is not the final generalization benchmark. No
candidate source should be added to the executable training catalog until its
terms, image/mask mapping, provenance and split audit are complete.

## Comparison of source information

| Item | RIWA | MaSTr1325 |
| --- | --- | --- |
| Primary source | [Kaggle dataset card](https://www.kaggle.com/datasets/franzwagner/river-water-segmentation-dataset) and [dataset DOI](https://doi.org/10.34740/kaggle/dsv/4901781) | [ViCoS publisher description and terms](https://data.vicos.si/borja/viamaro/index.html) |
| Task and labels | Card describes manually labeled pixel-wise binary river-water segmentation, including images from several sources. Exact mask values and mappings require file inspection. | Human-reviewed sea/water, sky, environment and unknown labels; source values 1, 2, 0 and 4. |
| Domain | Mixed smartphones, drones, DSLRs and other source images. The associated [research article](https://hess.copernicus.org/articles/30/797/2026/) describes daylight RIWA images and use in a fixed-camera study; not all images are confirmed fixed-camera. | Moving vessel in coastal waters near Koper, Slovenia; not a fixed freshwater camera. |
| Published size/split | The card describes dataset version 2, shown as Kaggle version 4, with 1,142 training, 167 validation and 323 test images; card reports 715.14 MB. Verify actual file pairs and counts after download. | The official 512×384 archives were inspected on 2026-11-27: 1,325 images pair one-to-one with 1,325 masks. The publisher presents MaSTr1325 as a training dataset and does not publish a train/calibration/test split on the download page. |
| Listed terms | Kaggle card displays **CC BY-NC 4.0**. Confirm the rights and attribution for each included upstream source; do not assume the aggregate label settles all upstream rights or permits commercial use. | Publisher lists **CC BY 4.0** and requires attribution and citation; verify downloaded version and any upstream constraints. |
| Group independence | Published folders and counts do not establish site, capture sequence or scene independence. Source groups, image origins, duplicates and mask validity remain unverified. | The inspected image and mask archives contain no site, camera or capture-sequence table. The publisher says images were selected from more than 50 hours recorded over two years, but the filenames do not prove independent groups. Do not invent groups. |
| Scope | Candidate for a noncommercial research training/validation study after terms and provenance review. | Candidate for initial research training and marine-domain testing after revision, grouping and mask checks. |

## Critical test leakage and checkpoint terms

The RIWA card identifies ADE20K among its image sources. Its visible test-image
folder includes filenames beginning `ADE_train_` (for example,
`ADE_train_00000568.jpg`). The proposed
[SegFormer-B0 checkpoint](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512)
was fine-tuned on ADE20K. This is a concrete overlap risk, not yet a verified
byte-for-byte match: resolve exact source IDs, transforms and split membership.
Do not treat the published RIWA test split as untouched by pretraining, or
assume excluding a filename prefix alone removes every duplicate. Report any
pretraining-exposed subset separately from a documented independent test.

The model card lists its license as `other` and links to the
[NVIDIA SegFormer source-code license](https://github.com/NVlabs/SegFormer/blob/master/LICENSE),
which limits the licensed work and derivatives to noncommercial use apart from
the stated NVIDIA exception. Confirm the terms applicable to the exact model
weights, underlying training inputs and intended use before training, publishing
or commercial deployment. A public file or a private Hub repository does not by
itself resolve those terms.

The currently inspected Hugging Face revision is
`489d5cd81a0b59fab9b7ea758d3548ebe99677da`. Pinning it prevents silent weight
drift, but does not constitute approval. The linked NVIDIA license defines
noncommercial use as research or evaluation. The repository therefore records
this revision only as a candidate for an explicitly approved noncommercial
thesis experiment; it remains blocked for product or commercial use.

## Candidate external water-view comparison

The [Water View Imagery dataset](https://github.com/ualsg/Water-View-Imagery-dataset)
is a **metadata-only candidate**, not an accepted independent test. Its authors
report 500 water-view images from Mapillary, 15 annotated classes including
water, and a CC BY-NC-SA 4.0 dataset license. The noncommercial and share-alike
terms require an intended-use and release review; the listed dataset license
does not by itself establish rights for every upstream image. [Mapillary's
license guidance](https://help.mapillary.com/hc/en-us/articles/115001770409-CC-BY-SA-license-for-open-data)
says its images are shared under CC BY-SA and describes contributor credit.
The exact source records, license versions and how those terms apply alongside
the dataset's own terms have not been verified. The publisher's camera
perspectives are not evidence of fixed-site, time-series coverage or Brazilian
utility performance.

Before considering it as an external comparison, pin the release and attribution,
verify access and upstream image rights, inspect masks and map water/void labels,
recover site/scene dependencies where possible, and audit exact/near duplicates
and checkpoint pretraining overlap against the chosen training set. An external
source is not automatically independent. Keep any approved comparison separate
from the development set and the utility-claim track. This review did not
download or inspect its images, masks or complete source rights.

## MaSTr1325 archive inspection evidence

The official 512×384 image and mask archives were downloaded from the publisher
and audited outside Git. The archive SHA-256 values are:

- images: `3763337e780f463d8af98757f11dae4b00945d969dc04575fbbc5e5b0da56052`
- masks: `1e2daf08637bad9acfc2aa2c7a5674982ba66d6005d61bd0f633cdb7fc286ab9`

The executable audit is
[`prepare_mastr1325.py`](../src/hydroshield/pipelines/prepare_mastr1325.py).
It found 1,325 decodable RGB images, 1,325 decodable single-channel masks,
equal 512×384 dimensions, only mask values `0`, `1`, `2` and `4`, no missing
pairs, no orphan masks, no frames rejected by the shared sensor-quality guard,
and no byte-identical image or mask files. The external receipt and per-sample
inventory remain outside the repository. This proves structural usability, not
capture independence or freshwater utility performance.

The audit also found 22 identical 64-bit difference-hash groups covering 63
images. Contact-sheet inspection shows that several groups contain nearby views
of the same coastline or consecutive-looking scenes; the groups are not
byte-identical. A dHash collision is a review signal, not proof that two frames
share a capture sequence. The executable
[`build_mastr_duplicate_review.py`](../src/hydroshield/pipelines/build_mastr_duplicate_review.py)
therefore creates a pending review CSV and mask-overlay contact sheets outside
Git. It does not delete samples or assign train/test groups. Until that review
is signed and publisher-supported capture dependencies or an independent test
are available, these frames cannot support a generalization claim.

To test engineering learnability without misrepresenting that limitation,
[`prepare_mastr_exploratory.py`](../src/hydroshield/pipelines/prepare_mastr_exploratory.py)
materializes a separate bundle. It keeps each identical-dHash group in one
role, records the absence of capture groups, and labels every row
`exploratory_similarity_guard_not_capture_independent`. On the audited archive
it produced 1,065 training, 131 calibration and 129 test rows across 1,284
similarity groups. The local 10-image smoke test passed tensor, mask and finite
logit invariants. These calibration and test roles are diagnostics only.

## Reproducible next gates

1. Record the intended research and eventual commercial-use requirements;
   choose a compatible dataset and checkpoint, or keep the experiment explicitly
   noncommercial until a separate compatible route is established.
2. Preserve the inspected MaSTr1325 receipt, inventory and archive hashes outside
   Git. Any replacement archive must repeat the structural audit.
3. Complete the 22-group perceptual-hash review. Recover publisher-supported
   capture dependencies if available, or obtain a separately sourced
   independent holdout. Do not derive groups from filenames or random rows.
   Checkpoint-pretraining overlap review is still required before a benchmark
   split is frozen.
4. Freeze disjoint training, development and independent test groups. Preserve
   a separate held-out fixed-camera dataset when available and compare failure
   slices, including glare, low light, occlusion and no-water scenes.
5. Run the frozen zero-shot and simple baselines, a small overfit check, then
   fine-tuning. Record code, model revision, data hashes, seed, environment,
   checkpoint, metrics and error cases. Reconcile the evaluation's derived line
   with the runtime line; report pixel error and missed-line coverage as well as
   water-mask scores. Physical water height requires camera calibration.

These steps demonstrate the public benchmark only. They do not prove
contamination, drinking-water safety, target-utility performance or operator
benefit. Camera context remains optional for a water-quality case.

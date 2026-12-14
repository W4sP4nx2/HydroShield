# ADR-019 · Train a Sentinel-2 open-water model on separate flood events

13 December 2026 · Local supervised research only

The user requested a trained SegFormer-B0 with LoRA, independently held-out evaluation and simple controls. This optical study measures transfer to another flood event. It has no camera or intake endpoint. Keep the reviewed-camera protocol and the inspected Bolivia and Ghana chips entirely outside this experiment. No threshold, training data or model decision may come from those samples.

## Study fixed before image download

Use the hand-labeled subset of [Sen1Floods11 v1.1](https://github.com/cloudtostreet/Sen1Floods11), Bonafilia et al., CVPR Workshops 2020. Pair each Copernicus Sentinel-2 L1C chip with the identical event and chip ID in LabelHand. Use only events with matching Sentinel-1 and Sentinel-2 calendar dates in the publisher metadata. Exclude Bolivia because the related flood event has already been inspected in FloodPlanet. Keep all remaining eligible events in chronological order, with all chips of a single event in a single partition.

| Use | Country and date | Pairs in source listing |
|---|---|---:|
| Train | India · 12 August 2016 | 68 |
| Train | Pakistan · 28 June 2017 | 28 |
| Validation | Paraguay · 31 October 2018 | 67 |
| Independent test | USA · 22 May 2019 | 69 |

Keep publisher observations and metadata immutable. Require complete downloads with publisher checksums, a shared coordinate system, grid, extent and valid bands, unique chip identity and no cross-partition image reuse or geography overlap. Report any exact duplicates and near copies. Ignore invalid hand labels and invalid imagery on a common support. Exclude tiles below 50% valid coverage and record all exclusions. Metadata are event-day precision. Labels are a hand-delineated cross-sensor reference, including pre-existing water. Cloud and sensor timing differences can affect scores. The split deliberately differs from the publisher's chip-based split. This is a local research use of data provided for training. No redistribution or commercial rights are inferred.

## Frozen comparison

Use the published ADE20K SegFormer-B0, RGB B4/B3/B2 scaled from 0–3000, rank-8 attention query/value adapters and a two-class decoder. Freeze the original encoder. Train on the Mac with cross-entropy plus water Dice on valid pixels. Use seed 42, 256 × 256 inputs, batch 4, eight epochs and fixed 0.5 water threshold. Select the earliest maximum pooled validation water IoU. Compare an identically initialized decoder-only fit, a simple training-only RGB classifier, NDWI and MNDWI at zero and the original published general scene weights. Compare all methods at original resolution on identical support. Measure pooled water IoU, error counts, precision, recall, Dice and mean per-tile boundary F1 within three pixels. Check faint-edge recall separately using the previous fixed intensity range of 15. Semantic masks cannot prove separation of adjacent objects.

Before opening final test outcomes, freeze model choices, feature rules and simple comparators. Evaluate the independent event once per selected version. No test-driven fitting. Require gains over the best control on both water IoU and boundary F1 to justify further evaluation. A single held-out event is insufficient to authorize deployment. Keep ONNX serving disabled regardless of this result. Keep the MaSTr1325 human-review requirement in force. Do not represent matched public observations as training labels without a task-specific outcome.

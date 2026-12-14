# ADR-017 · Local evidence replay and optical transfer check

The question is whether a reviewer can trace a sensor finding back to its
observations and a relevant procedure while distinguishing unrelated pictures.
Run a local research replay with public samples and synthetic procedures.
This decision permits no operational release, model training or cloud calls.

## What counts as evidence

| Study | Unit and inputs | Output and comparison |
| --- | --- | --- |
| Local replay | One simulated case with public sensor values, camera and satellite examples from different places and dates | Traceable finding, scoped citations and a pending review. A normal control must skip generation. No field effect can be inferred. |
| Optical transfer | Each eligible Sentinel-2 chip in the existing [FloodPlanet panel](ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md#held-out-optical-floodplanet-reference), grouped by event | Open water on the reference footprint. Compare pooled water IoU, Dice, precision, recall and mean boundary F1 across chips with defined boundaries. These scores cannot validate a utility decision. |
| Unlabelled site | One 10 m RGB composite from Blumenau and its 20 m scene classification | Produce a georeferenced preview, mask unusable pixels and preserve the acquisition date. No site accuracy or water-level estimate. |
| Camera check | First ROSEBUD SD frame in archive order defined by the project evaluator, with its paired mask | One image diagnostic. No site claim or checkpoint selection. |

## Fixed choices

Use the existing published NVIDIA SegFormer-B0 ADE20K FP32 ONNX reference,
with the four natural-water classes in the camera evaluator. No tuning. Keep
the published RGB processor and resize logits before taking the winning class.
For FloodPlanet, convert red, green and blue digital numbers linearly from
0–3000 to 0–255 with clipping. This is a fixed display transform, not a
reflectance calibration. Require valid RGB as well as the existing common
reference mask. Recompute NDWI and MNDWI at zero on exactly that support.
Keep all 12 chips in the ledger, require 50% valid area and retain the existing
three-pixel boundary tolerance. Keep the two events separate. Earlier index
results are known, so this comparison is exploratory. Never tune on these chips.

Report sensitivity on water boundaries with low local contrast separately.
Use the mean RGB intensity range in a 3 by 3 window, at most 15 on an
8-bit scale. Require all nine pixels valid. Report reference boundary support
and recall within the same three-pixel tolerance. This descriptive diagnostic
cannot count merged fields or prove global transfer.

For Blumenau use the entire 7 October 2026 RGB clip with nearest-neighbour
scene classes on the RGB grid. Infer 512-pixel tiles with reflected padding.
Exclude invalid classes, clouds, shadows and snow from the output. Do not
substitute the RGB date for the fully obscured 5 October campaign date.
Below 50% usable coverage, withhold the scene-wide estimate.

Use the Q2 2023 development file for USGS 07380260. The Q1 file ends
on 4 January and cannot provide the planned week plus replay windows.
Freeze a median and median absolute deviation on the first seven complete
UTC dates after the Q2 file starts (10–16 May). Report available support. Rehearse the first consecutive three-reading window with two high
observations at a robust z score of at least four. Compare the first normal
window after the baseline. The selection deliberately exercises both branches.
It is neither a forecast nor a measure of accuracy. Preserve FNU and retain
revision times. Replay timestamps and shared scope are explicitly synthetic.
There is no evidence that these sources saw a common event.

## Alternatives and human control

The [vision decision](ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md) keeps
YOLO instance models separate. Field parcel boundaries do not label water.
Training on a million independently verified shorelines across at least
60 countries remains a data acquisition and review goal. No such collection
is certified here. Freeze country, basin, acquisition and event groups, audit
licence and pixel support, then compare size and contrast strata on unseen
regions before making a transfer claim. Use a separate instance benchmark
if separating neighbouring objects becomes the task.

Local policy search uses a pinned offline MiniLM encoder with embedded Qdrant.
Only retrieved synthetic procedures and compact sample summaries reach
loopback Ollama. Require a verbatim, correctly cited review instruction.
Discard any other answer. Keep eligible excerpts if inference fails. Leave
all dispositions to a human. No dashboard, production release, training job
or external service consumes a replay decision.

## Comparing a water-specific model

The integrated run also invokes the [existing Sentinel-2 evaluator](../src/hydroshield/evaluation/sentinel_water.py)
for the published OmniWaterMask v2 neural network (`outputs/Sentinel-test/SOURCES.md`).
Use the existing [joint support correction](../tests/fixtures/public/Sentinel-test/support.md)
for all four methods. Compute contrast groups before rounding the scaled
RGB channels to bytes, so every method uses the same reference pixels as the
[earlier comparison](../tests/fixtures/public/Sentinel-test/plan.md). Earlier outcomes are
known. Save fresh predictions rather than importing scores. Training overlap
is unknown. The October Blumenau composite lacks a matched near-infrared file.
Use only the RGB model there. Never borrow another date's bands.

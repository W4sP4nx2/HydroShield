# Test a published optical water model on fixed FloodPlanet chips

13 December 2026. Research comparison only.

Compare the published [OmniWaterMask v2 network](https://huggingface.co/NickWright/OmniWaterMask/tree/9f507f340fb89b375384e908f0fc6b65c9921983) with the two fixed indices in [ADR-005](../../docs/ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md#held-out-optical-floodplanet-reference). This is a surface water segmentation experiment. A turbidity forecast, newly flooded area and a decision by an operator each need their own data and evaluation. This experiment cannot support any of those claims.

## Fixed before neural inference

- Use the existing 12 Sentinel-2 chips and the existing FloodPlanet author masks derived from PlanetScope. Freeze the input manifest at SHA-256 `c93fb1b1a6dd9a9b5de1907398fa9fafb42537125455f47fa03056e9ae1c69d8`. Prior index outcomes are known. This is an exploratory comparison on previously inspected data.
- Retain the common footprint in the frozen scorecard. Recalculate masks from originals. Require finite, positive RGB and NIR for every evaluated pixel and stop if support differs. Require at least 50% support per tile and report every exclusion. Never pass label masks or index results to inference.
- Use the MIT-licensed [model index](https://github.com/DPIRD-DMA/OmniWaterMask/blob/cad7aa9b0450807a0790620cdd7e58635a0b7942/omniwatermask/model_download_links.csv) v2 U-Net with a ConvNeXt V2 Nano encoder. Require SHA-256 `32d2571dfa7c45e4d723805b582fe03cc57df4dbea08e1d7fcfbb81930d28816` and strict state loading. No fitting, scene optimisation, outside vectors or network calls in the replay.
- Use one native-size chip per forward pass in float32 on CPU. Apply the publisher's [per-band population standardisation](https://github.com/DPIRD-DMA/OmniCloudMask/blob/42f509ed476e1ffd1cdf900b29080e8fc1038883/omnicloudmask/model_utils.py#L145-L163) on nonzero red, green, blue and NIR, with missing inputs zero after standardisation. If dimensions require padding, use zero-filled bottom and right padding to the nearest multiple of 32 and crop logits to the original grid. Use the [raw network rule](https://github.com/DPIRD-DMA/OmniWaterMask/blob/cad7aa9b0450807a0790620cdd7e58635a0b7942/omniwatermask/water_inf_helpers.py#L610-L635) of water score strictly greater than background.
- Report water IoU, precision, recall, Dice and mean boundary F1 (three-pixel tolerance) for each event and pooled. Show the change in false positive and false negative pixels, and compare performance on low-contrast water boundaries. Define low contrast as 3 × 3 mean-RGB intensity range ≤ 15 after linear scaling from 0–3000 to 0–255 and clipping. Require nine valid pixels and compare reference boundary recall within three pixels. Include target support for both contrast groups.

## Decision limits

This isolates one neural component from a multi-method system. Deployment claims, new training, utility integration and changing the published pipeline are outside scope. Training membership is unverified. Two events cannot support confidence intervals for geographical transfer. A replication needs independently checked, unseen basins and same-day labels, stratified by season, water-body size and boundary contrast. Keep all outcomes in research.

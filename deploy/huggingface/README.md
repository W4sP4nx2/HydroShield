---
license: other
license_name: nvidia-segformer-noncommercial
license_link: https://github.com/NVlabs/SegFormer/blob/master/LICENSE
base_model: nvidia/segformer-b0-finetuned-ade-512-512
library_name: onnx
pipeline_tag: image-segmentation
tags: [segformer, lora, sentinel-2, flood, water-segmentation, research]
extra_gated_heading: Request access to this research model
extra_gated_prompt: >-
  This model is for noncommercial research or evaluation only, under the NVIDIA Source Code License for SegFormer.
  It must not decide anything about a flood or a water supply. On an unseen flood it scored 17.14% water IoU,
  against 76.54% for the simple MNDWI water index. The owner reviews each request.
extra_gated_fields:
  Name: text
  Affiliation: text
  Intended use: text
  I will use this model for noncommercial research or evaluation only: checkbox
extra_gated_button_content: Request access
---

# SegFormer-B0 with LoRA for water in Sentinel-2 images

**Research only. Do not use this model to decide anything about a flood or a water supply.** It failed its own comparison with a simple water index.

| Method on 67 images of one unseen US flood | Water IoU | Precision | Recall |
| --- | ---: | ---: | ---: |
| MNDWI water index | 76.54% | 83.14% | 90.60% |
| This model | 17.14% | 23.17% | 39.72% |

## Use

`model.onnx` takes `rgb`, a float32 array `[1, 3, 512, 512]`. Use Sentinel-2 Level-1C bands 4, 3 and 2, divided by 3000 and limited to 0–1. It returns `logits` `[1, 2, 512, 512]`. A pixel is water when channel 1 is at least channel 0. Resizing and normalization are inside the model.

## Training

- **Base:** `nvidia/segformer-b0-finetuned-ade-512-512`, revision `489d5cd81a0b59fab9b7ea758d3548ebe99677da`, with a frozen encoder.
- **LoRA:** rank 8 and scale 2 on 16 query and value projections (32,768 weights), plus a new two-class decoder (395,266 weights).
- **Data:** Sen1Floods11 hand labels. 85 images from India and Pakistan for training, 65 from Paraguay to choose the epoch, and 67 from the USA for one final test.
- **Fit:** AdamW, 8 epochs, batch size 4, cross-entropy plus Dice loss, seed 42.

## Limits

It sees only red, green and blue light, so it often mistakes dark land for water. It was tested on one flood in one country. It has not been tested on cameras, rivers at water intakes or other satellites.

## License and credit

The base weights use NVIDIA's SegFormer license, included in `LICENSE`. It limits this model to noncommercial research or evaluation. Sen1Floods11 is credited to its authors below. Images contain modified Copernicus Sentinel-2 data through [Sen1Floods11](https://github.com/cloudtostreet/Sen1Floods11) (Bonafilia et al., 2020). No images are included here.

# Flood model, deployment and open gaps

The water cases and their rules are in [HydroShield scenarios](SCENARIOS.md). Hydro does not search this page.

## Short answer

- **Fixed rules decide cases. No model does.** The satellite agent adds a water map to SAT cases as research, and the case always stays on hold.
- On the unseen US flood, SegFormer now scores **79.95% IoU** and the water index MNDWI scores **76.54%**. The old SegFormer scored 17.14%.
- SegFormer only wins when it also gets the water indices as input. From color alone it reaches 46.93%.
- Moving the MNDWI limit from 0 to 0.14 already gives 79.15%. That costs no training and no GPU.
- The gate "SegFormer must beat MNDWI on our held-out flood" is met on the total score, but the typical image is a tie. **Keep MNDWI as the method for now.** See [What we conclude](#what-we-conclude).

IoU is the overlap between the predicted water and the hand-made mask. Precision is the share of predicted water that is right. Recall is the share of real water that was found.

## What changed in the training

| Step | Before | Now |
| --- | --- | --- |
| Encoder | Frozen, with small LoRA adapters | Every weight learns. The encoder learns ten times slower than the new layers |
| Training images | 85 from 2 floods | 189 from 9 countries |
| Images that choose the best version | 65 from Paraguay | 70 from 9 countries |
| Input | Color, shrunk to 256 pixels | Color at full detail, plus NDWI and MNDWI |
| Variety | None | Random crops, sizes, quarter turns and flips |
| Computer | Processor only, 8 epochs | Mac GPU, about 14 seconds per epoch, 53 minutes for three versions |

The earlier training ran on the processor because PyTorch stopped with an error on the Mac GPU. The fix is in `for_apple_gpu` in `src/hydroshield/cli/finetune_sen1.py`.

| Version | Images | Best epoch | Training IoU | Validation IoU | US flood IoU |
| --- | --- | --- | --- | --- | --- |
| Old: LoRA, frozen encoder, color | 85 | 7 of 8 | Not measured | 28.43% | 17.14% |
| All weights learn, color, shrunk | 85 | 11 of 21 | 42.15% | 42.92% | 40.27% |
| The same, with more images | 189 | 36 of 36 | 66.21% | 63.95% | 43.77% |
| Color at full detail | 189 | 81 of 83 | 72.92% | 68.26% | 46.93% |
| **Color and water indices** | 189 | 46 of 66 | 79.06% | **82.60%** | **79.95%** |

The first two rows used 65 images from Paraguay for validation. The others used 70 images from nine countries, where MNDWI scores 59.63%.

- **Unfreezing helped.** Letting every weight learn lifted the US score from 17% to 40%. More images helped most on Bolivia, where the score rose from 17% to 67%.
- **Color alone does not travel.** It scores 68% on floods like the training ones and 47% on the US flood.
- **The winning version did not overfit.** Its training and validation scores are close, and it stopped when the score no longer improved. The two versions on color with 189 images were still improving when their time ran out.

## Scores on three test sets

Values in brackets are 95% intervals from 10,000 redraws of whole images. Every method saw the same labeled pixels.

| Test set | Method | IoU | Precision | Recall |
| --- | --- | --- | --- | --- |
| US flood, 67 images | MNDWI, limit 0 | 76.54% (70.0% to 81.5%) | 83.14% (77.7% to 87.4%) | 90.60% (85.7% to 93.6%) |
| US flood, 67 images | MNDWI, limit 0.14 | 79.15% (71.7% to 84.2%) | 93.54% (90.6% to 95.7%) | 83.73% (76.5% to 88.2%) |
| US flood, 67 images | **SegFormer, color and indices** | 79.95% (73.0% to 84.7%) | 94.08% (91.9% to 95.6%) | 84.18% (77.6% to 88.6%) |
| US flood, 67 images | SegFormer, color only | 46.93% (35.2% to 58.0%) | 59.15% (46.6% to 72.2%) | 69.44% (55.1% to 78.3%) |
| Official test, 82 images | MNDWI, limit 0 | 66.55% (54.6% to 76.0%) | 67.70% (55.7% to 77.2%) | 97.51% (95.9% to 98.4%) |
| Official test, 82 images | MNDWI, limit 0.14 | 80.67% (73.0% to 86.0%) | 86.77% (79.9% to 91.5%) | 91.99% (88.3% to 94.4%) |
| Official test, 82 images | **SegFormer, color and indices** | 83.91% (77.5% to 88.6%) | 91.66% (86.6% to 94.7%) | 90.84% (86.6% to 93.9%) |
| Official test, 82 images | SegFormer, color only | 66.69% (54.8% to 75.9%) | 83.61% (76.7% to 88.6%) | 76.72% (63.6% to 85.8%) |
| Bolivia, 13 images | MNDWI, limit 0 | 54.72% (28.5% to 71.4%) | 55.61% (29.1% to 72.3%) | 97.16% (93.7% to 98.5%) |
| Bolivia, 13 images | MNDWI, limit 0.14 | 70.08% (46.7% to 81.9%) | 74.17% (50.8% to 85.5%) | 92.72% (85.3% to 95.6%) |
| Bolivia, 13 images | **SegFormer, color and indices** | 79.19% (56.2% to 87.3%) | 93.95% (86.8% to 95.6%) | 83.44% (61.2% to 91.2%) |
| Bolivia, 13 images | SegFormer, color only | 70.95% (44.4% to 81.5%) | 95.00% (84.0% to 97.4%) | 73.70% (48.6% to 83.8%) |

The validation images chose the winning version and the limit of 0.14 before this comparison. The US flood was also the test in the first study, so it is no longer a fresh test. The official test shares its floods with the training images, apart from 14 US images that are also in the US test. Bolivia is a flood that the models never saw, but it has only 13 images.

The tuned MNDWI limit was added after the first scores were known, as a fair check of what a simple method can do.

## Is the difference real?

Each image gives one score per method, so the scores come in pairs. They lie between 0 and 1 and are not evenly spread. The Wilcoxon signed-rank test fits such data. A t-test does not.

| Test set | SegFormer minus | Difference in total IoU | Typical image | SegFormer better / worse | Wilcoxon p |
| --- | --- | --- | --- | --- | --- |
| US flood | MNDWI, limit 0 | +3.4 points (+1.2 to +5.4) | -0.6 points (-1.9 to +1.3) | 31 / 36 | 1.00 |
| US flood | MNDWI, limit 0.14 | +0.8 points (-0.3 to +2.0) | +2.0 points (+1.2 to +3.0) | 54 / 13 | below 0.001 |
| Official test | MNDWI, limit 0 | +17.4 points (+10.9 to +24.5) | +5.9 points (+1.9 to +12.4) | 56 / 21 | below 0.001 |
| Official test | MNDWI, limit 0.14 | +3.2 points (+0.3 to +6.7) | +2.9 points (+0.9 to +4.6) | 54 / 22 | below 0.001 |
| Bolivia | MNDWI, limit 0 | +24.5 points (+13.5 to +35.4) | +8.1 points (-0.0 to +30.1) | 9 / 4 | 0.021 |
| Bolivia | MNDWI, limit 0.14 | +9.1 points (+2.1 to +16.1) | +3.0 points (+0.0 to +16.8) | 8 / 3 | 0.20 |

- **US flood:** the total rises by 3.4 points, but the typical image does not improve. SegFormer wins on 16 of the 23 images with the most water, and on only 15 of the other 44.
- **US flood, tuned MNDWI:** SegFormer is better on most images, by about 2 points. The total score is too close to call.
- **Bolivia:** 13 images are too few for a firm answer.
- Images from one flood look alike, so the real uncertainty is larger than these intervals. We trained each version once, with one random seed.

## What we conclude

**Keep MNDWI for now.** Unfreezing and more data clearly helped, and SegFormer beats plain MNDWI on total IoU in all three sets. These reasons speak against a switch:

1. It misses more water on the US flood: recall is 84% against 91%. For a flood signal, missed water is the worse mistake.
2. Its lead over a well-set MNDWI is small, and not proven on the US total.
3. NVIDIA's SegFormer license covers noncommercial use only.

The next check is one more unseen flood and at least three training runs. The public site still shows the first model and MNDWI with its usual limit. The new weights stay on this Mac, outside Git.

Run the comparison again with `python -m hydroshield.cli.compare_sen1`. The counts of every test image are in [the saved study](../tests/fixtures/optical/larger-study.json), and `tests/test_intervals.py` rebuilds the table from them. [Datasets and the product pipeline](DATASET_DEEP_DIVE.md) explains the images. The first study is in [Satellite evaluation](SATELLITE_EVALUATION.md).

## What license does the flood model have?

The flood model starts from NVIDIA's SegFormer weights. NVIDIA's license allows noncommercial research and evaluation only, and the same limit applies to the trained model. A commercial product needs a base model with a different license. The training images come from the public Sen1Floods11 dataset.

## How is the product deployed?

On a Mac, one command starts two services: a FastAPI dashboard on port 8765 and a Flask agent service on port 8790. The public demo runs the same two parts as Vercel functions. The agents can also run in Docker. Both versions can run the trained satellite model on two example scenes, as research evidence only.

## How do the alerts work?

The Alerts panel on Overview lists cases waiting for a person, cases on hold, services that cannot be reached and new model versions pushed to Hugging Face. Alerts are read-only. They send no email or text message and never change a case or a model.

## What are the critical gaps?

- The new satellite model needs a test on another unseen flood, repeated training runs and a base model that allows commercial use.
- NVIDIA's license limits the model weights to noncommercial use.
- The camera model has 22 groups of possible duplicate images waiting for human review.
- Accounts are for the demo only. There is no real utility data and no approved procedure.
- No pilot with a water utility has been run.

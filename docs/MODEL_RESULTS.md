# Flood model, deployment and open gaps

The water cases and their rules are in [HydroShield scenarios](SCENARIOS.md). Hydro does not search this page.

## How was the flood model trained?

The flood model is SegFormer-B0 fine-tuned with LoRA. It started from NVIDIA weights trained on the ADE20K dataset. The encoder was frozen. LoRA added 32,768 trainable weights at rank 8 to 16 query and value layers, and a new two-class decoder added 395,266 weights. Training used 85 Sen1Floods11 images from India and Pakistan. 65 images from Paraguay chose the best epoch, and 67 images from the USA were kept for one final test. It ran for 8 epochs with cross-entropy plus Dice loss.

## How good is the flood model?

It failed its comparison. On 67 images of an unseen flood it reached 17.14% water IoU. The simple MNDWI water index reached 76.54%. The trained model sees only red, green and blue light, while MNDWI also uses shortwave infrared. The model is shown as research evidence and never decides a case. The next step is to retrain with infrared bands and test on new floods.

## What license does the flood model have?

The flood model starts from NVIDIA's SegFormer weights. NVIDIA's license allows noncommercial research and evaluation only, and the same limit applies to the trained model. A commercial product needs a base model with a different license. The training images come from the public Sen1Floods11 dataset.

## How is the product deployed?

On a Mac, one command starts two services: a FastAPI dashboard on port 8765 and a Flask agent service on port 8790. The public demo runs the same two parts as Vercel functions. The agents can also run in Docker. Both versions can run the trained satellite model on two example scenes, as research evidence only.

## How do the alerts work?

The Alerts panel on Overview lists cases waiting for a person, cases on hold, services that cannot be reached and new model versions pushed to Hugging Face. Alerts are read-only. They send no email or text message and never change a case or a model.

## What are the critical gaps?

- The satellite model lost to the water index and needs retraining with infrared bands.
- NVIDIA's license limits the model weights to noncommercial use.
- The camera model has 22 groups of possible duplicate images waiting for human review.
- There are no user accounts, and the demo has no real utility data or approved procedures.
- No pilot with a water utility has been run.

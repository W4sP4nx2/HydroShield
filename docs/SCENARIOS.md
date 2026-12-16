# HydroShield scenarios and model results

The water cases are synthetic. The satellite scenes are real public images. Nothing here approves a procedure for a utility.

## INTAKE-01: why does this case need review?

Two scheduled raw-water turbidity readings are above the 30 NTU demo limit: 34 NTU at 09:00 UTC and 38 NTU at 09:05 UTC. The sensor is current, the intake pump is running and the bench lab result is 35 NTU. The intake rule needs two valid scheduled readings above the limit, so the case qualifies at 09:05. The duty operator acknowledges it at 09:17. The duty supervisor then approves a simulated handoff to the water-quality analyst.

## INTAKE-02: why is this case on hold?

INTAKE-02 is on hold because its evidence is incomplete. The 10:00 UTC reading was 36 NTU, but the 10:05 UTC reading is missing. The last value is five minutes old and the limit is two minutes, so the sensor is stale. The historian is repeating the last value. The bench lab result is 18 NTU. One valid reading does not meet the intake rule. The supervisor can refer the feed fault to the OT lead, and the water case stays on hold.

## SAT-01 and SAT-02: why are satellite scenes on hold?

Both are Sentinel-2 images of a flood in the USA on 22 May 2019. SAT-01 is one of the trained model's best matches. The model overlaps the expert label by 57.9% and the MNDWI water index by 73.4%. SAT-02 shows the model's most false water. The model overlaps 38.7% and the index 87.9%. Every satellite scene stays on hold for an analyst, because no approved satellite model exists.

## How was the flood model trained?

The flood model is SegFormer-B0 fine-tuned with LoRA. It started from NVIDIA weights trained on the ADE20K dataset. The encoder was frozen. LoRA added 32,768 trainable weights at rank 8 to 16 query and value layers, and a new two-class decoder added 395,266 weights. Training used 85 Sen1Floods11 images from India and Pakistan. 65 images from Paraguay chose the best epoch, and 67 images from the USA were kept for one final test. It ran for 8 epochs with cross-entropy plus Dice loss.

## How good is the flood model?

It failed its comparison. On 67 images of an unseen flood it reached 17.14% water IoU. The simple MNDWI water index reached 76.54%. The trained model sees only red, green and blue light, while MNDWI also uses shortwave infrared. The model is shown as research evidence and never decides a case. The next step is to retrain with infrared bands and test on new floods.

## What license does the flood model have?

The flood model starts from NVIDIA's SegFormer weights. NVIDIA's license allows noncommercial research and evaluation only, and the same limit applies to the trained model. A commercial product needs a base model with a different license. The training images come from the public Sen1Floods11 dataset.

## Who makes the decision?

Fixed rules decide which steps are allowed. With a key, the triage agent picks one of those steps and cites facts for it. The challenger agent can add a hold but can never remove one. A person approves or rejects the step. HydroShield cannot judge drinking-water safety or control equipment. Those decisions belong to the utility and its qualified laboratory.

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

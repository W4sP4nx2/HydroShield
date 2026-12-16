# Product walkthrough

This takes about five minutes. Start the local demo with `bash scripts/run_demo.sh`, then open http://127.0.0.1:8765/. The public version is https://hydroshield-demo.vercel.app.

## 1. See what needs attention

Open **Overview**. It lists two intake cases. The **bell** at the top right counts what is waiting for a person. Open it to see one card for each item. **Open case** takes you to the review. **Mark as seen** closes the card and never changes the case or its hold.

## 2. Handle a water alert

1. Select **Review and acknowledge**. You can also open **Intake rehearsal** under **Human controls**.
2. Under INTAKE-01, enter a name, tick **I reviewed this evidence** and select **Acknowledge intake case**. It records 09:17 UTC.
3. Choose **Duty supervisor**, tick the approval box and select **Approve simulated handoff**. The case goes to the water-quality analyst.
4. Under INTAKE-02, approve the handoff the same way. The sensor fault goes to the OT lead. The case stays on hold.

## 3. Run the agents and the satellite model

1. Open **Technical settings**, then **Agentic actions**.
2. Under **Review one case**, choose INTAKE-01 or INTAKE-02 and select **Run agents**.
3. Choose SAT-02. Compare the trained model's water map with the water index and the expert label. The line above the maps names the image source: a saved copy, or [Google Earth Engine](ML_DEPLOYMENT.md#satellite-images-from-google-earth-engine) once you turn it on.
4. Under **Cases and handoffs**, enter a name and select **Approve** or **Reject**.
5. Under **Records**, download the receipts or handoffs, or select **Check the log** to see whether any earlier record was changed.

## 4. Turn on the AI

Paste your OpenRouter or Gemini key in the Hydro chat and select **Check and use**, or use **Technical settings**. The agents and the Hydro chat then use it. Without a key, the agents follow fixed rules and Hydro shows the matching scenario.

## 5. Ask Hydro

Select the **Hydro** bubble at the bottom right. Ask "Why is INTAKE-02 on hold?" or "What is the turbidity policy?". Hydro answers only from the [water scenarios](SCENARIOS.md) and shows which one it used.

## 6. Finish on the results

Open **Indicators**, then **Pilot results**. These numbers are synthetic and are not results from a real utility.

## How a case is decided

Under **Agentic actions**, select **Run all four cases**. Open a case under **How a case is decided** to see each step.

| Block | What it reads | Model or rule | What it can do |
| --- | --- | --- | --- |
| Evidence agent | Readings, sensor health and lab result | Fixed intake rule | Qualify the case or hold it |
| Vision agent | Camera model status, from Railway on the public site | No image is read for these cases | Report the status only |
| Satellite agent (SAT cases) | One public satellite image | SegFormer + LoRA and a water index, research only | Show two water maps. The case stays on hold |
| Triage agent | The checked facts | Your OpenRouter or Gemini model, or fixed rules without a key | Pick one permitted next step |
| Challenger agent | The same facts and the suggested step | The same provider. Skipped without a key | Add a hold. It can never remove one |
| Hydro chat | The demo scenarios | Scenario search, plus your AI model with a key | Explain a case or policy. It does not feed the decision |
| Person | The suggested step, the facts and any hold | Human judgement | Approve or reject, which writes the receipt |

Triage and challenger normally use the same model, so the second check is not independent. The research SegFormer model and the camera model are separate models. Neither can release a hold.

## Where each feature lives

Each feature has one place on the dashboard.

| Building block | Page | Address | Code |
| --- | --- | --- | --- |
| Intake cases and rule | Overview, Intake rehearsal | `/demo/intake/state` | `backend/intake_rehearsal.py` |
| Service notices | Overview | `GET /agents/api/alerts` | `backend/agents/alerts.py` |
| Cards that need a person | Bell, with the same list on Agentic actions | `/agents/api/cards` | `backend/agents/cards.py` |
| Review one case | Agentic actions | `POST /agents/api/review` | `backend/agents/crew.py` |
| Satellite maps | Agentic actions, with a SAT case | `POST /agents/api/satellite` | `backend/agents/satellite.py`, `earth_engine.py` |
| Decision and receipt | Agentic actions | `POST /agents/api/decision` | `backend/agents/records.py` |
| Record log, downloads and check | Agentic actions | `/agents/api/exports/...` | `backend/agents/store.py` |
| Typed messages | Agentic actions | `/agents/api/contracts` | `backend/agents/contracts.py` |
| AI key and connection test | API key and runtime | `/agents/api/key`, `/agents/api/live-test` | `backend/agents/providers.py` |
| Questions about scenarios and policies | Hydro bubble | `/agents/api/hydro/chat` | `backend/agents/hydro_chat.py`, `knowledge.py` |
| Camera model | Flood review | `/edge/v1/vision/...` | `backend/app/` |
| Health and readiness | API playground | `/health`, `/ready` | `src/hydroshield/health.py` |

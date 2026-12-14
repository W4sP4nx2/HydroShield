# MaSTr1325 human duplicate-review gate

This gate converts the 22 contact-sheet review from an informal spreadsheet
task into a hash-bound human decision. It does not ask the reviewer to infer
unknown publisher capture sequences, and it never allows an AI recommendation
to count as human acceptance.

## Evidence to review

The controlled review pack is outside Git at:

```text
~/Desktop/HydroShield-data/mastr1325/duplicate-review/
├── DUPLICATE_REVIEW.csv
├── DUPLICATE_REVIEW_SUMMARY.json
└── contact_sheets/dhash-001.png ... dhash-022.png
```

The generated template
`artifacts/reports/MASTR1325_DUPLICATE_REVIEW_DECISION_TEMPLATE_2026-12-03.json`
binds the CSV, summary and every contact sheet by SHA-256. Generated artifacts
are excluded from the source ZIP, so the template can be reproduced with:

```bash
uv run hydroshield-duplicate-review template \
  --review-csv ~/Desktop/HydroShield-data/mastr1325/duplicate-review/DUPLICATE_REVIEW.csv \
  --summary ~/Desktop/HydroShield-data/mastr1325/duplicate-review/DUPLICATE_REVIEW_SUMMARY.json \
  --output artifacts/reports/MASTR1325_DUPLICATE_REVIEW_DECISION_<revision>.json
```

## Human procedure

In the local dashboard, open [Technical settings → Duplicate
review](http://127.0.0.1:8765/#duplicate-review). It reads the configured review
pack and offers the same local draft and final downloads. Use **Save draft**
and **Resume from a saved draft** to move unfinished work between worksheet
tabs. [Local server setup](INTAKE_REHEARSAL.md#run-locally)

For keyboard navigation, zoom and screen-reader structure, generate the static
HTML evidence index beside the review summary. It embeds source hashes and links
to every full-resolution contact sheet, but it is deliberately not a decision
form and cannot issue a receipt:

```bash
uv run hydroshield-duplicate-review accessibility-index \
  --review-csv ~/Desktop/HydroShield-data/mastr1325/duplicate-review/DUPLICATE_REVIEW.csv \
  --summary ~/Desktop/HydroShield-data/mastr1325/duplicate-review/DUPLICATE_REVIEW_SUMMARY.json \
  --output ~/Desktop/HydroShield-data/mastr1325/duplicate-review/review_index.html
```

The PDF packet is a printable convenience copy and is not tagged. The semantic
HTML index plus the bound JSON decision template are the baseline accessible
workflow. To avoid hand-editing JSON, generate the separate local reviewer
worksheet beside the evidence:

```bash
uv run hydroshield-duplicate-review reviewer-worksheet \
  --review-csv ~/Desktop/HydroShield-data/mastr1325/duplicate-review/DUPLICATE_REVIEW.csv \
  --summary ~/Desktop/HydroShield-data/mastr1325/duplicate-review/DUPLICATE_REVIEW_SUMMARY.json \
  --output ~/Desktop/HydroShield-data/mastr1325/duplicate-review/review_worksheet_resumable.html
```

The worksheet runs entirely in the browser, makes no external request, supports
all three allowed actions and downloads a hash-bound decision JSON. Every group
requires an inspection confirmation, action and human rationale; all four final
attestations start unchecked. Its client-side checks are convenience only. The
export is not approved until the Python `validate` and `finalize` commands pass,
and it never authorizes training.

Use **Save draft** during the review to download
`MASTR1325_REVIEW_PROGRESS.json`. To continue, open the same worksheet and
choose that file under **Resume from a saved draft**. The worksheet checks
the review CSV, summary and contact-sheet hashes embedded in the draft.
The progress count reflects completed group entries. Use **Go to next
unfinished group** from the progress panel or from the end of a group.
The group list marks entries that still need review. Contact sheets open in
a separate tab so the worksheet stays open. Final attestations are cleared
on restore and must be confirmed after reviewing all groups.
The final decision download is `DUPLICATE_REVIEW_DECISION.json`, which is
the input to Python validation.
Python checks each rationale's length after removing outer whitespace.
The review commands hash the same CSV, summary and decision bytes they use.
Refreeze carries the verified decision and receipt bytes into the new bundle.

An optional conservative draft can copy the existing AI recommendation into
the decision structure. It never proposes an exclusion, keeps the reviewer and
attestations incomplete, labels every rationale `AI_DRAFT`, and is rejected by
the validator until an accountable human replaces every rationale:

```bash
uv run hydroshield-duplicate-review recommendation-draft \
  --review-csv ~/Desktop/HydroShield-data/mastr1325/duplicate-review/DUPLICATE_REVIEW.csv \
  --summary ~/Desktop/HydroShield-data/mastr1325/duplicate-review/DUPLICATE_REVIEW_SUMMARY.json \
  --recommendation artifacts/reports/MASTR1325_DUPLICATE_REVIEW_RECOMMENDATION_2026-11-30.json \
  --output ~/Desktop/HydroShield-data/mastr1325/duplicate-review/DUPLICATE_REVIEW_DECISION_DRAFT.json
```

The draft is an editing aid only. It cannot become a receipt merely by changing
the reviewer fields: all `AI_DRAFT` rationales are schema-invalid, and the
human must still inspect every contact sheet and deliberately sign all four
attestations.

1. Open every contact sheet from `dhash-001` through `dhash-022`.
2. Use the local worksheet to export the decision JSON, or copy the generated
   template into the controlled external review folder and edit it directly.
   Do not edit the source CSV, summary or images.
3. Record the accountable human's stable `reviewer_id` and an explicit UTC
   timestamp. The worksheet records the UTC export time automatically.
4. Set all four attestations to `true` only after the visual review is complete.
5. Choose exactly one action for every group:

| Action | When to use it | Member rule |
| --- | --- | --- |
| `ACCEPT_CONSERVATIVE_GROUP` | Images are distinct or near-sequence frames and should remain together to prevent leakage | Keep every member; exclude none |
| `EXCLUDE_EXACT_DUPLICATES` | Human inspection finds byte- or visually exact redundant frames | Keep at least one; list every rejected member |
| `EXCLUDE_ALL` | The complete group is unusable for a documented reason | Exclude every member |

Do not split a collision into invented capture groups. Keeping visually
different images under one conservative dependency group may reduce the usable
sample count, but it avoids claiming independence that the publisher metadata
cannot establish.

6. Replace every placeholder reason with a concise visual rationale. The JSON
must cover all 22 groups and all 63 flagged samples exactly once.
7. Dry-run the completed decision. This executes the same hash, group, member,
   identity and attestation checks but issues no receipt and authorizes nothing:

```bash
review_dir="$HOME/Desktop/HydroShield-data/mastr1325/duplicate-review"
decision_file="$HOME/Downloads/DUPLICATE_REVIEW_DECISION.json"

uv run hydroshield-duplicate-review validate \
  --review-csv "$review_dir/DUPLICATE_REVIEW.csv" \
  --summary "$review_dir/DUPLICATE_REVIEW_SUMMARY.json" \
  --decision "$decision_file"
```

8. Finalize the validated decision into a non-overwriting receipt:

```bash
uv run hydroshield-duplicate-review finalize \
  --review-csv "$review_dir/DUPLICATE_REVIEW.csv" \
  --summary "$review_dir/DUPLICATE_REVIEW_SUMMARY.json" \
  --decision "$decision_file" \
  --output "$review_dir/DUPLICATE_REVIEW_RECEIPT.json"
```

The validator rejects a missing or extra group, incomplete member partition,
placeholder reviewer, non-UTC timestamp, false attestation, modified source,
changed contact sheet or output overwrite.

## Within-group pixel comparisons

The review guide lists the closest pair in each group and links to the exact
contact sheet and original frames. The audit compared all 181 within-group
pairs against the frozen manifest. No pair had identical decoded RGB pixels.
The RGB gap and water-label differences can guide visual inspection. The
accountable reviewer records the disposition after inspecting every sheet.
22-group review guide (`outputs/MASTR1325_GROUP_REVIEW_EVIDENCE_2026-12-10.md`)

Run the audit from the HydroShield project directory with a new output path.

```sh
mastr_data="$HOME/Desktop/HydroShield-data/mastr1325"
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.camera_duplicate_evidence \
  --manifest "$mastr_data/exploratory-bundle/manifest.csv" \
  --review-csv "$mastr_data/duplicate-review/DUPLICATE_REVIEW.csv" \
  --summary "$mastr_data/duplicate-review/DUPLICATE_REVIEW_SUMMARY.json" \
  --contract configs/data_contract.yaml --output /tmp/mastr-group-review-evidence.json
```

## Near-matches across splits

The exact-hash groups cover one kind of similarity. A wider read-only screen
found 987 cross-split pairs within four hash bits and visible near-matches
between train and held-out roles. The review note shows the closest examples.
Keep the existing experiment under its exploratory claim ceiling. A
capture-independent performance claim needs a separately reviewed split or
independent holdout.
Cross-split review (`outputs/MASTR1325_CROSS_SPLIT_REVIEW_2026-12-10.md`)

To reproduce the review from the project root, choose fresh output paths.

```sh
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.camera_split_similarity \
  --manifest "$HOME/Desktop/HydroShield-data/mastr1325/exploratory-bundle/manifest.csv" \
  --output /tmp/mastr-cross-split.json --contact-sheet /tmp/mastr-cross-split.png
```

To quantify prospective exclusions by whole frozen group, generate a separate
split repair preview. Its JSON lists the groups that each role priority would
quarantine. It is a planning artifact for a separately reviewed manifest.

```sh
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.camera_split_plan \
  --manifest "$HOME/Desktop/HydroShield-data/mastr1325/exploratory-bundle/manifest.csv" \
  --output /tmp/mastr-split-preview.json
```

## What happens after acceptance

- Run the non-overwriting refreeze command below. It revalidates the decision
  against the receipt, filters only the human-bound exclusions, preserves the
  existing conservative split groups, re-runs the manifest audit and visual
  EDA, and creates a deterministic data archive. It always records
  `training_permitted=false`.

```bash
uv run hydroshield-refreeze-mastr-bundle \
  --base-bundle ~/Desktop/HydroShield-data/mastr1325/exploratory-bundle \
  --review-csv ~/Desktop/HydroShield-data/mastr1325/duplicate-review/DUPLICATE_REVIEW.csv \
  --summary ~/Desktop/HydroShield-data/mastr1325/duplicate-review/DUPLICATE_REVIEW_SUMMARY.json \
  --decision /path/to/completed-human-decision.json \
  --duplicate-review-receipt /path/to/DUPLICATE_REVIEW_RECEIPT.json \
  --contract configs/data_contract.yaml \
  --output-bundle /path/to/reviewed-exploratory-bundle \
  --output-archive /path/to/HydroShield-segmentation-data.zip \
  --archive-receipt /path/to/HydroShield-segmentation-data.receipt.json
```

- If any sample is excluded, the new manifest, counts, EDA and archive reflect
  the smaller set. The original bundle remains unchanged.
- Even if every sample is retained, the new evidence bundle contains the
  completed review decision and receipt instead of the pending state.
- Generate a new `COLAB_INPUTS.json` for the new data-archive hash.
- Verify the project, data and authorization hashes inside one live Colab CUDA
  runtime.
- Only then may the ten-image overfit command run.

The receipt deliberately records `training_permitted=false`. It establishes
human review completion only. It does not establish capture independence,
target-site generalisation, model performance, contamination detection,
operator value or climate impact. `reviewer_id` is an accountable attestation,
not cryptographic identity proof; the thesis owner must archive it through the
approved controlled process.


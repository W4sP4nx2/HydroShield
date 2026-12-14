"""Accessible local drafting worksheet for the human duplicate-review gate.

The worksheet can export a schema-shaped JSON file, but it cannot validate the
evidence, issue a receipt or authorize training.  Those responsibilities remain
in :mod:`hydroshield.duplicate_review`.
"""

from __future__ import annotations

import base64
import html
import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from hydroshield.duplicate_review import (
    PLACEHOLDER_REASON_MARKERS,
    PLACEHOLDER_REVIEWER_MARKERS,
    PLACEHOLDER_REVIEWERS,
    SHA256_PATTERN,
    _contact_sheet_bindings,
    _read_review_sources,
    _sha256,
)


class AccessibleDecisionWorksheetReceipt(BaseModel):
    """Evidence that a non-authoritative local worksheet was generated."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    dataset: Literal["mastr1325"] = "mastr1325"
    output_path: str
    output_sha256: str = Field(pattern=SHA256_PATTERN)
    source_review_csv_sha256: str = Field(pattern=SHA256_PATTERN)
    source_summary_sha256: str = Field(pattern=SHA256_PATTERN)
    group_count: int = Field(ge=1)
    sample_count: int = Field(ge=1)
    contact_sheet_count: int = Field(ge=1)
    local_only: Literal[True] = True
    external_requests_present: Literal[False] = False
    authoritative_decision_surface: Literal[False] = False
    receipt_issued: Literal[False] = False
    training_permitted: Literal[False] = False
    next_action: str


def build_accessible_decision_worksheet(
    *, review_csv: Path, summary_path: Path, output_path: Path
) -> AccessibleDecisionWorksheetReceipt:
    """Write a keyboard-friendly local worksheet beside the review evidence."""

    if output_path.exists():
        raise FileExistsError(f"output already exists: {output_path}")
    review_root = summary_path.parent.resolve()
    if output_path.parent.resolve() != review_root:
        raise ValueError("decision worksheet must be written beside the review summary")

    document, evidence = render_accessible_decision_worksheet(
        review_csv=review_csv, summary_path=summary_path
    )
    output_path.write_text(document, encoding="utf-8")
    return AccessibleDecisionWorksheetReceipt(
        output_path=str(output_path.resolve()),
        output_sha256=_sha256(output_path),
        source_review_csv_sha256=evidence["source_review_csv_sha256"],
        source_summary_sha256=evidence["source_summary_sha256"],
        group_count=len(evidence["groups"]),
        sample_count=sum(len(group["sample_ids"]) for group in evidence["groups"]),
        contact_sheet_count=len(evidence["contact_sheets"]),
        next_action=(
            "An accountable human must inspect every group, export the bound JSON, "
            "then run the separate Python validate and finalize commands."
        ),
    )


def render_accessible_decision_worksheet(
    *, review_csv: Path, summary_path: Path
) -> tuple[str, dict[str, Any]]:
    """Render a worksheet and return its bindings for read-only local serving."""
    review_root = summary_path.parent.resolve()
    sources = _read_review_sources(review_csv, summary_path)
    rows_by_group = sources.rows_by_group
    bindings = _contact_sheet_bindings(review_root, sources.summary, rows_by_group)
    bindings_by_group = {item.group_id: item for item in bindings}
    review_csv_sha256 = sources.review_csv_sha256
    summary_sha256 = sources.summary_sha256

    sections: list[str] = []
    for group_id, sample_ids in rows_by_group.items():
        binding = bindings_by_group[group_id]
        safe_group = html.escape(group_id, quote=True)
        sample_text = ", ".join(sample_ids)
        exclusion_controls = "".join(
            '<div class="sample-option">'
            f'<input type="checkbox" id="exclude-{safe_group}-{index}" '
            f'data-exclude-sample value="{html.escape(sample_id, quote=True)}">'
            f'<label for="exclude-{safe_group}-{index}">Exclude sample '
            f"<code>{html.escape(sample_id)}</code></label></div>"
            for index, sample_id in enumerate(sample_ids)
        )
        sections.append(
            f'<section class="review-group" id="{safe_group}" '
            f'data-group-id="{safe_group}" aria-labelledby="heading-{safe_group}">'
            f'<h2 id="heading-{safe_group}" tabindex="-1">{html.escape(group_id)}</h2>'
            f"<p><strong>Samples:</strong> {html.escape(sample_text)}</p>"
            "<figure>"
            f'<a href="{html.escape(binding.path, quote=True)}" target="_blank" rel="noopener">'
            f'<img src="{html.escape(binding.path, quote=True)}" '
            f'alt="Contact sheet for {safe_group}; RGB images and colour mask overlays '
            f'for samples {html.escape(sample_text, quote=True)}."></a>'
            "<figcaption>Open the full-resolution image before deciding. "
            f"SHA-256: <code>{binding.sha256}</code></figcaption></figure>"
            f'<div class="confirm"><input type="checkbox" id="reviewed-{safe_group}" '
            'class="group-reviewed" required>'
            f'<label for="reviewed-{safe_group}">I inspected this contact sheet and its overlays.</label></div>'
            f"<fieldset><legend>Decision for {html.escape(group_id)}</legend>"
            f'<div><input type="radio" id="accept-{safe_group}" name="action-{safe_group}" '
            'value="ACCEPT_CONSERVATIVE_GROUP" required>'
            f'<label for="accept-{safe_group}">Keep every sample together as one conservative dependency group</label></div>'
            f'<div><input type="radio" id="exact-{safe_group}" name="action-{safe_group}" '
            'value="EXCLUDE_EXACT_DUPLICATES">'
            f'<label for="exact-{safe_group}">Exclude only exact redundant samples</label></div>'
            f'<div><input type="radio" id="all-{safe_group}" name="action-{safe_group}" '
            'value="EXCLUDE_ALL">'
            f'<label for="all-{safe_group}">Exclude the complete group as unusable</label></div></fieldset>'
            '<fieldset class="exclusions"><legend>Samples to exclude</legend>'
            "<p>Select none for conservative acceptance, some but not all for exact-duplicate exclusion, "
            "or all for complete-group exclusion.</p>"
            f"{exclusion_controls}</fieldset>"
            f'<label for="reason-{safe_group}"><strong>Human visual rationale</strong></label>'
            f'<textarea id="reason-{safe_group}" class="reason" minlength="10" '
            'maxlength="500" rows="3" required aria-describedby="reason-help"></textarea>'
            f'<div class="review-actions"><button type="button" data-review-next="{safe_group}">'
            "Go to next unfinished group</button>"
            '<a href="#group-list">Return to group list</a></div></section>'
        )

    navigation = "".join(
        f'<li><a href="#{html.escape(group_id, quote=True)}">{html.escape(group_id)}</a>'
        f'<span class="group-state" id="status-{html.escape(group_id, quote=True)}"></span></li>'
        for group_id in rows_by_group
    )
    bootstrap = {
        "schema_version": 1,
        "study_class": "PUBLIC_VISION_FEASIBILITY",
        "dataset": "mastr1325",
        "source_review_csv_sha256": review_csv_sha256,
        "source_summary_sha256": summary_sha256,
        "contact_sheets": [item.model_dump(mode="json") for item in bindings],
        "placeholder_reviewers": sorted(PLACEHOLDER_REVIEWERS),
        "placeholder_reviewer_markers": PLACEHOLDER_REVIEWER_MARKERS,
        "placeholder_reason_markers": PLACEHOLDER_REASON_MARKERS,
        "groups": [
            {"group_id": group_id, "sample_ids": sample_ids}
            for group_id, sample_ids in rows_by_group.items()
        ],
    }
    encoded_bootstrap = base64.b64encode(
        json.dumps(bootstrap, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).decode("ascii")

    document = _WORKSHEET_HTML
    replacements = {
        "__GROUP_COUNT__": str(len(rows_by_group)),
        "__SAMPLE_COUNT__": str(sum(len(items) for items in rows_by_group.values())),
        "__CSV_SHA__": review_csv_sha256,
        "__SUMMARY_SHA__": summary_sha256,
        "__NAVIGATION__": navigation,
        "__SECTIONS__": "".join(sections),
        "__BOOTSTRAP__": encoded_bootstrap,
    }
    for marker, value in replacements.items():
        document = document.replace(marker, value)
    return document, bootstrap


_WORKSHEET_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MaSTr1325 human duplicate-review worksheet</title>
<style>
:root { color-scheme: light; font-family: system-ui, -apple-system, sans-serif; line-height: 1.5; }
body { margin: 0; color: #102a30; background: #fff; }
header, main, footer { max-width: 76rem; margin: auto; padding: 1.25rem; }
header { background: #0c355f; color: #fff; max-width: none; }
header > * { max-width: 76rem; margin-left: auto; margin-right: auto; }
.warning { background: #fff1c7; color: #5d3b00; border-left: .4rem solid #a96500; padding: 1rem; }
.boundary { background: #e8f1f8; border-left: .4rem solid #0c355f; padding: 1rem; }
.review-group { border-top: .2rem solid #0c355f; padding-top: 1rem; margin-top: 2.5rem; }
img { display: block; max-width: 100%; height: auto; border: 1px solid #52666c; }
figure { margin: 1rem 0; }
figcaption, code { overflow-wrap: anywhere; }
fieldset { margin: 1rem 0; padding: 1rem; }
fieldset > div, .sample-option, .confirm { margin: .65rem 0; }
label { margin-left: .35rem; }
label[for^="reason-"] { display: block; margin: .75rem 0 .35rem; }
textarea, input[type="text"] { box-sizing: border-box; width: 100%; max-width: 54rem; font: inherit; padding: .55rem; }
button { font: inherit; font-weight: 700; padding: .75rem 1rem; background: #146c43; color: #fff; border: 0; border-radius: .2rem; }
button:hover { background: #0b4d2d; }
a { color: #005ea8; }
a:focus, button:focus, input:focus, textarea:focus { outline: .2rem solid #ffbf47; outline-offset: .15rem; }
.skip { position: absolute; left: -10000px; top: auto; }
.skip:focus { left: 1rem; top: 1rem; background: #fff; color: #000; padding: .75rem; z-index: 10; }
.error-summary { border: .25rem solid #b10e1e; padding: 1rem; margin: 1rem 0; }
.success { border-left: .4rem solid #146c43; padding: 1rem; background: #e8f5ed; }
nav ol { columns: 2; }
.review-actions { display: flex; flex-wrap: wrap; align-items: center; gap: .75rem; margin-top: 1rem; }
.group-state { color: #445b68; font-size: .9em; }
@media (max-width: 42rem) { nav ol { columns: 1; } }
@media print { .skip, nav, button { display: none; } .review-group { break-before: page; } }
</style>
</head>
<body>
<a class="skip" href="#main">Skip to review form</a>
<header><h1>MaSTr1325 human duplicate-review worksheet</h1>
<p>__GROUP_COUNT__ visual groups · __SAMPLE_COUNT__ flagged samples</p></header>
<main id="main">
<p class="warning"><strong>This is a drafting aid, not approval.</strong> It runs locally, sends no data, and cannot issue a receipt or authorize training. Exported JSON must pass the Python validator and finalizer.</p>
<section aria-labelledby="draft-heading">
<h2 id="draft-heading">Review progress</h2>
<p id="review-progress" role="status"></p>
<div class="review-actions">
<button type="button" data-review-next="">Go to next unfinished group</button>
<button type="button" id="save-draft">Save draft</button>
</div>
<p><label for="review-draft"><strong>Resume from a saved draft</strong></label><br>
<input type="file" id="review-draft" accept=".json,application/json" aria-describedby="draft-help"></p>
<p id="draft-help">Loading replaces the entries on this page. Confirm the final attestations after completing the review.</p>
<p id="draft-status" role="status"></p>
</section>
<details class="boundary"><summary>Study scope and evidence bindings</summary>
<p>Completion records human review of these exact contact sheets only. It does not establish capture independence, target-site transfer, contamination detection, model performance, operator benefit or climate impact.</p>
<p>Review CSV SHA-256: <code>__CSV_SHA__</code><br>Summary SHA-256: <code>__SUMMARY_SHA__</code></p></details>
<p id="reason-help">Each rationale must contain 10–500 characters written by the accountable human reviewer.</p>
<nav aria-labelledby="group-list"><h2 id="group-list">Review groups</h2><ol>__NAVIGATION__</ol></nav>
<form id="review-form">
<section aria-labelledby="identity-heading"><h2 id="identity-heading">Reviewer identity</h2>
<label for="reviewer-id"><strong>Stable accountable reviewer identifier</strong></label><br>
<input type="text" id="reviewer-id" name="reviewer-id" maxlength="128" pattern="[A-Za-z0-9._:@+\\-]{3,128}" autocomplete="off" required>
<p>The export timestamp is recorded in UTC when you activate the export button.</p></section>
__SECTIONS__
<section aria-labelledby="attestation-heading"><h2 id="attestation-heading" tabindex="-1">Final attestations</h2>
<p>Check each statement only after completing all groups.</p>
<div><input type="checkbox" id="attest-reviewed" required><label for="attest-reviewed">I reviewed every bound contact sheet.</label></div>
<div><input type="checkbox" id="attest-human" required><label for="attest-human">These decisions and rationales are mine, not an AI decision.</label></div>
<div><input type="checkbox" id="attest-dhash" required><label for="attest-dhash">I understand that dHash does not prove capture identity.</label></div>
<div><input type="checkbox" id="attest-ceiling" required><label for="attest-ceiling">I accept the exploratory no-generalization claim ceiling.</label></div>
</section>
<div id="validation-summary" tabindex="-1" aria-live="polite"></div>
<button type="submit">Validate fields and export bound JSON</button>
</form>
</main>
<footer><p>HydroShield public-vision feasibility study · accountable human review required</p></footer>
<script>
"use strict";
const bootstrap = JSON.parse(atob("__BOOTSTRAP__"));
const form = document.getElementById("review-form");
const summary = document.getElementById("validation-summary");
const reviewer = document.getElementById("reviewer-id");
const draftFile = document.getElementById("review-draft");
const progress = document.getElementById("review-progress");
const draftStatus = document.getElementById("draft-status");
const nextButtons = document.querySelectorAll("[data-review-next]");
const attestationHeading = document.getElementById("attestation-heading");
const attestationControls = {
  reviewed_every_contact_sheet: document.getElementById("attest-reviewed"),
  decisions_are_human_not_ai: document.getElementById("attest-human"),
  understands_dhash_does_not_prove_capture_identity: document.getElementById("attest-dhash"),
  accepts_exploratory_no_generalization_claim_ceiling: document.getElementById("attest-ceiling")
};
const groups = bootstrap.groups.map(group => {
  const section = document.getElementById(group.group_id);
  return {
    ...group,
    heading: document.getElementById("heading-" + group.group_id),
    status: document.getElementById("status-" + group.group_id),
    reviewed: section.querySelector(".group-reviewed"),
    actions: Array.from(section.querySelectorAll('input[type="radio"]')),
    exclusions: Array.from(section.querySelectorAll("[data-exclude-sample]")),
    reason: section.querySelector(".reason")
  };
});

function groupEntry(group) {
  return {
    group_id: group.group_id,
    reviewed: group.reviewed.checked,
    action: group.actions.find(input => input.checked)?.value ?? "",
    excluded_sample_ids: group.exclusions.filter(input => input.checked).map(input => input.value),
    reason: group.reason.value
  };
}

function partitionIssue(entry, count) {
  const excluded = entry.excluded_sample_ids.length;
  switch (entry.action) {
    case "ACCEPT_CONSERVATIVE_GROUP":
      return excluded === 0 ? "" : "conservative acceptance must exclude none.";
    case "EXCLUDE_EXACT_DUPLICATES":
      return excluded > 0 && excluded < count ? "" : "exact-duplicate exclusion must keep and exclude at least one sample.";
    case "EXCLUDE_ALL":
      return excluded === count ? "" : "complete-group exclusion must select every sample.";
    default:
      return "choose an action.";
  }
}

function groupIssue(entry, count) {
  if (!entry.reviewed) return "Confirm that you inspected the contact sheet.";
  const issue = partitionIssue(entry, count);
  if (issue) return issue;
  const reason = entry.reason.trim();
  const length = Array.from(reason).length;
  if (length < 10 || length > 500) return "Enter a visual rationale of 10–500 characters.";
  if (bootstrap.placeholder_reason_markers.some(marker => reason.toUpperCase().includes(marker))) {
    return "Replace the draft text with your own visual rationale.";
  }
  return "";
}

function unfinishedGroups() {
  return groups.filter(group => groupIssue(groupEntry(group), group.sample_ids.length));
}

function updateProgress() {
  const unfinished = new Set(unfinishedGroups());
  for (const group of groups) {
    group.status.textContent = unfinished.has(group) ? " · To review" : " · Complete";
  }
  for (const button of nextButtons) {
    button.textContent = unfinished.size ? "Go to next unfinished group" : "Go to final attestations";
  }
  const text = (groups.length - unfinished.size) + " of " + groups.length + " group entries complete.";
  if (progress.textContent !== text) progress.textContent = text;
}

for (const button of nextButtons) {
  button.addEventListener("click", function () {
    const unfinished = new Set(unfinishedGroups());
    const currentIndex = groups.findIndex(group => group.group_id === button.dataset.reviewNext);
    const next = groups.slice(currentIndex + 1).find(group => unfinished.has(group))
      ?? groups.find(group => unfinished.has(group));
    (next?.heading ?? attestationHeading).focus();
  });
}

function downloadJson(payload, filename) {
  const blob = new Blob([JSON.stringify(payload, null, 2) + "\\n"], {type: "application/json"});
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function validateDraft(draft) {
  if (
    !draft || draft.kind !== "mastr1325-review-progress" || draft.schema_version !== 1 ||
    draft.source_review_csv_sha256 !== bootstrap.source_review_csv_sha256 ||
    draft.source_summary_sha256 !== bootstrap.source_summary_sha256 ||
    JSON.stringify(draft.contact_sheets) !== JSON.stringify(bootstrap.contact_sheets)
  ) throw new Error("Choose a draft saved for these exact review files and contact sheets.");
  if (
    typeof draft.reviewer_id !== "string" || draft.reviewer_id.length > 128 ||
    !Array.isArray(draft.groups) || draft.groups.length !== groups.length
  ) throw new Error("The draft contains invalid reviewer or group fields.");

  draft.groups.forEach((entry, index) => {
    const group = groups[index];
    if (
      !entry || entry.group_id !== group.group_id ||
      typeof entry.reviewed !== "boolean" ||
      (entry.action !== "" && !group.actions.some(input => input.value === entry.action)) ||
      typeof entry.reason !== "string" || entry.reason.length > 500 ||
      !Array.isArray(entry.excluded_sample_ids) ||
      new Set(entry.excluded_sample_ids).size !== entry.excluded_sample_ids.length ||
      !entry.excluded_sample_ids.every(id => group.sample_ids.includes(id))
    ) throw new Error("The draft contains invalid fields for " + group.group_id + ".");
  });
}

document.getElementById("save-draft").addEventListener("click", function () {
  downloadJson({
    kind: "mastr1325-review-progress",
    schema_version: 1,
    source_review_csv_sha256: bootstrap.source_review_csv_sha256,
    source_summary_sha256: bootstrap.source_summary_sha256,
    contact_sheets: bootstrap.contact_sheets,
    reviewer_id: reviewer.value,
    groups: groups.map(groupEntry)
  }, "MASTR1325_REVIEW_PROGRESS.json");
  draftStatus.textContent = "Draft downloaded.";
});

draftFile.addEventListener("change", async function () {
  const file = draftFile.files[0];
  if (!file) return;
  try {
    const draft = JSON.parse(await file.text());
    validateDraft(draft);
    reviewer.value = draft.reviewer_id;
    draft.groups.forEach((entry, index) => {
      const group = groups[index];
      group.reviewed.checked = entry.reviewed;
      group.reason.value = entry.reason;
      for (const input of group.actions) input.checked = input.value === entry.action;
      const excluded = new Set(entry.excluded_sample_ids);
      for (const input of group.exclusions) input.checked = excluded.has(input.value);
    });
    for (const input of Object.values(attestationControls)) input.checked = false;
    summary.className = "";
    summary.textContent = "";
    updateProgress();
    draftStatus.textContent = "Draft restored. Confirm the final attestations after completing the review.";
  } catch (error) {
    draftStatus.textContent = "Draft could not be loaded. " + error.message;
  } finally {
    draftFile.value = "";
  }
});

form.addEventListener("input", updateProgress);
updateProgress();

form.addEventListener("submit", function (event) {
  event.preventDefault();
  summary.className = "";
  summary.textContent = "";
  if (!form.reportValidity()) return;

  const errors = [];
  const reviewerId = reviewer.value.trim();
  const normalizedReviewer = reviewerId.toLowerCase();
  if (bootstrap.placeholder_reviewers.includes(normalizedReviewer) ||
      bootstrap.placeholder_reviewer_markers.some(marker => normalizedReviewer.includes(marker))) {
    errors.push("Enter your accountable reviewer identifier.");
  }
  const decisions = groups.map(group => {
    const entry = groupEntry(group);
    const issue = groupIssue(entry, group.sample_ids.length);
    if (issue) errors.push(group.group_id + ": " + issue);
    const excluded = new Set(entry.excluded_sample_ids);
    return {
      group_id: group.group_id,
      action: entry.action,
      kept_sample_ids: group.sample_ids.filter(sample => !excluded.has(sample)),
      excluded_sample_ids: entry.excluded_sample_ids,
      reason: entry.reason.trim()
    };
  });
  if (errors.length) {
    summary.className = "error-summary";
    const heading = document.createElement("h2");
    heading.textContent = "Correct these decision errors";
    const list = document.createElement("ul");
    for (const message of errors) {
      const item = document.createElement("li");
      item.textContent = message;
      list.appendChild(item);
    }
    summary.append(heading, list);
    summary.focus();
    return;
  }

  downloadJson({
    schema_version: bootstrap.schema_version,
    study_class: bootstrap.study_class,
    dataset: bootstrap.dataset,
    source_review_csv_sha256: bootstrap.source_review_csv_sha256,
    source_summary_sha256: bootstrap.source_summary_sha256,
    contact_sheets: bootstrap.contact_sheets,
    reviewer_id: reviewerId,
    reviewed_at_utc: new Date().toISOString(),
    attestations: Object.fromEntries(
      Object.entries(attestationControls).map(([name, input]) => [name, input.checked])
    ),
    decisions: decisions
  }, "DUPLICATE_REVIEW_DECISION.json");
  summary.className = "success";
  summary.textContent = "Decision exported for Python validation and finalization.";
  summary.focus();
});
</script>
</body>
</html>
"""

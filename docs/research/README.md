# Research-paper sources

The four Markdown files in this directory are the editable sources for the
Session 2, 3, 4 and 6 HydroShield climate-tech papers. Build the PDFs from the repository
root with:

```bash
.venv/bin/python docs/research/build_implementation_receipt.py
.venv/bin/python docs/research/build_analysis_figures.py
.venv/bin/python docs/research/build_papers.py
.venv/bin/python docs/research/build_canvas_pdfs.py
```

Install the isolated document-build dependencies with
`uv pip install --python .venv/bin/python -r docs/research/requirements-pdf.txt`.
The paper builder uses `markdown-it-py`, `python-docx`, `pypdf` and LibreOffice
(`soffice` on `PATH`). It creates structured temporary Word files, exports
tagged PDFs with the PDF/UA export option, and checks the tag tree. Matplotlib
generates dataset-scope, scatterplot, missingness, exploratory-baseline,
evidence-gate and satellite-context figures from versioned contracts, prepared
tables and reports. These packages are not part of the edge runtime.
Builds go to the sibling folder ../HydroShield-PDF/research/ by default.
The editable papers cover [Session 2](session_2_mission_north_star.md),
[Session 3](session_3_problem_customer_mvp.md),
[Session 4](session_4_riskiest_assumption.md) and
[Session 6](session_6_theory_of_change_and_measurement_plan.md).
The [canvas builder](build_canvas_pdfs.py) also exports the
[business model](business_model_canvas_review_pdf.md) and emergency coordination note.

The PDFs include document language, headings, lists, column headers, links,
figure alternatives, and nearby long descriptions. We check structural tags and
reading sequence with `python docs/research/verify_papers.py`, and inspect the
rendered pages. The independent veraPDF results and the outstanding screen-reader
review are recorded in [PDF accessibility review](PDF_ACCESSIBILITY_REVIEW.md).
Automated checks alone do not replace a screen-reader review.
Rendered inspection PNGs belong under `tmp/pdfs/`; the reproducible
source figures remain under `docs/research/figures/`.

[`RESEARCH_SOURCES.md`](RESEARCH_SOURCES.md) is the controlled source/evidence register. It separates
source authority from evidence use, records excluded technologies, and prevents
public or synthetic material from being reported as target-utility validation.
The verified ten-paper climate-adaptation AI set is maintained separately in
[`cites/README.md`](../../cites/README.md), with a Pydantic-validated YAML
register and BibTeX. It treats arXiv:2603.06278 as the primary staged-adaptation
method anchor, HydroSphere as a governance and negative-control case, and
arXiv:2601.18897 as an explainable-uncertainty source. The register explicitly
excludes autonomous treatment control and literature-derived performance or
climate-impact claims.
[`EVIDENCE_CLAIM_LEDGER.md`](EVIDENCE_CLAIM_LEDGER.md) separates
implemented-and-fixture-tested behavior, exploratory proxy results, target-site
validation and measured field effect. Its figures are built from the generated
test receipt, versioned proxy reports and
[`thesis_evidence.yaml`](../../configs/thesis_evidence.yaml); no missing release
gate is inferred from a passing unit test.
[`MATH_EQUATION_SOURCES.md`](MATH_EQUATION_SOURCES.md) is the equation-level
citation map. It labels every method as standard, adapted, or project-defined
and states what each related paper does and does not support.
[`LITERATURE_REVIEW_EQUATIONS_AND_FOUNDATION_MODEL.md`](LITERATURE_REVIEW_EQUATIONS_AND_FOUNDATION_MODEL.md)
turns that map into a thesis literature review. It corrects the six-contract
formulas, connects them to the north-star outcomes, and distinguishes the
implemented prototype/student baselines from proposed foundation-teacher work.
The ClimateBench v2 citation and its method-only disposition are also recorded
there; the architecture decision is
[`ADR-002`](../ADR-002-MINIMAL-DATA-ENGINEERING-AND-CLIMATEBENCH.md).
Core public GPM/Sentinel context, its equations, provenance requirements and
context-hidden/context-shown ablation are controlled by
[`ADR-005`](../ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md). The equation and slice
code is fixture-tested, and a controlled bounded run has processed real
Sentinel-1 RTC and Sentinel-2 L2A clips. GPM pixels, calibrated thresholds,
event ground truth, the context ablation and every model-bias result remain
unmeasured.
Security, RAG provenance, availability, capacity and feasibility are specified
in [`ADR-003`](../ADR-003-SECURITY-RESILIENCE-AND-RAG-READINESS.md) and its
machine-readable [NIST CSF current/target profile](../../configs/nist_csf_profile.yaml).
These are release gates, not additional climate-impact outcomes.

The reference lists contain only public, professionally attributable sources
and controlled project evidence.

The 30 November 2026 revision updates only the existing Session 3, Session 4
and Session 6 papers. It adds the optional Gemini/ADK review boundary,
trajectory-evaluation risk and the paired future operator-study design. It does
not create a new PDF, change the Session 2 paper or present agentic review as a
climate-impact pathway.


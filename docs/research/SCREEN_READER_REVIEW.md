# HydroShield PDF screen-reader review: handoff

**Status: not yet performed.** Source/tag and rendered visual checks passed for
the files with the hashes below. Session 3, Session 4 and Session 6 still need an
independent PDF/UA-1 rerun after their 30 November rebuild. An actual
screen-reader review remains pending. We must not report full accessibility
until the machine rerun, human review, repairs and retest are complete.

## Files to review

Verify the SHA-256 before testing; if a PDF is rebuilt or the hash differs,
record the new hash and rerun the automated checks before using the result.

| Paper | File in `../HydroShield-PDF/research/` | SHA-256 |
| --- | --- | --- |
| Session 2 | `HydroShield_Session_2_Mission_and_North_Star.pdf` | `ccbc7ab15fb062dbf3192992a8c694cb882e58a10d1a4582ceb62262f3c5eb72` |
| Session 3 | `HydroShield_Session_3_Problem_Customer_and_MVP.pdf` | `3bcf17852c136a45dc3c44657152f2372ecd36df1f0c8234809f3b1428766a05` |
| Session 4 | `HydroShield_Session_4_Riskiest_Assumption.pdf` | `5a4887ca75150e74831cd9d4b5d39e3b9783b02118fda5fde98b01f0420bb832` |
| Session 6 | `HydroShield_Session_6_Theory_of_Change_and_Measurement_Plan.pdf` | `d5fd7bebe755be263f5d7f6c883af521236c24e2d0bcb77bb4269fe3fbf2d437` |

## Review procedure

Record the reviewer, date, operating system, PDF reader and version, and screen
reader and version. For **each complete file**, navigate with the screen reader:

1. Open the PDF and verify its announced title, researcher name and language.
2. Navigate its headings in order and check their levels; then read sequentially
   through the full document, including page breaks, lists and references. Note
   missing, repeated or out-of-order material and unintelligible symbols.
3. Navigate every table by row and column. Check that header associations and
   cell contents are understandable, including when a table spans pages.
4. Reach every figure; confirm its short alternative is announced and that the
   nearby long description can be found and read. Check that the description
   conveys the figure's meaning without relying on color alone.
5. Navigate and activate representative reference links; check their announced
   names and destinations. Record problems with each affected link.

Useful locations for starting the review; they do **not** replace checking the
whole document:

| Paper | Specific checks |
| --- | --- |
| Session 2 | SDG and theory-of-change sections; every figure and long description; all references. |
| Session 3 | Data-request and release-gate tables; every figure and long description; all references. |
| Session 4 | Risk and test-plan tables; every figure and long description; the decision matrix; all references. |
| Session 6 | Theory-of-change and measurement tables; all references and links. |

## Results

| Paper | Reviewer / date / software versions | Opening and headings | Full reading order and lists | Tables | All figures and descriptions | Links | Findings / location |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Session 2 | Pending | Pending | Pending | Pending | Pending | Pending | — |
| Session 3 | Pending | Pending | Pending | Pending | Pending | Pending | — |
| Session 4 | Pending | Pending | Pending | Pending | Pending | Pending | — |
| Session 6 | Pending | Pending | Pending | Pending | Pending | Pending | — |

Use **pass**, **fail**, or **not tested**, and record exact page, heading, table,
figure or link and observed announcement for every finding. Do not mark a
category passed based on a sample where the procedure calls for the whole file.

After a failure, update the Markdown source or PDF builder, rebuild, repeat the
relevant screen-reader tests on the new hashes, and rerun the structural and
independent veraPDF checks for every rebuilt file. Record fixes, new hashes and
results in the accessibility review. A successful sample is not a full audit.

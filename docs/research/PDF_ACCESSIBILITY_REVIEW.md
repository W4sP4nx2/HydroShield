# Thesis PDF accessibility review

Review date: 2026-11-30. The earlier PDF set was tested locally with independent
veraPDF Greenfield 1.30.4 using the PDF/UA-1 profile (`-f ua1`). An earlier
version failed link-annotation description checks; the builder now adds the
destination to each link's `/Contents` and the local verifier checks this.
Session 3, Session 4, Session 6 and the AI engineering architecture note were
rebuilt on 30 November. Their local tag,
language, heading, table-header, list, link-description and reading-order checks
passed, and every rendered page was visually inspected. Independent veraPDF and
human screen-reader checks for these new hashes remain pending.

| Paper | SHA-256 of tested PDF | Machine result | Passed checks |
| --- | --- | --- | ---: |
| Session 2 | `ccbc7ab15fb062dbf3192992a8c694cb882e58a10d1a4582ceb62262f3c5eb72` | PDF/UA-1 machine checks passed; zero failed rules/checks | 74,003 |
| Session 3 | `3bcf17852c136a45dc3c44657152f2372ecd36df1f0c8234809f3b1428766a05` | Local structural and visual checks passed; independent PDF/UA-1 rerun pending | Not yet rerun |
| Session 4 | `5a4887ca75150e74831cd9d4b5d39e3b9783b02118fda5fde98b01f0420bb832` | Local structural and visual checks passed; independent PDF/UA-1 rerun pending | Not yet rerun |
| Session 6 | `d5fd7bebe755be263f5d7f6c883af521236c24e2d0bcb77bb4269fe3fbf2d437` | Local structural and visual checks passed; independent PDF/UA-1 rerun pending | Not yet rerun |
| AI engineering and governed-agent architecture | `a0ac5279a3df95efc7edaec86505392f2d705bb26e3589be816da911d97165a6` | Local structural and three-page visual checks passed; independent PDF/UA-1 rerun pending | Not yet rerun |

For the current hashes, the local verifier compared tag-tree reading order against
source paragraphs and table cells, checked heading hierarchy, table headers,
lists, figure alternatives, long descriptions and links. All pages in the four
rebuilt papers were rendered to PNG and visually inspected for clipping,
overflow, broken tables and unreadable text. These checks are not an actual
screen-reader review. The retained independent machine-readable report applies
to the earlier hashes only and must not be attributed to the rebuilt papers.

A supplementary macOS Preview accessibility-tree inspection found that the
prior Session 2 PDF omitted a paragraph continuation at a page boundary, even
though it was present visually and in the PDF tag tree. We kept paragraphs
together when they fit, rebuilt the papers and confirmed that the omitted
passage appeared in Preview's accessibility tree for that earlier revised file.
The current papers have since been rebuilt with new research text and citations;
they have not been rechecked in Preview's accessibility tree.
The PDF structure check detects no cross-page paragraphs in the revised set;
it rejects the previous Session 2 file for this issue. This was a targeted reader
interface check, not an actual screen-reader review or a full inspection of all
four documents in Preview.

**Screen-reader review is pending.** The computer-use approval system denied
opening VoiceOver and provided no additional reason. A human review with
VoiceOver or another screen reader must still check document opening, heading
navigation, sequential reading, table header association, figure alternative
and long-description discovery, and link announcements for all four files.
This is not established by a tag-tree traversal or a PDF/UA machine pass.
[veraPDF states](https://docs.verapdf.org/validation/) that its PDF/UA validation
covers only machine-verifiable requirements.

The [screen-reader review handoff](SCREEN_READER_REVIEW.md) identifies the
current hashes, per-paper checks and a blank results table for the reviewer.

For a future rebuild, use `python docs/research/verify_papers.py` and an
independently installed validator, for example `verapdf -f ua1 --format json`
followed by the four PDF paths. Retain the report and hashes, and perform the
human screen-reader review before claiming complete accessibility.

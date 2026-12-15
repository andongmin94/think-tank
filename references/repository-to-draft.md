# Repository URL to one draft bundle

Use this procedure for a **new repository-to-draft request**, not every continuation or file-preparation task. Follow the evidence, preservation and human-review boundaries in [SKILL.md](../SKILL.md). The agent reads, selects and writes; the commands below operate on those materials.

## 1. Capture and read

Inspect the tracked tree and local instructions before choosing files. Read the README, relevant implementation, tests and any retained experiments. Work in a new directory outside the installed skill. Use absolute paths; replace example paths with actual files:

```sh
python /path/to/think-tank/scripts/research_workspace.py repository --url https://github.com/owner/repository --paths README.md path/to/implementation.py path/to/relevant_test.py --output-dir /work/repo-article/source-snapshot
```

Add `--ref BRANCH_OR_TAG_OR_FULL_COMMIT_SHA` when needed. Branches and tags are cloned without checkout; a full 40-character commit SHA is fetched directly and must match the resolved commit. The helper saves selected bytes under `sources/`, with the resolved commit and hashes in `repository.json`. Base the analysis on that revision. Capture success is not reading or execution evidence. Record access failures instead of inventing a snapshot.

## 2. Choose the contribution and venue

In one `venue-selection.md`, compare **three** of the supported venues/tracks listed in [SKILL.md](../SKILL.md). Record article type, reader, actual evidence fit, missing eligibility/results, current-guidance status and choice. Distinguish practitioner lessons, a software artifact and a research article with experiments. Keep poor or blocked candidates visible rather than pretending three are eligible. Recommend one with explicit conditions when evidence is insufficient. If the inspected contribution does not justify a fresh submission, record that decision.

Read current official author instructions and any applicable original template. Keep one `guidance.md` with source URLs, check date, article type, template version/hash/licence where applicable, required structure, length, citation/figure rules, declarations and output format. Mark partial or blocked access honestly. Samsung CSE8 and Signal Processing/Communication & Networks are topic scope, not an approved journal list. Do not add venues for this workflow.

## 3. Write and check

Before writing, record in `notes/research-checks.md` what [writing-quality.md](writing-quality.md) asks reviewers to find, so the first draft already has it:

- **Closest precedents:** the article's exact job and each mechanism it presents; for each, the closest prior answers from any ecosystem or older practice (operating-system package managers, configuration-management and cluster tools, migration and template-update tools, databases, standard algorithms), the source you read for each, and one sentence on what is new here and what is not.
- **Commit selection:** search terms and paths (include the repository's other languages: non-English commit titles do not match English searches), how many commits matched and how many you read in full, and the counterexamples you looked for (reverts, simplifications, weakened checks) with what you found.
- **Other tools:** every claim the article will make about another tool, library or service, with its current official documentation URL, the version it describes, the date you read it, and whether it agrees with the project's own notes. Save the page text you rely on and use it as the claim's source in the ledger; the project's notes are not a source for another tool's current behaviour.

Write one actual editable manuscript (`paper.md`, or authored LaTeX for MLOSS) and a bibliography of verified relevant records. Use the selected article structure and fair primary-literature comparisons. Record missing experiments or novelty evidence rather than inventing results. Missing author facts belong in the checklist; never fill JOSS YAML with fictitious identities to pass validation.

Reuse the existing claim ledger and its literal source witnesses. The [input contracts](researcher-convenience.md) define bibliography, reading-card and evidence records; [tools.md](tools.md) describes output options.

```sh
python /path/to/think-tank/scripts/import_references.py --input /work/repo-article/paper.bib --output-dir /work/repo-article/imported
python /path/to/think-tank/scripts/research_workspace.py evidence --root /work/repo-article --ledger /work/repo-article/claims.json --output-dir /work/repo-article/evidence
python /path/to/think-tank/scripts/editorial_checks.py check --manuscript /work/repo-article/paper.md --output-dir /work/repo-article/checks/editorial
python /path/to/think-tank/scripts/export_manuscript.py preflight --manuscript /work/repo-article/paper.md --venue SELECTED_ID
python /path/to/think-tank/scripts/export_manuscript.py export --manuscript /work/repo-article/paper.md --venue SELECTED_ID --output-dir /work/repo-article/exported
```

For [EMSE](emse.md), [JMLR MLOSS](jmlr-mloss.md), [SPE](spe.md), [SCP OSP](scico-osp.md), [JSS](jsys.md), [IST](ist.md), [ASE](ase.md) and [JStatSoft](jstatsoft.md), skip the two `export_manuscript.py` commands: prepare the DOCX or compile the official-style review PDF as described in the venue guide. Include that file in the bundle as `editable_docx` or `review_pdf`, alongside the evidence-bound `manuscript`. If it is unavailable, preserve the incomplete source. For the other three routes run the applicable export only when its prerequisites are available. For editable DOCX without Word, explicitly add `--docx-only`; this preserves conversion records while leaving native Word/PDF and page review pending. JOSS uses genuine YAML metadata, `paper.bib` and referenced local figures; it does not render the publisher PDF. Bibliography import preserves supplied BibTeX/RIS/CSL-JSON metadata; it neither verifies publications nor converts RIS to JOSS BibTeX. Keep failures visible and deliver the incomplete source when rendering or author facts are unavailable.

Then do the self-review in [writing-quality.md](writing-quality.md#self-review-before-export) and record it in `checks/self-review.md`: for each item, yes or no, and the manuscript sentence (or `notes/research-checks.md` entry) that settles it. Treat each `insight_*` suggestion from the editorial check as a self-review question. Fix every "no" the evidence can fix before freezing the draft for review; list the rest as missing evidence. The bundle stays incomplete without this record.

## 4. Review once and revise once

Freeze the checked draft and obtain one independent review as described in [research-and-review.md](research-and-review.md#one-independent-review). Then make the single post-review revision described there: fix every localized, evidence-supported finding, keep open what needs new evidence, record a change log, and rerun the deterministic checks on the revision. Do not review or rerate it again unless the user asks.

## 5. Bundle and stop

Create one `bundle-plan.json` for `submission_support.py bundle`. Allowlist only the manuscript source (`manuscript`), bibliography (`bibliography`), selection (`venue_selection`), existing `evidence/evidence.json` (`evidence`), guidance (`guidance`), the recorded self-review (`self_review`), needed figures and requested exports. Include a genuine MLOSS cover letter as `cover_letter` if supplied. Paths are relative to the source root; do not copy the entire repository or unrelated logs.

Set `article_type`, `draft_status` (`draft` or `incomplete`), `guidance_status` (`verified`, `partial` or `blocked`) and explicit `missing_evidence`. List every unresolved problem from your inspection of the exported pages (illegible figure, wrapped code, split table) in `page_findings`, one string each with its page number; they become open checklist items. Fix and re-export first when you can. Set `recommendation_status: not_recommended` if that is the agent’s conclusion; file preparation does not turn it into a publication recommendation. Leave unsupplied declarations/confirmations pending. For JSON evidence, the bundle compares the manuscript hash and the hashes of included witnesses and ledgers at their recorded paths. Select a renamed or externally sourced ledger as `claim_ledger` so its bytes can be matched to a selected report. Failed, stale or malformed results go in the checklist; the selected files are preserved. Unselected sources are not read. Use the evidence or impact command to inspect them after changes. Authored prose notes are manual records.

```sh
python /path/to/think-tank/scripts/submission_support.py bundle --root /work/repo-article --plan /work/repo-article/bundle-plan.json --output-dir /work/repo-article-bundle
```

The output directory must be new and outside the source root. Inspect the actual files, manifest and checklist. Report commands/exit codes and separate completed file preparation from unverified rendering, scientific evidence and human approval. Exit 0 means a bundle was written, not that its evidence passed or it is submission-ready. Formatting or declarations cannot clear a draft's research gaps. Deliver the actual bundle and stop.

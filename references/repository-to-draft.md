# Repository URL to one draft bundle

Use this procedure for a **new repository-to-draft request**, not every continuation or file-preparation task. Follow the evidence, preservation and human-review boundaries in [SKILL.md](../SKILL.md). The agent reads, selects and writes; the commands below operate on those materials.

Order: capture → precedents, evidence ceiling and venue → write and self-review → blind claim verification → one review → one revision (verified again) → export and pages → bundle.

## 1. Capture and read

Inspect the tracked tree and local instructions before choosing files. Read the README, relevant implementation, tests and any retained experiments. Work in a new directory outside the installed skill. Use absolute paths; replace example paths with actual files:

```sh
python /path/to/think-tank/scripts/research_workspace.py repository --url https://github.com/owner/repository --paths README.md path/to/implementation.py path/to/relevant_test.py --output-dir /work/repo-article/source-snapshot
python /path/to/think-tank/scripts/research_workspace.py history --url https://github.com/owner/repository --follow path/to/implementation.py --output-dir /work/repo-article/history
```

Add `--ref BRANCH_OR_TAG_OR_FULL_COMMIT_SHA` when needed (use the same ref for both). The snapshot saves the selected files at one commit under `sources/`, with hashes in `repository.json`; base code claims on that revision. The history helper clones the full history without checkout or hooks and writes `commits/<sha>.txt` (full message, parents, trailers, size excluding lockfiles and generated files), `log.txt`, `paths/*.txt` for each followed file (every commit with its line count) and `history.json` (counts, including co-author trailers repository-wide and per followed path). Bind history claims to those lines. Before making a claim about the whole project ("has no …"), capture every tracked file in a second folder with `--all` in place of `--paths`; for the code at an earlier commit, pass that full SHA as `--ref`. Capture success is not reading or execution evidence. Record access failures instead of inventing a snapshot.

## 2. Precedents, ceiling and venue

The closest precedent decides whether there is a contribution, so find it before choosing the venue. In `notes/research-checks.md` record:

- **Closest precedents:** the article's exact job and each mechanism it presents; for each, the closest prior answers from any ecosystem or older practice, the source you read and the date, and one sentence on what is new here and what is not.
- **Commit selection:** search terms and paths (in every language the history uses), how many commits matched and how many you read in full, and the counterexamples you looked for, with what you found.
- **Other tools:** every claim the article will make about another tool, with its current official documentation URL, the version and limits it states, the date you read it, and whether it agrees with the project's own notes. Save the page text you rely on.

Then, in one `venue-selection.md`:

- **Evidence ceiling.** Record whether the described behaviour is released; whether there are users, issues or downstream adopters; whether execution is authorized; whether a maintainer or author interview is available; the strongest precedent per mechanism and the delta in one sentence. State the expected ceiling plainly, for example "static reading, unreleased, modest delta over the closest precedent: expect `major_revision` on contribution and evidence however accurate the text". If the ceiling is low and execution or an interview could raise it, **ask the user once, now**, whether to authorize measurement ([measurement.md](measurement.md)) or an interview ([author-interview.md](author-interview.md)). If they decline, choose a narrower article the evidence supports, or record `not_recommended`.
- **Venue comparison.** Compare **three** of the supported venues/tracks listed in [SKILL.md](../SKILL.md): article type, reader, evidence fit, missing eligibility/results, current-guidance status and choice. Distinguish practitioner lessons, a software artifact and a research article with experiments. Keep poor or blocked candidates visible. Recommend one with explicit conditions when evidence is insufficient.

Read current official author instructions and any applicable original template. Keep one `guidance.md` with source URLs, check date, article type, template version/hash/licence where applicable, required structure, length, citation/figure rules, declarations and output format. Mark partial or blocked access honestly. Samsung CSE8 and Signal Processing/Communication & Networks are topic scope, not an approved journal list. Do not add venues for this workflow.

## 3. Write and self-review

Write one actual editable manuscript (`paper.md`, or authored LaTeX for MLOSS) and a bibliography of verified relevant records, following [writing-quality.md](writing-quality.md). Use the selected article structure and fair primary-literature comparisons. Record missing experiments or novelty evidence rather than inventing results. Missing author facts belong in the checklist; never fill JOSS YAML with fictitious identities to pass validation.

Keep one claim ledger with literal source witnesses (commit cards and saved documentation pages are sources too). The [input contracts](researcher-convenience.md) define bibliography, reading-card and evidence records.

```sh
python /path/to/think-tank/scripts/import_references.py --input /work/repo-article/paper.bib --output-dir /work/repo-article/imported
python /path/to/think-tank/scripts/research_workspace.py evidence --root /work/repo-article --ledger /work/repo-article/claims.json --output-dir /work/repo-article/evidence
python /path/to/think-tank/scripts/editorial_checks.py check --manuscript /work/repo-article/paper.md --output-dir /work/repo-article/checks/editorial
python /path/to/think-tank/scripts/export_manuscript.py preflight --manuscript /work/repo-article/paper.md --venue SELECTED_ID
```

The evidence report lists **factual sentences without a claim** (sentences that cite, name a tool, code, commit or number, or claim an order or a whole set, and that the ledger quotes do not cover): bind each, cut it, or record it under the ledger's `not_factual` with the reason it states nothing checkable. The reason starts with a fixed category ([list](researcher-convenience.md#link-manuscript-claims-to-actual-evidence)); a refused one stays open. Read the report's plain sentences once for facts the markers miss. Any left over keep the bundle `incomplete`. Treat each `insight_*` editorial suggestion as a self-review question. Then do the self-review in [writing-quality.md](writing-quality.md#self-review-before-verification) and record it in `checks/self-review.md`.

## 4. Verify claims blind, then freeze

Follow [claim-verification.md](claim-verification.md): list the checkable claims, have a fresh-context verifier re-derive each from the sources without the draft, and resolve every `partly`, `wrong` or `unverifiable` finding: cut it, or fix it and have the verifier recheck it. The author's own "fixed" or "kept" does not close a finding. Rerun the evidence check. Freeze the draft only after the last verifier has finished and its findings are closed.

## 5. Review once, revise once

Obtain one independent review of the frozen draft as described in [research-and-review.md](research-and-review.md#one-independent-review). Then make the single revision described there: fix every localized, evidence-supported finding, keep open what needs new evidence and record a change log. Send the revision's added or changed claims to the verifier ([step 4 of claim-verification.md](claim-verification.md#4-after-the-revision)), resolve its findings, and rerun the deterministic checks. A factual sentence edited after that goes through one more small pass ([stop rule](claim-verification.md#4-after-the-revision)). Do not review or rerate it again unless the user asks.

## 6. Export the revision and inspect its pages

Export once, for the delivered revision:

```sh
python /path/to/think-tank/scripts/export_manuscript.py export --manuscript /work/repo-article/paper.md --venue SELECTED_ID --output-dir /work/repo-article/exported
```

The reviewer needs the frozen draft and sources, not a native export; render the draft only when the review must judge layout. For [EMSE](emse.md), [JMLR MLOSS](jmlr-mloss.md), [SPE](spe.md), [SCP OSP](scico-osp.md), [JSS](jsys.md), [IST](ist.md), [ASE](ase.md) and [JStatSoft](jstatsoft.md), prepare the DOCX or compile the official-style review PDF as described in the venue guide instead, and include it as `editable_docx` or `review_pdf` alongside the evidence-bound `manuscript`. For editable DOCX without Word, add `--docx-only`; native Word/PDF and page review then stay pending. JOSS uses genuine YAML metadata, `paper.bib` and referenced local figures; it does not render the publisher PDF. Bibliography import preserves supplied metadata; it neither verifies publications nor converts RIS to JOSS BibTeX. Keep failures visible and deliver the incomplete source when rendering or author facts are unavailable.

Inspect every exported page ([how](tools.md#exact-file-verification)). Fix and re-export what you can; list the rest in `page_findings`.

## 7. Bundle and stop

Create one `bundle-plan.json` for `submission_support.py bundle`. Allowlist only the manuscript source (`manuscript`), bibliography (`bibliography`), selection (`venue_selection`), existing `evidence/evidence.json` (`evidence`), guidance (`guidance`), the recorded self-review (`self_review`), the verification records (`claim_verification`, one entry per file), the review with its change log (`review`), the research notes and measurement plan (`notes`), needed figures, the witness files (`evidence_witness`; third-party ones are recorded by hash, not copied) and requested exports. Include a genuine MLOSS cover letter as `cover_letter` if supplied. Set `repository` to the studied project's URL; without it, no captured code is copied. Paths are relative to the source root; do not copy the entire repository or unrelated logs. The checklist names the working files you did not select: read that line and add what is missing.

Set `article_type`, `draft_status` (`draft` or `incomplete`), `guidance_status` (`verified`, `partial` or `blocked`) and explicit `missing_evidence`. List every unresolved problem from your page inspection (illegible figure, wrapped code, split table) in `page_findings`, one string each with its page number; they become open checklist items. Verification findings neither cut nor rechecked, and factual sentences that match no verified claim, also become open items and keep the draft `incomplete`. Set `recommendation_status: not_recommended` if that is the agent's conclusion; file preparation does not turn it into a publication recommendation. Leave unsupplied declarations/confirmations pending. For JSON evidence, the bundle compares the manuscript hash and the hashes of included witnesses and ledgers at their recorded paths. Select a renamed or externally sourced ledger as `claim_ledger` so its bytes can be matched to a selected report. Failed, stale or malformed results go in the checklist; the selected files are preserved. Unselected sources are not read. Authored prose notes are manual records.

```sh
python /path/to/think-tank/scripts/submission_support.py bundle --root /work/repo-article --plan /work/repo-article/bundle-plan.json --output-dir /work/repo-article-bundle
```

The output directory must be new and outside the source root. Inspect the actual files, manifest and checklist. Report commands/exit codes and separate completed file preparation from unverified rendering, scientific evidence and human approval. Exit 0 means a bundle was written, not that its evidence passed or it is submission-ready. Formatting or declarations cannot clear a draft's research gaps. Deliver the actual bundle and stop.

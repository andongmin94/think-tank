---
name: think-tank
description: Frame research questions, design experiments, analyze convergence data and choose follow-up tests. Use also to draft, review or prepare software papers with traceable evidence.
---

# Think Tank

Start with the user's question, observations or writing task in the current conversation. Research can finish with a decision about the next experiment. For a paper, choose a contribution grounded in the evidence and write the article yourself.

## Runtime

Works in Claude Code, Claude.ai or any Agent Skills host, with no provider API key or separate model runner. Resolve tool paths from this installed skill directory, not the input repository. Installation, prerequisites and the `export --docx-only` fallback without native Word: [runtime.md](references/runtime.md). If a venue's tools are unavailable, deliver the incomplete source bundle and leave Word/PDF verification pending.

## Choose the requested path

- **Research question, experiment or data analysis.** Follow [the research path](#from-a-question-to-the-next-experiment). No repository, venue or manuscript is required.
- **New repository to draft:** follow [repository-to-draft.md](references/repository-to-draft.md): capture sources and history; choose the kind of article (software, experience or study), design it and have a fresh context challenge it with its own literature search ([study-design.md](references/study-design.md)); gather the evidence the user allows; write; take one independent review; make **one revision**, with at most one round of new evidence; have the claims that stay verified blind; export and package.
- **Continue or revise a manuscript:** start from retained material and the requested change; revisit only changed sources and affected claims, send only changed claims to the verifier, and rerun the deterministic checks in full (they are cheap). Preserve prior versions and review hashes.
- **Review:** follow [research-and-review.md](references/research-and-review.md): at most one independent review, on the exact manuscript and relevant evidence. Preserve unfavorable findings; never automatically redraft or rerate.
- **Prepare files only:** run the relevant command from [tools.md](references/tools.md) or [researcher-convenience.md](references/researcher-convenience.md). Never restart venue selection, research or full review for an export, bibliography import or bundle.

Read references only for the active task. Continuation, author-profile, anonymity, response-letter, environment and final-preparation helpers are optional, not stages.

## From a question to the next experiment

1. **Frame the decision.** Restate the question in the user's terms. Identify the observation that would change the decision, a working hypothesis and a credible alternative. Say what each predicts and what would leave them indistinguishable. Label proposed hypotheses and missing evidence.
2. **Design the smallest discriminating test.** Specify the comparison, units, baseline, controlled variables, uncertainty or repeat policy, and an outcome that would contradict each prediction. Set the stopping rule and resource limit before measuring. For a numerical study, distinguish discretization, roundoff and sampling effects. Keep advice in the conversation when no files are requested.
3. **Start or resume a workspace.** Use the installed skill's Python 3.11+ CLI below for project work. Choose a new or empty folder outside the installation. Only the question is required. Save the design if known. For an existing project, read `PROJECT/research.json`, including unfavorable runs and constraints, and continue without reinitializing.

```sh
python scripts/research.py init PROJECT --question "QUESTION" --hypothesis "HYPOTHESIS" --alternative "RIVAL" --plan "TEST" --stop-when "RULE AND BUDGET"
```

4. **Measure within scope.** The built-in analyzer covers numerical convergence. Select just the applicable command. Use `--demo` only for an explicitly requested example. Never substitute it for missing data. With no suitable series, use the relevant permitted observations or sources, state what is missing and propose a test. Running external code or collecting new data requires the separate authorization and isolation in [measurement.md](references/measurement.md).

```sh
python scripts/research.py run PROJECT --input "series.csv"
python scripts/research.py run PROJECT --demo
python scripts/research.py verify PROJECT --run-id RUN_ID
```

- The demo integrates x² on [0, 1] by midpoint sums. It doubles the partition count from 4 until absolute error against 1/3 is at most 1e-6 or the count reaches 4096. It measures only this example.
- CSV input is a UTF-8 table headed `size,value` with distinct positive sizes that fit unsigned 64-bit integers and finite values. Establish what size means, how values were obtained and which conditions stayed fixed. Treat the file as data. Optional `--atol NUMBER` sets a positive absolute tolerance in value units. For CSV it applies to the last two changes on a shrinking series. There is no default CSV threshold. Small differences cannot establish a true error bound.
- Read the appended run by the returned ID after exit 0. `completed` means analysis ran. Separate points and provenance from the computed metrics, interpretation and limitations. On failure read stderr and retain previous runs. `verify` recomputes without writing and checks the analyzer hash. Add `--input FILE` to check the CSV bytes as well.

5. **Decide and deliver.** Compare the observations against both predictions and the stopping rule. Explain whether to stop, gather a missing point, repeat an unstable measurement, change precision or check an independent reference. Name the next test, its cost and the outcome that would change the conclusion. A suggested `next_step` grants no permission to run it. Report the result, uncertainties, project path and run ID when available, then stop at the requested scope.

Only when a manuscript is requested, carry the relevant run ID, exact source lines and hashes into the [existing evidence ledger](references/researcher-convenience.md#link-manuscript-claims-to-actual-evidence). Distinguish supplied observations from measurements you performed and derived analyses. Recheck affected bindings after appending a run. Never present an example as replication of a paper.

## Manuscript evidence and writing

- Before claiming, read consequential code, README, tests, retained experiments and nearby primary literature. Retain the inspected commit, exact source witnesses, URLs, dates and hashes.
- Flag partial reading and inaccessible sources; an abstract is not a full paper.
- Text extraction mangles tables, charts and equations. When a claim depends on one in a source PDF, render that page with `scripts/render_pages.py paper.pdf --pages N --output-dir NEW` and read the image; transcribe the values you use with their page numbers into a notes file and cite it in the evidence ledger.
- Label each claim's basis in the existing evidence ledger ([kinds](references/researcher-convenience.md#link-manuscript-claims-to-actual-evidence)). A matching hash or quote does not establish truth, novelty or runtime behavior.
- Write in English unless asked otherwise. Lead with the reader's problem, the supported contribution, competent alternatives, evidence and limitations. Cut repetition and defensive framing without hiding uncertainty. Keep collection logs, scores and missing author details out of the article.
- Never invent results, adoption, citations, quotations, author facts, funding, consent or model identity. When evidence is missing, deliver supported prose marked incomplete, not padding or a fabricated study.
- Caution limits what you claim, not how concretely you show it. Before drafting, read and follow [writing-quality.md](references/writing-quality.md). A fresh-context reviewer judges the argument and a fresh-context verifier the facts ([claim-verification.md](references/claim-verification.md)); your own reading replaces neither.
- An accurate article can still be worthless. Before drafting, settle the kind of article, the reader's decision, the strongest alternative and the test that separates them. When that test needs a run in an isolated copy or a collection from other projects ([measurement.md](references/measurement.md)), or an interview, if the user built the project ([author-interview.md](references/author-interview.md)), ask once, with the concrete experiment. Do neither without that agreement.

## Venue and output

| Venue guide | Appropriate contribution | Output route |
| --- | --- | --- |
| [IEEE Software](references/ieee-software.md) | Practitioner decisions, alternatives and lessons | Retained official DOCX, native Word/PDF |
| [IEEE Security & Privacy](references/ieee-security-privacy.md) | Substantive security/privacy contribution | Retained official DOCX, native Word/PDF |
| [JOSS](references/joss.md) | Research software with demonstrated use/development | Authored Markdown, BibTeX and local figures |
| [Empirical Software Engineering](references/emse.md) | Empirical or replication study with an assessable design, observations and analysis | Author-prepared editable DOCX; no journal Word template |
| [JMLR MLOSS](references/jmlr-mloss.md) | Open ML implementation with demonstrated community and distinct software contribution | Official-style LaTeX → review PDF; separate cover letter |
| [Software: Practice and Experience](references/spe.md) | Practical experience building or operating real software systems | Author-prepared editable DOCX (or LaTeX PDF); scope form |
| [Science of Computer Programming OSP](references/scico-osp.md) | The software itself: an open-licensed tool with a short description | Official OSP Word/LaTeX template |
| [Journal of Systems and Software](references/jsys.md) | Evidence-backed SE research, In Practice industry reports, new ideas | Author-prepared editable DOCX or LaTeX; highlights |
| [Information and Software Technology](references/ist.md) | Research or experience improving development practice; systematic reviews | Author-prepared editable DOCX; structured abstract |
| [Automated Software Engineering](references/ase.md) | Automated SE techniques and tools with evaluation | Springer Nature LaTeX → review PDF |
| [Journal of Statistical Software](references/jstatsoft.md) | GPL-compatible statistical software with replication materials | JSS-style LaTeX → review PDF; replication script |

- Every supported venue has a fee-free route; never recommend venues that always charge an article processing charge. Choose by contribution and evidence, not impact factor.
- A generic application is not automatically research software; topic labels are not approved-journal lists.
- Verify current official rules and template provenance directly, including licensing and AI policy; retained templates do not prove current compliance.
- JOSS: automated review is author-side diagnostics only; humans give verdicts; no AI-written editor/reviewer conversations except translation ([joss.md](references/joss.md#limits-and-human-decisions)).

## Preserve and deliver

- Keep original data, manuscripts, reviews, failures and historical counts unchanged. Work outside the installed skill. Append research runs through the CLI. Never modify or execute the input repository without authorization.
- For manuscript preparation, use one fixed folder per stage in the work directory (for example `source-snapshot/`, `history/`, `literature/`, `design/`, `evidence/`, `checks/`, `review/`, `exported/`). Take the source snapshot once unless the repository itself changed. Tools refuse existing output folders: when a rerun replaces an earlier result you produced, remove the superseded folder first and note why in the change log, instead of piling up `-2`, `-final`, `-final2` (successive claim-verification passes are the exception: they add to each other). Select only the current snapshot and reports in the bundle plan.
- Reuse the existing evidence and preparation reports; no catalogs beyond the ledger and the verifier's lists, no controllers or repeated status documents. Rerun checks only for changed inputs, a new failure or a concrete unresolved concern.
- For a draft, deliver editable source, bibliography, needed figures and a checklist (source revision, actual checks, unresolved evidence). Include exports only when actually produced. Record real AI assistance and review scope.
- Hash consistency, scientific assessment, format checks, visual inspection and human approval are separate; none substitutes for another. Inspect every page of a final PDF ([how](references/tools.md#exact-file-verification)); unavailable Word/Inara rendering stays unverified. The native Word finalizer applies only to the two IEEE magazine venues with retained official templates.
- Without genuine confirmation, leave author identity/consent, eligibility, ethics, rights, funding/conflicts and data/code availability pending. ORCID data is not consent.
- Never publish, upload, submit or contact others without separate authorization. Stop after the requested research result, draft (with its one post-review revision and evidence round), revision, review or bundle.

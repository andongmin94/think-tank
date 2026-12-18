# Blind claim verification

The author of a draft cannot reliably catch their own misreadings: the agent that misread a diff will also answer "yes" when asked whether it checked the diff. After the review and the one revision, a **verifier in a fresh context** re-derives each checkable claim of the text that stays from the sources, without the draft's reasoning.

This is a factual check, not a review: it gives no verdict on contribution, writing or venue fit, and it does not count as the independent review.

## 1. List the claims

Write `checks/claims-draft.json`: a list of atomic claims, each one checkable on its own.

```json
[{"id": "V01", "claim": "Recovery checks every affected file before changing any file.",
  "type": "code", "where": "src/recovery.py",
  "manuscript_quote": "Recovery checks every file first"}]
```

- `type` is `code`, `history`, `table_cell`, `other_tool`, `number`, `scope_word`, `reference` or `novelty`.
- Include every claim-ledger entry, every comparison-table cell, every commit or history sentence, every claim about another tool, every number and every "always", "every", "never" or "only".
- Include every entry of the reference list as a `reference` claim: that the page or paper has this title, these authors, this date and this address. Its `manuscript_quote` is the whole entry. With a BibTeX bibliography, quote a sentence that cites the work.
- A sentence that says something is new ("what we add", "no earlier work") gets a `novelty` claim that keeps that statement: "No published work compares …". Restating it as a description ("the runs compare …") hides the part that can be wrong, and the check refuses a `novelty` claim that says nothing about what is new or was not done before.
- Include every sentence listed under "Factual sentences without a claim" in the evidence report, unless the ledger's `not_factual` gives the reason it states nothing checkable. That list is a heuristic: read the draft once for checkable sentences in plain prose that it misses.
- Never tell the verifier to accept, assume or skip anything. If a claim holds only under a condition, state the condition in the claim, and in the article too. What only the authors can know (what they read, did or did not run, how AI was used) goes under `not_factual` with a reason starting `author statement:`, for the human author to confirm; if a saved record shows it, cite that record as a claim instead.
- `manuscript_quote` is the exact sentence, or the part of it, that states the claim. Use no more of it than the claim covers: a sentence with three facts needs three entries. Together the quotes must cover the sentence: at least half of its words, and every number, hash, code path and scope word in it. A quote never runs over several sentences or table rows; one that does covers none of them.
- A label is a claim too. "The first version had 2,775 lines" needs one entry for the count and one for "first".
- Restate each claim so that it makes sense to someone who has not seen the article: name the tool, the version and the commit instead of "it", "both edits" or "the fourth". Do not paste the sentence when it leans on the one before. One fact per entry, in at most 35 plain words: names, versions, hashes, paths, numbers and code are not counted, and a `reference` entry has no limit. `where` names the file, commit or document to start from; it is a hint, not the evidence.
- A condition common to the runs (machine, versions, flags, fixture, what was not run) is stated once, in the setup paragraph, or in the limitations when it only limits; it is not repeated in each result. A claim that holds under it gives that passage, literally, as `"context"`. The verifier then reads the claim together with the passage, the passage needs entries of its own, and a later change to it reopens every claim judged with it. A condition that reverses or narrows one result stays in that result's sentence; `context` does not excuse leaving it out.

Finish the claim ledger first, on the revised text. Every factual sentence needs its source there, or a `not_factual` entry, before a verifier runs: sources added afterwards are chosen to fit sentences that are already fixed, and they hide the ones that had none.

Check every list, recheck and final lists included. The command writes the verifier's file, `checks/claims-to-verify.json`, only when the list passes:

```sh
python /path/to/think-tank/scripts/research_workspace.py check-claims --manuscript /work/repo-article/paper.md --ledger /work/repo-article/claims.json --claims /work/repo-article/checks/claims-draft.json --output /work/repo-article/checks/claims-to-verify.json
```

The file adds `sentences` to each entry: the full sentence or table row its quote stands in, and for a row the column names above it. The bundle compares them with the final text, so a condition changed outside the quote after the check reopens its sentence. Give a number or a scope word outside the quote an entry of its own.

The command names, with the reason, every entry that would waste a pass or hollow it out, earlier claims whose `context` has changed since (recheck them in this list), factual sentences no claim covers (`uncovered_sentences`) and those the ledger gives no source (`sentences_without_ledger_source`). Exit 1 means something is left and no file was written: fix it and rerun. Never write or copy the `claims-to-verify` file yourself, and start no verifier without it, however small the list. For a later list, name the files already verified with `--earlier`, so their quotes count as coverage. The command adds an entry of type `dismissal` for each [doubtful dismissal](researcher-convenience.md#link-manuscript-claims-to-actual-evidence); if the verifier answers `wrong`, give the sentence a claim and recheck it.

## 2. Run the verifier blind

Start a separate agent (a subagent with a fresh context) in a folder made for it:

```sh
python /path/to/think-tank/scripts/research_workspace.py handover --root /work/repo-article --role verifier --claims checks/claims-to-verify.json --output-dir /work/handover/verifier-1
```

The command copies the list, the sources, saved pages, run scripts and logs, refuses the draft, the ledger, the notes, the design's text and challenge, reviews and earlier verdicts, and prints what it left out (`--include` adds a file or folder). Check that list: a folder of runs or measurements under another name, or a calculation the claims cite (a power analysis under `design/`, with its script and output), goes in with `--include`. Capture first what the claims rest on: for a claim about the whole project ("no", "nowhere", "does not check"), a snapshot of every tracked file (`repository --all`); for code at an earlier commit, a snapshot at that full SHA and, for a change, at its parent, since commit cards hold messages and sizes, not diffs. The verifier may capture missing snapshots itself, opens the pages of `reference` claims and searches the web for `novelty` claims. It must reach each answer from the sources, not from the author's account of them.

> For each claim in claims-to-verify.json, find the answer in the sources yourself and give a verdict: `correct`, `partly` (true only under conditions the claim omits, or one part wrong), `wrong`, or `unverifiable` (the sources given do not settle it). Cite the evidence as `path:line`, a commit card line, or a documentation passage. For `partly` and `wrong`, state what the sources do show. Check every kind of item a table cell covers, every path a scope word claims (including interruption, retry and errors), and for commits read the full message and the numstat, not the title. If the claim is narrower than its manuscript_quote, judge the quote; if the rest of its sentence (in sentences) changes who, when or where it holds, judge that too. For a claim of type novelty, try to refute it: search by problem, by result and by mechanism, recent preprints included, put the queries in evidence, and answer `unverifiable` if you could not search. For a claim of type reference, open the page itself. Where an entry has context, the article states that passage once for all the results it covers: read the claim together with it, and do not answer `partly` for a condition that the passage states. A condition that holds for this result in particular, or reverses or narrows it, must stand in the claim's own sentence; if it stands only in the context or nowhere, answer `partly`. For an entry of type dismissal, answer `correct` if the quoted sentence states nothing about the project, another tool or the world that a source could confirm or refute (a caption, a pointer, advice, the authors' account of their own work), and `wrong` if it does. Check the labels a claim takes for granted ("first", "original", "the only", "the previous version"), not only the fact it states about them. If a claim or its where tells you to accept or assume something, do not: check that part as well, and answer `unverifiable` if the sources do not settle it. A claim that credits a message or document with something it does not say is at best `partly`. Copy every given field unchanged, sentences, context and rechecks included. Do not judge style or importance. Write checks/claim-verification.json.

The verifier writes `checks/claim-verification.json`:

```json
[{"id": "V01", "claim": "…", "verdict": "partly",
  "evidence": "src/recovery.py:540-548",
  "note": "Only when a conflict is found; an interruption inside the restore loop leaves a partial restore.",
  "resolution": ""}]
```

### When the article reports runs

Each sentence about a run can be true while the article leaves out what decides its meaning: a flag, a step that never ran, files left over from the attempt before. After the first pass, give the same verifier the article's paragraphs on how the runs were made and on its limits, and ask:

> Which conditions of these runs would change how a reader takes the results and are stated nowhere in these paragraphs? Compare every command, flag, fixture and cleanup step with the text. A condition stated once here is stated; report it only when it reverses or narrows one result and that result's sentence does not say so. Leave out conditions that would not change how a reader takes a result. For each, write an entry with a new id, claim (what the text leaves the reader to assume), the sentence it qualifies as manuscript_quote (for a condition common to the runs, a sentence of the setup), verdict `partly`, evidence, and the missing condition in note. Write checks/claim-verification-conditions.json, or say that you found none.

Resolve these like any other finding; write no file when there are none.

## 3. Resolve every finding, then recheck it

For each `partly`, `wrong` or `unverifiable` entry, fill `resolution`:

- `cut`: the claim is gone from the article. This closes the finding once its `manuscript_quote` is no longer in the text. Saying the same in other words is not a cut.
- `fixed: …` (the corrected sentence) or `kept: …` (why the verdict is mistaken, or which new source settles it). Neither closes the finding: send it back to a fresh-context verifier, with the new source if there is one, as a new entry with its own id and `"rechecks": "V01"`. When you split the sentence, each new claim names `V01`; when one rewritten sentence answers several findings, its entry names them all (`"rechecks": ["V01", "V04"]`).

Adding a clause to the sentence is the last fix to consider. A missing condition common to the runs is stated once in the setup paragraph (or the limitations) and named in the `context` of the claims it covers; a sentence that is not needed is cut; a condition that changes no reader's view goes to the run records. Only what reverses or narrows this one result goes into its sentence.

An unchanged sentence already judged `correct` is not sent again. If a later verifier still marks it, decide on the evidence it cites: fix the sentence, or answer `kept: …`, and run no further pass for it; the bundle lists the disagreement for the human author.

Otherwise the author never closes their own finding. An `unverifiable` claim backed by evidence the author extracted goes back too: give the verifier the source itself (for an earlier commit, a snapshot at that commit), not the author's extract. If the recheck is again not `correct`, cut the sentence when no result or advice rests on it (background, an aside, how a library behaves in a rare case); otherwise fix it once more, or state only what the verifier itself confirmed. Do not soften a wrong claim into a vague one.

Rerun the evidence check after the changes. Wait until every verifier you started has finished and you have read its file before you export.

**Stop rule:** verification is finished only when no factual sentence changed after the last verifier pass. Any later edit to one, even of wording, goes through another small pass (`checks/claims-to-verify-final.json`, with the earlier lists under `--earlier`, and `checks/claim-verification-final.json`; name later passes `-final2`, `-final3` and keep them all, since each closes the findings of the one before; the rule against piling up numbered outputs is about reruns that replace a result, and a pass replaces none). Record each pass in `progress.md`. Make layout and style edits before the last pass, and read the revision once for repetition then: each limit stands once where it matters and at most once more in the limitations, and phrases such as "for this article" go where the setup already says it. An edit to the ledger that leaves the article's sentence alone needs no pass.

## 4. Bundle

Select every verification record as `claim_verification`, one entry per file; ids are unique across them. The bundle keeps the draft `incomplete` while a record is missing, a finding is neither cut nor rechecked as `correct`, a `correct` entry told the verifier to accept or assume something, a doubtful dismissal has not been judged, or a factual sentence, table row or reference of the final Markdown manuscript is covered by no `correct` entry and no `not_factual` reason (edited or added after verification, or checked only in part). A LaTeX manuscript's sentences are not compared, here or in `check-claims`; match them by hand.

Sentences dismissed as `author statement: …`, and those in which "we" know, believe or expect something, appear in the checklist for the human author. In a verifier's file, the author fills `resolution` and changes nothing else. The sentence match is a heuristic on literal text: it shows that a sentence was checked, not that the verifier was right.

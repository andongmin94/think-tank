# Blind claim verification

The author of a draft cannot reliably catch their own misreadings: the agent that misread a diff will also answer "yes" when asked whether it checked the diff. Before the draft is frozen for review, a **verifier in a fresh context** re-derives each checkable claim from the sources, without the draft's reasoning. After the one revision, it checks the changed sentences again.

This is a factual check, not a review: it gives no verdict on contribution, writing or venue fit, and it does not count as the independent review.

## 1. List the claims

Write `checks/claims-to-verify.json`: a list of atomic claims, each one checkable on its own.

```json
[{"id": "V01", "claim": "Recovery checks every affected file before changing any file.",
  "type": "code", "where": "src/journal.ts",
  "manuscript_quote": "Recovery checks every file first"}]
```

- `type` is `code`, `history`, `table_cell`, `other_tool`, `number` or `scope_word`.
- Include every claim-ledger entry, every comparison-table cell, every commit or history sentence, every claim about another tool, every number and every "always", "every", "never" or "only".
- Include every sentence listed under "Factual sentences without a claim" in the evidence report, unless the ledger's `not_factual` gives the reason it states nothing checkable.
- `manuscript_quote` is the exact sentence, or the part of it, that states the claim. Use no more of it than the claim covers: a sentence with three facts needs three entries.
- Restate each claim plainly, one fact per entry. `where` names the file, commit or document to start from; it is a hint, not the evidence.

## 2. Run the verifier blind

Start a separate agent (a subagent with a fresh context) and give it only:

- `checks/claims-to-verify.json`;
- the source snapshot, the history folder and the saved documentation pages; when any claim is about the whole project ("no", "nowhere", "does not check"), a snapshot of every tracked file (`research_workspace.py repository --all`);
- for a claim about code at an earlier commit, a snapshot at that full commit SHA and, for a change, at its parent. Commit cards hold messages and sizes, not diffs. The verifier may capture missing snapshots itself with the same command;
- the prompt below.

Withhold the draft, the claim ledger, the research notes, the self-review and any review. The verifier must reach each answer from the sources, not from the author's account of them.

> For each claim in claims-to-verify.json, find the answer in the sources yourself and give a verdict: `correct`, `partly` (true only under conditions the claim omits, or one part wrong), `wrong`, or `unverifiable` (the sources given do not settle it). Cite the evidence as `path:line`, a commit card line, or a documentation passage. For `partly` and `wrong`, state what the sources do show. Check every kind of item a table cell covers, every path a scope word claims (including interruption, retry and errors), and for commits read the full message and the numstat, not the title. If the claim is narrower than its manuscript_quote, judge the quote. A claim that credits a message or document with something it does not say is at best `partly`. Copy id, claim, manuscript_quote and rechecks unchanged. Do not judge style or importance. Write checks/claim-verification.json.

The verifier writes `checks/claim-verification.json`:

```json
[{"id": "V01", "claim": "…", "verdict": "partly",
  "evidence": "src/journal.ts:540-548",
  "note": "Only when a conflict is found; an interruption inside the restore loop leaves a partial restore.",
  "resolution": ""}]
```

## 3. Resolve every finding, then recheck it

For each `partly`, `wrong` or `unverifiable` entry, fill `resolution`:

- `cut`: the claim is gone from the draft. This closes the finding.
- `fixed: …` (the corrected sentence) or `kept: …` (why the verdict is mistaken, or which new source settles it). Neither closes the finding: send it back to a fresh-context verifier, with the new source if there is one, as a new entry with its own id and `"rechecks": "V01"`.

The author never closes their own finding. An `unverifiable` claim backed by evidence the author extracted goes back too: give the verifier the source itself (for an earlier commit, a snapshot at that commit), not the author's extract. If the recheck is again not `correct`, fix it once more or cut it. Do not soften a wrong claim into a vague one.

Rerun the evidence check after the changes. Then freeze the draft for the independent review ([research-and-review.md](research-and-review.md#one-independent-review)).

## 4. After the revision

The independent review sees the frozen draft; the delivered article is the revision. Give the verifier the claims the revision added or changed, in a new `checks/claims-to-verify-revision.json`, and record its answers in `checks/claim-verification-revision.json`. Resolve and recheck them as in step 3. This is a factual recheck of changed sentences, not a second review.

**Stop rule:** verification is finished only when no factual sentence changed after the last verifier pass. Any later edit to one, even of wording, goes through another small pass (`checks/claim-verification-final.json`). Make layout and style edits before the last pass.

## 5. Bundle

Select every verification record as `claim_verification`, one entry per file; ids are unique across them. The bundle keeps the draft `incomplete` and lists as open items:

- a missing verification record;
- every finding that was neither cut nor rechecked as `correct`;
- every factual sentence of the final Markdown manuscript that matches no `manuscript_quote` of a `correct` entry and is not listed under the ledger's `not_factual`: it was edited or added after verification, or never verified.

The sentence match is a heuristic on literal text. It shows that a sentence was checked, not that the verifier was right.

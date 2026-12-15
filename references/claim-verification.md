# Blind claim verification

The author of a draft cannot reliably catch their own misreadings: the agent that misread a diff will also answer "yes" when asked whether it checked the diff. Before the draft is frozen for review, a **verifier in a fresh context** re-derives each checkable claim from the sources, without the draft's reasoning. After the one revision, it checks the changed sentences again.

This is a factual check, not a review: it gives no verdict on contribution, writing or venue fit, and it does not count as the independent review.

## 1. List the claims

Write `checks/claims-to-verify.json`: a list of atomic claims, each one checkable on its own.

```json
[{"id": "V01", "claim": "Recovery checks every affected file before changing any file.",
  "type": "code", "where": "src/journal.ts"}]
```

- `type` is `code`, `history`, `table_cell`, `other_tool`, `number` or `scope_word`.
- Include every claim-ledger entry, every comparison-table cell, every commit or history sentence, every claim about another tool, every number and every "always", "every", "never" or "only".
- Include every sentence listed under "Factual sentences without a claim" in the evidence report.
- Restate each claim plainly, one fact per entry. `where` names the file, commit or document to start from; it is a hint, not the evidence.

## 2. Run the verifier blind

Start a separate agent (a subagent with a fresh context) and give it only:

- `checks/claims-to-verify.json`;
- the source snapshot, the history folder and the saved documentation pages;
- the prompt below.

Withhold the draft, the claim ledger, the research notes, the self-review and any review. The verifier must reach each answer from the sources, not from the author's account of them.

> For each claim in claims-to-verify.json, find the answer in the sources yourself and give a verdict: `correct`, `partly` (true only under conditions the claim omits, or one part wrong), `wrong`, or `unverifiable` (the sources given do not settle it). Cite the evidence as `path:line`, a commit card line, or a documentation passage. For `partly` and `wrong`, state what the sources do show. Check every kind of item a table cell covers, every path a scope word claims (including interruption, retry and errors), and for commits read the full message and the numstat, not the title. Do not judge style or importance. Write checks/claim-verification.json.

The verifier writes `checks/claim-verification.json`:

```json
[{"id": "V01", "claim": "…", "verdict": "partly",
  "evidence": "src/journal.ts:540-548",
  "note": "Only when a conflict is found; an interruption inside the restore loop leaves a partial restore.",
  "resolution": ""}]
```

## 3. Resolve every finding

For each `partly`, `wrong` or `unverifiable` entry, change the draft and fill `resolution` with what you did: `fixed: …` (the corrected sentence), `cut` or `kept: …` (why the verifier is mistaken, with the evidence). Do not soften a wrong claim into a vague one. Rerun the evidence check after the changes. Then freeze the draft for the independent review ([research-and-review.md](research-and-review.md#one-independent-review)).

## 4. After the revision

The independent review sees the frozen draft; the delivered article is the revision. Give the verifier the claims the revision added or changed, in a new `checks/claims-to-verify-revision.json`, and record its answers and your resolutions in `checks/claim-verification-revision.json`. This is a factual recheck of changed sentences, not a second review.

## 5. Bundle

Select `checks/claim-verification.json` as `claim_verification` (and the revision file as a second `claim_verification`). The bundle lists every entry whose verdict is not `correct` and whose `resolution` is empty as an open checklist item, and keeps the draft `incomplete` without a verification record.

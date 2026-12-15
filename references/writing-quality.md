# Writing an article worth reading

Accuracy is necessary but not sufficient. A draft that only avoids unsupported claims reads as a cautious summary; reviewers reject those too. Use the evidence you retained to make the article specific, concrete and memorable. Caution limits what you claim, not how vividly you show what is supported.

## Make every main point concrete

- Back each main claim with a concrete, verified artefact the reader can see: a short code excerpt (5–15 lines, trimmed with `…`), a data structure, a command and its output, a configuration diff, a number, or a commit. Cite its exact file and line or commit.
- Include **at least one figure or excerpt** that shows the central mechanism (an architecture or sequence diagram, a state machine, or the key code path). Draw diagrams from the inspected code, not from intuition, as SVG with explicit `width` and `height`, and render them with `scripts/render_figure.py figure.svg figure.png` (uses an installed Chrome or Edge). Keep text in figures short and at least 8 pt as printed: `render_figure.py` reports the printed size and warns. A 1400 px-wide drawing printed across the page needs text of at least 22 px. Count each figure against the venue's visual allowance.
- Prefer one worked example followed end to end (an input, what the system does, the result) over several abstract descriptions.

## Mine the history, carefully

- Read the commit log, changelog, issues and design documents for **decisions that changed**: reverts, rewrites, removed features, fixes after incidents, abandoned approaches. Why something was undone is often the most useful lesson for practitioners.
- Tell that story only from what the records show. Verify order from the commit graph (`git log --topo-order`, merge parents, tags), not commit timestamps alone, which can be rewritten. Quote commit titles exactly; mark translations as translations. For every message not in English that you read in full or cite, not only the ones you quote, keep the original and a literal translation side by side in the notes, list everything the diff changes (a commit often does more than its title says), translate technical terms literally ("unscoped" is "without a version range" or "without a parent" only if the diff shows which), and check the meaning against the diff before building a claim on it.
- Before calling a commit a rule change, read its whole message and diff. A refactor whose message says behaviour is unchanged is not a change of rule; find the commit that actually introduced the rule, or narrow the claim.
- Say how you chose the commits and files you discuss (search terms, paths, what counted as a rule change), and look for counterexamples too: reverts, simplifications and commits that weakened the rule.
- Call something a failure, incident or bug only when a record shows it happening: an issue, a failing test, a revert or fix message that names the symptom. A weakness you infer from old code is your reading: write "by our reading, the earlier code could …", label the claim `derived`, and do not put it in a title or the abstract as a recorded failure.
- Before writing "the first version", "originally" or "introduced in", list the file's whole history (`git log --follow --format='%h %ad %s' -- PATH`) and start from its first commit. Before writing that something "now" behaves differently, check that the earlier version really behaved otherwise.
- Do not supply motives, user reactions or timelines the records do not state. Write "the commit message says" or "the change removed", not "the team realised".
- A commit whose message says behaviour is unchanged (refactor, cleanup, formatting) is not the cause of a behaviour you describe, even if it touches the same code. Find the commit whose diff changed the behaviour, or say that the history does not show when it changed.
- Measure every number you attribute to a commit (lines, files, counts) with a command at that commit and its parent, and keep the command and output in the notes. Attribute a change only to the commits between the two measured states, including formatting commits.
- When a commit's size illustrates a design change, exclude lockfiles, generated and vendored files (`git diff --stat -- . ':!package-lock.json'` and similar), and report net rather than gross line changes, or label which one you use.

## Compare real alternatives

- Start from the **job**, not the product category: list the closest prior answers to the article's exact question, including tools from other ecosystems and older practice (package managers, template-update tools, migration tooling, standard algorithms). Reviewers reject comparisons that omit the strongest precedent.
- Search per **mechanism** as well as for the whole tool. For each mechanism the article presents (for example "record what was written and refuse to undo edited values"), ask who else solves that sub-problem: operating-system package managers (dpkg conffiles, RPM `.rpmnew`), configuration management and cluster tools (Kubernetes server-side apply field ownership, Ansible, Puppet), infrastructure-as-code state, database migrations and recovery, version control. Read the closest one or two and note them in `notes/research-checks.md`.
- For each main decision, name its closest precedent and state in one sentence what is new here and what is not.
- Name two or three alternatives practitioners actually use for the same problem (competing tools, frameworks, built-in features or manual practice). Compare them on the same few criteria in one table or paragraph: what each costs, what it guarantees, when it is the better choice.
- Every cell of a comparison table is a claim. Bind each non-trivial cell in the claim ledger to the exact code lines or documentation passage, and check it for every kind of item the row covers (files, scripts and settings may behave differently). A cell that needs two cases gets both, or a footnote.
- Say when the described approach is the wrong choice. A counterexample makes the recommendation credible.
- A table of documentation-only cells ("not described") is weak. When execution is authorized, run at least one alternative on the same input as described in [measurement.md](measurement.md); otherwise say plainly that the comparison is from documentation.

## Write lessons that could only come from this work

- For each lesson or actionable insight, ask: could this sentence be pasted unchanged into an article about a different project? If yes, rewrite it until it names the concrete condition, mechanism or trade-off this work revealed.
- A good lesson has three parts: the situation, the decision and the observed consequence or cost.
- Give each actionable insight **one** action. If a bullet joins several imperatives, keep the one the evidence supports best and move the rest into the body. Mark advice the case did not show working in the bullet itself, for example "(our recommendation; not tested here)"; a general limitation elsewhere does not count.

## Disclose what a reviewer will check

- Check every claim about another tool, library or service against its **current** official documentation, not only the project's own notes, README or comments, and bind it in the claim ledger to the saved documentation page, not to the project's notes. Copy the documentation's own limits (nesting depth, which dependencies, which versions) and check the case against them before writing that a tool supports or lacks something. When they disagree, say so and give the version each describes ("the project's notes, written for Bun 1.3.14, say …; current Bun documentation describes …").
- Copy each reference's title, authors and date from the page itself, not from memory or a search snippet; reviewers check titles.

- Read commit trailers (`Co-Authored-By:`) and bot authors across the whole repository and across every file the article discusses (`git log --format='%h %(trailers:key=Co-Authored-By)' -- PATH …`), and report both counts. If the studied code was written with an AI assistant, name it; if it is the same model family that drafts the article, say so, because the article then partly evaluates that model's own work.
- Check whether the described behaviour is released: compare the code you read with the latest published version and the changelog's "Unreleased" section, and say which one the article describes.

## Claim no more than every path supports

- Words like "always", "never", "every", "nothing", "either … or" and "guarantees" claim every path. Check interruption in the middle of the operation, retries, errors and concurrent use; narrow the sentence to the conditions the code covers ("when the check finds a conflict, recovery changes nothing").
- Attach each example to the point it actually shows. If an incident was caused by something the described mechanism neither prevents nor detects, say that, and do not present it as a test of that mechanism.

## Shape

- Open with a concrete scene of the reader's problem (a failure, a constraint, a surprising cost), then state the contribution in one sentence.
- Give each section one point. Cut sidebars and lists that repeat the body.
- Keep limitations specific and near the claims they qualify, not only in a final section.

## Self-review before export

Read the draft once as a reviewer, before the independent review, and record each answer with the sentence that settles it in `checks/self-review.md` ([how](repository-to-draft.md#3-write-and-check)). Check:

1. Does each main section contain at least one concrete artefact with a precise source?
2. Is there a figure or excerpt that shows the mechanism?
3. Does the article use at least one verified change or failure from the project's history?
4. Are the closest precedents for the same job compared on the same criteria, including when not to use this approach, and is what is new stated against them?
5. Does every lesson pass the "different project" test?
6. Is every motive, causal story and date supported by a record, every quotation exact, and every "rule change" commit read in full?
7. Are commit selection, AI co-authorship of the studied code and release status stated?
8. Was every claim about another tool rechecked against its current documentation, and every reference title copied from the source?
9. Does each actionable insight give one action, with untested advice marked as such?
10. Is everything called a failure, incident or bug shown by a record, and is every inferred weakness labelled as our reading?
11. Was the whole history of each file checked before "first version", "originally" or "now"?
12. Does each "always", "never", "every", "nothing" or "either … or" hold on every path, including interruption and retry?
13. Does each example show the point it is attached to?
14. Were precedents searched per mechanism, outside the project's ecosystem, and are the closest ones compared?
15. Is every comparison-table cell bound to a source and true for every kind of item in its row?
16. Was every non-English commit message checked against its diff, with the original kept beside the translation?
17. Is every number attributed to a commit measured at that commit and its parent, and no "behaviour unchanged" commit cited as the cause of a behaviour?

Revise the draft for any "no" that the evidence can fix. Report remaining gaps rather than filling them with generic prose.

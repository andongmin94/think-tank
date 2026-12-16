# Writing an article worth reading

Accuracy is necessary but not sufficient. A draft that only avoids unsupported claims reads as a cautious summary; reviewers reject those too. Use the evidence you retained to make the article specific, concrete and memorable. Caution limits what you claim, not how vividly you show what is supported.

Factual accuracy is checked separately, by a verifier who did not write the draft ([claim-verification.md](claim-verification.md)). The rules below keep the number of checkable claims proportionate and make each one easy to verify.

## Make every main point concrete

- Back each main claim with a concrete, verified artefact the reader can see: a short code excerpt (5–15 lines, trimmed with `…`), a data structure, a command and its output, a configuration diff, a number, or a commit. Cite its exact file and line or commit.
- Include **at least one figure or excerpt** that shows the central mechanism (an architecture or sequence diagram, a state machine, or the key code path). Draw diagrams from the inspected code, not from intuition, as SVG with explicit `width` and `height`, and render them with `scripts/render_figure.py figure.svg figure.png`. Keep text in figures short and at least 8 pt as printed; the script reports the printed size and warns. Count each figure against the venue's visual allowance.
- Prefer one worked example followed end to end (an input, what the system does, the result) over several abstract descriptions.
- Fewer, verified claims beat many hedged ones. A history, table or other-tool claim the verifier cannot confirm is cut, not softened.

## Use the history from its records

- Look for **decisions that changed**: reverts, rewrites, removed features, fixes after incidents, abandoned approaches. Why something was undone is often the most useful lesson.
- Work from the retained history (`research_workspace.py history`, [repository-to-draft.md](repository-to-draft.md#1-capture-and-read)), not from memory or ad-hoc commands: each commit card holds the full message, parents, trailers and size excluding lockfiles, and each followed path lists its commits with line counts. Bind history claims to those lines.
- Order comes from the commit graph, not timestamps. A commit's effect comes from its diff, not its title: a commit whose message says behaviour is unchanged did not change behaviour.
- Quote commit messages exactly. For every non-English message you read or cite, keep the original and a literal translation side by side in the notes, checked against the diff.
- Call something a failure, incident or bug only when a record shows it happening (an issue, a failing test, a fix message naming the symptom). A weakness you infer from old code is your reading: say so and label the claim `derived`.
- Say how you chose the commits and files you discuss and which counterexamples (reverts, simplifications, weakened checks) you looked for. Do not supply motives, reactions or timelines the records do not state.

## Compare real alternatives

- Start from the **job**, and search per **mechanism** as well as for the whole tool: for each mechanism the article presents, who else solves that sub-problem, in any ecosystem or older practice? Record the closest ones before choosing the venue ([repository-to-draft.md](repository-to-draft.md#2-precedents-ceiling-and-venue)). Reviewers reject comparisons that omit the strongest precedent.
- For each main decision, state in one sentence what is new here and what is not.
- Compare two or three alternatives practitioners actually use on the same few criteria: what each costs, what it guarantees, when it is the better choice. Every table cell is a claim and goes to the verifier.
- Say when the described approach is the wrong choice.
- A table of documentation-only cells is weak. When execution is authorized, run at least one alternative on the same input ([measurement.md](measurement.md)); otherwise say the comparison is from documentation.
- A claim about another tool rests on its current official documentation, including the limits it states, not on the project's own notes. When they disagree, give the version each describes.

## Write lessons that could only come from this work

- Could this lesson be pasted unchanged into an article about a different project? If yes, rewrite it until it names the condition, mechanism or trade-off this work revealed.
- A good lesson has three parts: the situation, the decision and the observed consequence or cost.
- Give each actionable insight **one** action, and say in the bullet whether the case showed it working, for example "(our recommendation; not tested here)".

## Say what a reviewer will check

- Copy each reference's title, authors and date from the page itself. Never derive a person's name from an account name: cite a repository under the account or organization name as shown (for example `octocat`) until the authors confirm another.
- If the studied code was written with an AI assistant (commit trailers, bot authors; the history report counts them repository-wide and per followed path), name it; if it is the same model family that drafts the article, say so.
- Say whether the described behaviour is released (latest published version, changelog "Unreleased").
- Words like "always", "never", "every", "nothing" and "guarantees" claim every path, including interruption, retries and errors. Narrow them to the conditions the code covers.

## Shape

- Open with a concrete scene of the reader's problem, then state the contribution in one sentence.
- Give each section one point. Cut sidebars and lists that repeat the body.
- Keep limitations specific and near the claims they qualify. Attach each example to the point it actually shows.

## Self-review before verification

This is the one author pass before the draft is verified and frozen ([research-and-review.md](research-and-review.md#write-for-a-reader-then-freeze) adds the reader-facing questions). Record each answer with the sentence that settles it in `checks/self-review.md`:

1. **Concreteness:** does each main section show a concrete artefact with a precise source?
2. **Mechanism:** is there a figure or excerpt that shows it?
3. **Precedents:** are the closest precedents per mechanism compared, with what is new and when not to use this approach?
4. **Lessons:** does each pass the "different project" test, with one action and its basis?
5. **Disclosure:** are commit selection, AI co-authorship and release status stated?
6. **Scope words:** does each "always", "every" or "never" hold on every path?
7. **Fit:** does each example show the point it is attached to?

Revise for any "no" the evidence can fix; report remaining gaps rather than filling them with generic prose. Factual correctness is not on this list: it belongs to the verifier.

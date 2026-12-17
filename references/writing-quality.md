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

- Start from the **job**, and search per **mechanism** as well as for the whole tool: for each mechanism the article presents, who else solves that sub-problem, in any ecosystem or older practice? The search, yours and the challenger's, is part of the [study design](study-design.md). Reviewers reject comparisons that omit the strongest precedent.
- For each main decision, state in one sentence what is new here and what is not.
- Compare two or three alternatives practitioners actually use on the same few criteria: what each costs, what it guarantees, when it is the better choice. Every table cell is a claim and goes to the verifier.
- Say when the described approach is the wrong choice.
- A table of documentation-only cells is weak evidence of how tools behave; for what a tool offers, in a software description, current documentation is enough. When execution is authorized, run the strongest alternative on the same input ([measurement.md](measurement.md)); otherwise say the comparison is from documentation.
- A claim about another tool rests on its current official documentation, including the limits it states, not on the project's own notes. When they disagree, give the version each describes.

## Write lessons that could only come from this work

- Could this lesson be pasted unchanged into an article about a different project? If yes, rewrite it until it names the condition, mechanism or trade-off this work revealed.
- A good lesson has three parts: the situation, the decision and the observed consequence or cost.
- Give each actionable insight **one** action, and say in the bullet whether the case showed it working, for example "(our recommendation; not tested here)".

## Say what a reviewer will check

- Copy each reference's title, authors and date from the page itself, and save the text of that page when you read it: each entry needs a source line in the ledger. Never derive a person's name from an account name: cite a repository under the account or organization name as shown (for example `octocat`) until the authors confirm another.
- If the studied code was written with an AI assistant (commit trailers, bot authors; the history report counts them repository-wide and per followed path), name it; if it is the same model family that drafts the article, say so.
- State the authors' relation to the studied project (maintainer, contributor, employer, none), and where a reader gets the code, run scripts and data. Ask the user for the relation, or leave it as an open item; never guess it.
- "We" speaks for the human authors. Do not write what they know, believe or saw ("we know of no user who …") unless they told you; state what the records show instead.
- Copy a code excerpt from its source, marking omissions with `…`; the evidence check compares its lines. Never simplify one silently.
- Say whether the described behaviour is released (latest published version, changelog "Unreleased").
- Words like "always", "never", "every", "nothing" and "guarantees" claim every path, including interruption, retries and errors. Narrow them to the conditions the code covers.

## Shape

- Open with a concrete scene of the reader's problem, then state the contribution in one sentence.
- Give each section one point. Cut sidebars and lists that repeat the body.
- Keep limitations specific and near the claims they qualify. Attach each example to the point it actually shows.

## Before you freeze the draft

An author who grades their own draft answers "yes" throughout, so check only what can be pointed at: each main section shows a concrete artefact with a precise source; a figure or excerpt shows the mechanism; each lesson names the condition this work revealed; commit selection and the relation, release, AI and data disclosures are there. The argument goes to the [independent reviewer](research-and-review.md#one-independent-review), the facts to the [verifier](claim-verification.md).

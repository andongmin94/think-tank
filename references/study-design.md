# Design the study before drafting

An accurate article can still have nothing worth reading. What decides its value is the question, the strongest alternative it is tested against and the closest earlier work, so settle those three before writing a paragraph. Accuracy checks come later and cannot repair a weak design.

## 1. Choose the question

Compare two or three plausible questions from the source you have read, then keep one. For each, note:

- the decision a reader makes differently because of the answer, and why that matters;
- the source behaviour, cases and records that bear on it, and what would still have to be run or asked;
- the strongest existing answer, with its real assumptions and guarantees;
- what this repository adds that existing advice does not settle: a distinction, a counterexample, a measured outcome, a cost.

Drop a question whose honest answer is "this tool uses a known technique". Example: from a repository with install records and crash recovery, "does it use transactions?" adds little, because transaction protocols are well described; "what must a recovery record hold so that it does not destroy a later edit?" changes what a maintainer writes to disk. Do not score candidates, and do not draft competing articles.

## 2. Write the design

Write `design/study-design.md`, one page:

1. **Reader and decision:** who decides what differently.
2. **Delta:** one sentence saying what is new here, worded so that it could turn out false.
3. **Strongest alternative:** the design, tool or plain habit that a competent reader would propose instead ("why not just merge?"), at its best, not a weak form of it. A baseline that cannot win shows nothing.
4. **The test:** the run, record or code reading that separates the delta from that alternative, and the result that would make you drop the delta.
5. **A condition you cannot predict** from reading the code. If every row of the planned table is already known from the source, the run only illustrates it: add an input, an interleaving or a failure whose outcome is open. Take inputs from the tools people really use (a package manager, a formatter, an editor), not only hand-made edits.
6. **What limits it:** whether the behaviour is released; users, issues or adopters; whether execution or an interview is available. State the verdict you expect from a reviewer.

## 3. Have it challenged, with its own literature search

Start a separate agent in a fresh context. Give it the problem statement, `design/study-design.md` and the source snapshot, but not your list of related work. Ask it:

> Challenge this study before it is written. First search the literature yourself: by the problem as a practitioner would describe it, by the result or outcome pattern, and by the mechanism, each in several wordings; include preprints and papers from the last 24 months, official tool documentation and older practice in other ecosystems. Log every query, where you ran it, the date and what you opened. Read the closest works, not only their abstracts, and say what you could not open. Then answer: which work is closest, and what is left of the delta? Is the alternative in the design the strongest one; if not, which is, and what single run would compare them? Which planned results follow from the code and teach nothing? What would make a reader change a decision? Write design/design-review.json.

```json
{"reviewer_model": "…",
 "searches": [{"query": "undo tool changes after user edits", "where": "arXiv", "date": "2026-12-16", "found": ["https://…"]}],
 "closest_work": [{"title": "…", "url": "…", "date": "…", "read": "full text", "overlap": "…", "left_for_this_study": "…"}],
 "strongest_alternative": "…",
 "challenges": [{"id": "D1", "problem": "…", "needs": "evidence"}],
 "verdict": "go"}
```

`verdict` is `go`, `change` or `stop`. The bundle keeps a draft whose challenge logs no searches `incomplete`.

Read the works it found yourself, then revise the design once and note in it what each challenge changed. On `stop`, or when nothing is left of the delta, go back to step 1 once; if the next question fails too, report `not_recommended` with the reasons instead of writing an article around it. A design changed after `stop` needs a new challenge, `design/design-review-2.json`; keep the first, and list both in the bundle plan in order.

If no separate agent or no web search is available, say so in the design, search as far as you can, and leave the bundle `incomplete`.

## 4. Get the evidence

If the test needs a run, follow [measurement.md](measurement.md); if it needs the author's reasons, [author-interview.md](author-interview.md). Neither happens without the user's agreement. Ask **once, now**, with the concrete proposal rather than "may I measure?": the experiment, what it would decide, what gets installed or executed and where, and roughly how many runs. If the user already allowed or forbade it, do not ask again.

If the answer is no, narrow the delta to what reading supports, say in the article that it was not run, and keep the proposal for the delivery note. A narrow honest article, or the finding that no worthwhile article is supported, is better than invented generality.

## 5. Choose the venue

When the user named a venue, check its fit and go on. Otherwise compare the plausible ones from the [supported venues](../SKILL.md#venue-and-output), with one line for each you reject: article type, reader, evidence fit, missing eligibility. Choose by contribution and evidence, not impact factor, and recommend conditionally when a specific gap can be filled. A repository name, an academic audience or a bibliography feature does not make a tool research software.

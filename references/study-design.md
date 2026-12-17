# Design the study before drafting

An accurate article can still have nothing worth reading. What decides its value is the question, the strongest alternative it is tested against and the closest earlier work, so settle those three before writing a paragraph. Accuracy checks come later and cannot repair a weak design.

## 1. Choose the question

Compare two or three plausible questions from the source you have read, then keep one. For each, note:

- the decision a reader makes differently because of the answer, and why that matters;
- the source behaviour, cases and records that bear on it, and what would still have to be run, asked or collected elsewhere;
- the strongest existing answer, with its real assumptions and guarantees, searched for in the three ways the challenger will (step 3), in the words of other ecosystems too;
- what this repository adds that existing advice does not settle: a distinction, a counterexample, a measured outcome, a cost.

Drop a question whose honest answer is "this tool uses a known technique". Example: from a repository with install records and crash recovery, "does it use transactions?" adds little, because transaction protocols are well described; "what must a recovery record hold so that it does not destroy a later edit?" changes what a maintainer writes to disk. Do not score candidates, and do not draft competing articles.

Prefer the question that the repository's own code, history and an authorized run of it can settle. A lesson from its design, or a description of the software, is a full article at several [venues](../SKILL.md#venue-and-output) and needs no new dataset. A delta about a remedy the repository does not contain, or about how often something happens in other projects, makes the article a field study with the repository as one example: it needs a large collection and can end undecided. If it still looks better, ask the user before you design it, next to the best repository-bound question; without an answer, take the repository-bound one.

## 2. Write the design

Write `design/study-design.md`, one page:

1. **Reader and decision:** who decides what differently.
2. **Delta:** one sentence saying what is new here, worded so that it could turn out false.
3. **Strongest alternative:** the design, tool or plain habit that a competent reader would propose instead ("why not just merge?"), at its best, not a weak form of it. A baseline that cannot win shows nothing.
4. **The test:** the run, record or code reading that separates the delta from that alternative, and the result that would make you drop the delta. Fix that threshold now, where it can go either way, and do not move it after a result. Measure both sides of a comparison by the same kind of event, not one fix on one side against any newer version on the other. Where the rule is statistical, estimate before collecting how likely it is to decide at the value you expect, from the number of independent units (projects or defects, not the rows under them) and their spread; a short simulation is enough. If it would more likely stay undecided, enlarge it, ask a narrower question, or do not run it.
5. **A condition you cannot predict** from reading the code. If every row of the planned table is already known from the source, the run only illustrates it: add an input, an interleaving or a failure whose outcome is open. Take inputs from the tools people really use (a package manager, a formatter, an editor), not only hand-made edits.
6. **Does the problem occur?** The cheapest look at ordinary cases that would show it: ten real inputs, projects or records, not one built to show it and not chosen by their outcome. If that needs no permission, look now. A remedy for a problem nobody meets is not worth an article.
7. **What limits it:** whether the behaviour is released; users, issues or adopters; whether execution or an interview is available. State the verdict you expect from a reviewer.

## 3. Have it challenged, with its own literature search

Start a separate agent in a fresh context. Give it the problem statement, `design/study-design.md` and the source snapshot. The design keeps the alternative and the works it has to name; withhold your search notes and the saved literature, so that its search is its own. Before you start it, copy the design to `design/study-design-challenged.md` and leave that copy alone. Ask it:

> Challenge this study before it is written. First search the literature yourself: by the problem as a practitioner would describe it, by the result or outcome pattern, and by the mechanism, each in several wordings; include preprints and papers from the last 24 months, official tool documentation and older practice in other ecosystems. Log every query, where you ran it, the date and what you opened. Read the closest works, not only their abstracts, and say what you could not open. Then answer: which work is closest, and what is left of the delta? Is the alternative in the design the strongest one, and can it be built as described; if not, which is, and what single run would compare them? Can the test fail, and is it large enough to decide at the value the design expects? Does the problem occur outside a constructed case? Which planned results follow from the code and teach nothing? What would make a reader change a decision? Which statements about the code are wrong? Put every objection and every factual correction in challenges, not only in your reply. Write design/design-review.json.

```json
{"reviewer_model": "…", "design_sha256": "…",
 "searches": [{"by": "problem", "query": "undo tool changes after user edits", "where": "arXiv", "date": "2026-12-16", "found": ["https://…"]}],
 "closest_work": [{"title": "…", "url": "…", "date": "…", "read": "full text", "overlap": "…", "left_for_this_study": "…"}],
 "strongest_alternative": "…", "already_known_results": ["…"], "would_change_a_decision": "…",
 "challenges": [{"id": "D1", "kind": "test", "problem": "…", "needs": "evidence"}],
 "verdict": "go"}
```

`verdict` is `go`, `change` or `stop`; `by` is `problem`, `result` or `mechanism`, and all three are needed; `kind` is `novelty`, `alternative`, `test`, `occurrence` or `fact`; `needs` is `change`, `evidence` or `nothing`; `read` says how much of the work was read.

Read the closest works in full yourself before drafting, or note what you could not get. Check each factual correction against the source before you adopt it; the challenger errs too. Then revise `design/study-design.md` once and answer every challenge in `design/responses.json`:

```json
[{"challenge": "D1", "status": "changed", "quote": "the sentence in the revised design that answers it"},
 {"challenge": "D2", "status": "cut", "quote": "the challenged sentence that the revised design no longer holds"},
 {"challenge": "D3", "status": "disputed", "reason": "…"}]
```

Use `no_change`, also with a `reason`, for a point that asks for nothing or was met outside the design (a saved output). The bundle lists `disputed` and `no_change` answers for the person to judge.

The bundle keeps a draft `incomplete` when the record lacks searches, closest work, alternative or verdict, when the challenged copy is missing, or when a challenge has no answer that the design and its challenged copy bear out. With two challenges, add `"review": "<path>"` to each answer. On `stop`, or when nothing is left of the delta, go back to step 1 once; if the next question fails too, report `not_recommended` with the reasons instead of writing an article around it. A design changed after `stop` needs a new challenge, `design/design-review-2.json`; keep the first, and list both in the bundle plan in order.

If no separate agent or no web search is available, say so in the design, search as far as you can, and leave the bundle `incomplete`.

## 4. Get the evidence

If the test needs a run, or a collection from other projects or a public service beyond the first look of item 6, follow [measurement.md](measurement.md); if it needs the author's reasons, [author-interview.md](author-interview.md). Neither happens without the user's agreement. Ask **once, now**, with the concrete proposal rather than "may I measure?": the experiment, what it would decide, what gets installed or executed and where (or which service is read, with whose login), how many runs or requests, counting trials, screening and searches for a setting, and how likely it is to decide (item 4). If the user already allowed or forbade it, do not ask again.

Order the work so that the cheapest run that could end the study comes first: the ordinary cases of item 6, before a prototype is built or a large dataset is downloaded. Propose that step with its own stop rule, and the rest as what follows if it passes. Passing a stop rule does not show that the rest can decide: repeat the estimate of item 4 with the first step's numbers before the larger step.

If the answer is no, narrow the delta to what reading supports, say in the article that it was not run, and keep the proposal for the delivery note. A narrow honest article, or the finding that no worthwhile article is supported, is better than invented generality.

## 5. When the result ends the study

A stop rule that holds is a result, not a failure. So is a test of the delta that ends undecided: it supports no claim in either direction. Run nothing further, draft nothing, and write `design/outcome.md`: what was run and how often, which rule held with its numbers, what was not checked, and what came out differently from what you expected. Then take **one** of these to the user, with your recommendation:

- **The outcome is itself an answer.** It changes a reader's decision ("the simple way never suffices", "the feared cost does not occur"). Write a new design around it, say in it and later in the article that the question was chosen after seeing these results, and test it on cases the first runs did not use. It needs its own challenge.
- **Another question** from step 1 that the same material can settle.
- **No article:** `not_recommended`, with `outcome.md` as the deliverable.

Keep the first design, its challenge and all runs, whichever is chosen. A design that must change after its own results were seen is a new study too, even when no stop rule held (an uneven measure, a void sample); say in it what was seen. A new study gets `design/study-design-2.md` with its own challenge and responses; select those in the bundle plan, and the first ones and `outcome.md` as `notes`. After a second study ends this way, stop.

## 6. Choose the venue

When the user named a venue, check its fit and go on. Otherwise compare the plausible ones from the [supported venues](../SKILL.md#venue-and-output), with one line for each you reject: article type, reader, evidence fit, missing eligibility. Choose by contribution and evidence, not impact factor, and recommend conditionally when a specific gap can be filled. A repository name, an academic audience or a bibliography feature does not make a tool research software.

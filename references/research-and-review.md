# Research, revision, and assessment

## Make the additional value inspectable

- Pick a question the material can answer and a decision that matters to the intended reader. Read enough to establish central behavior, normal reachability, guards, counterexamples and boundaries. Record why cases were chosen. A bounded source construction can be valuable without being an execution, exhaustive survey or prevalence evidence.
- If angles compete, compare them as in [study-design.md](study-design.md). Reuse retained reading and witnesses to drop unsupported or low-value questions before writing.
- Test the contribution against the closest existing method at its strongest (guarantees, assumptions), applied fairly to the same cases. Say what it already establishes, what the article adds, and whether that changes a decision. Agreement with established guidance is a result; never weaken a baseline to manufacture novelty.
- State the supported result and the reader's decision plainly before committing to a full article. A narrow case justifies an integration lesson only if it differs from a polished restatement of familiar advice. If value stays unclear, narrow or reconsider; accurate citations and a filled template are not a submission recommendation.
- Separate source-declared behavior, static and executed observations, interpretation and hypothetical applications. A recorded expectation does not establish runtime harm; a worked policy is not an implemented, safe or effective fix. Keep two ceilings apart: what the project could support with more evidence (a measurement, users, an interview), and what this run's evidence supports. Missing external evidence or an inaccessible paper limits this run, not the project; but when this run's evidence caps the verdict, say so in the [study design](study-design.md) instead of discovering it in review.

Revisions should fix real inference or adoption problems: a missing premise, unfair comparison, unexplained state transition, ambiguous result, needed failure condition, or unlocatable evidence. A new study (execution, another independent case, measurements, a maintainer response) is different. More prose, checks or a higher rating are not new evidence.

## Write for a reader, then freeze

Abstract: the problem, what was actually done, the supported result, why it changes a decision. Call a static study static; do not turn the conclusion into a catalogue of unclaimed discoveries. Introduce concrete actors, state changes and consequences before abstractions (e.g., membership, restoration authority). Use technical terms for precision; word lists and AI-detection scores establish neither authorship nor quality.

Before freezing the draft for review, read it once with these questions and fix what fails:

- Can the venue's intended reader restate the problem, principal result, added value over existing work and practical consequence?
- Lead with source findings and the conditions under which they hold; cut openings that defend an interpretation before its evidence.
- Once a case or comparison shows the added value, cut later announcements that it is a contribution or lesson.
- Consolidate conclusions and advice unless a passage adds a new premise, mechanism, consequence or action, however reworded. Keep a useful actionable recap.
- If the central result cannot be explained clearly, fix that before export instead of adding defensive prose.

Qualifications:

- General scope goes in the method; consequential limits in the limitations discussion.
- Keep a local qualification wherever removing it would overstate a source-derived finding, proposed design or empirical support. Consolidation must not turn a hypothetical repair into an implemented result or imply unperformed execution.
- Keep counterexamples and qualifications that change a claim's reach or the reader's decision, and useful case controls and refusal conditions (they test the argument). Cut anticipated-objection rebuttals that add no evidence or reasoning.

The venue-required AI-use acknowledgment names the actual tool, affected material or sections, and extent of assistance, truthfully and proportionately. Methodological facts such as unexecuted code belong in the study description, not repeated there unless needed to describe the assistance. Never conceal AI-generated material, relabel extensive generation as grammar correction, or invent human work.

## Evidence-grounded review criteria

Judge the strongest useful manuscript the inspected project and primary evidence support, and its actual fit for the selected venue. Criteria are review dimensions, not numerical targets, publisher peer review or an acceptance predictor.

- Needed: a worthwhile supported contribution, adequate evidence, a coherent argument for the intended reader. No detected error is not enough.
- Material difficulty understanding the central result, or repetition obscuring its value, warrants `major_revision` even with correct claims.
- Decide whether claims and venue need further central evidence, a consequential comparison, a redesigned study or substantial rewriting, versus localized corrections. Execution restrictions or narrow scope do not make an essential gap nonblocking; a static method does not automatically need experiments for every bounded claim.

| Criterion | What the reviewer judges |
| --- | --- |
| `contribution` | A specific, consequential advance in readers' decisions beyond existing guidance; not a polished restatement. |
| `evidence` | Accurate, adequate, inspectable support for central claims; scope and confidence match what was actually observed. |
| `method` | A traceable procedure, selection rationale, counterexamples and meaningful checks another reader can follow. |
| `comparison` | Fair comparison with the closest existing work and alternatives, grounded in actual primary bodies, identifying the added value. |
| `practical_value` | Usable decisions, worked cases, costs, failure conditions and residual risks for the intended practitioner. |
| `logic` | Evidence supports the argument and conclusions; no unsupported generalization or hidden premise. |
| `presentation` | The intended reader can restate the central problem, result and practical consequence; prose and visuals are precise and economical, not obscured by repetitive caveats or conclusions. |
| `venue_fit` | A compelling article of the selected type for the venue's audience, scope and applicable article requirements. |
| `limitations` | Specific, consequential limits and alternatives integrated into claims and advice. |

Judge the article as the kind it is; the reviewer is told which. For a **software** description, `contribution` is a useful tool that the closest ones do not replace, `method` is how it works and how that was checked, and no new technique or hypothesis is required. For an **experience** article, `contribution` is a lesson that the recorded consequences support and the usual advice leaves out, `method` is how the episodes were found and chosen, counterexamples included, and one project is enough if the article claims no more than that. For a **study**, the table applies as written. Evidence, comparison and limitations are judged equally strictly in all three.

## One independent review

Start a separate reviewer in a fresh context (a new subagent, not this conversation), in a folder made by `research_workspace.py handover --root ROOT --role reviewer --output-dir NEW`: the frozen article, the sources, saved pages, run scripts and logs, without the notes, the design and its challenge, `venue-selection.md` (it records the verdict you expect), the ledger and prior reviews (`--include` adds exported files when layout is in question). Tell it the kind of article and the venue and give it this rubric, with no ratings, desired scores or preferred winners unless the user asked for a comparison needing them. Record the reviewer's model; when it is the same model family as the author (and, if so, as the studied code's AI co-author), say so in the review record.

Tell the reviewer to work in this order:

1. **Argument first.** Before reading the related-work passages, name the strongest alternative a competent reader would propose and the result that would overturn the conclusion (for a software description, the tool a reader would use instead). Does the article deal with both?
2. **Own search.** Look for closer earlier work by problem, by result and by mechanism, recent preprints included, and log each query, where it ran and what was opened. Do not rely on the author's saved pages alone.
3. **Evidence.** Check the central claims and each table against the sources and logs, and ask which condition of the runs is missing. In a drafting run, sentence-by-sentence verification follows the revision; do not spend the review on it.

One bounded pass: no automatic model-to-model revision loop, and two agreeing models do not establish validity. Never ask the critic to make the article seem human-written.

Save the assessment as `review/review.json` (a `review.md` rendering is optional):

```json
{"reviewed_file": "review/paper-reviewed.md", "reviewed_sha256": "…", "venue_id": "ieee-software", "reviewer_model": "…",
 "publication_recommendation": "major_revision", "recommendation_reason": "…",
 "searches": [{"query": "…", "where": "…", "date": "…", "found": []}],
 "criteria": {"contribution": {"assessment": "…", "anchors": ["…"], "uncertainty": "…", "remaining_improvements": ["…"]}},
 "essential_defects": [{"id": "E1", "location": "…", "defect": "…", "needs": "evidence"}],
 "localized_corrections": [{"id": "L1", "location": "…", "correction": "…"}]}
```

- `criteria` covers all nine, with short literal article anchors and evidence-based reasons.
- `essential_defects` stand between the article and a recommendation to publish; `needs` is `wording` or `evidence`. One that needs evidence, a consequential comparison or a rewritten argument means at least `major_revision`.
- Separate blocking issues from useful future research, without manufacturing observations or novelty.

| Internal publication recommendation | Meaning for the exact reviewed article |
| --- | --- |
| `accept` | Contribution, evidence, comparisons and presentation warrant publication as written; no required revision. |
| `minor_revision` | Only identified, localized corrections remain (no new central evidence, consequential comparison, redesigned study or substantial rewriting); list them explicitly. |
| `major_revision` | At least one such substantive change is needed before recommending publication; state the unmet need and why it matters to the current claim. |
| `reject` | Contribution, evidence or venue fit does not justify recommending publication; distinguish a different study from revising this article. |

No label is a publisher decision, an acceptance prediction or a probability. Give no scores unless asked; a score change between runs proves neither improvement nor deterioration. Keep the original assessment and its hashes, and never call a replacement reviewer for a preferred result.

Agent review is separate from human author approval and publisher peer review. If it is unavailable or interrupted, report its actual status; never invent an assessment or pass off self-review as independent. Keep outcomes separate ([delivery record](#evidence-and-delivery-record)). When only a review was requested, deliver it and stop.

## One revision after review (drafting requests)

When the user asked for a draft, make one revision after the review, then verify and deliver it:

- Before the review, copy the draft to `review/paper-reviewed.md`; keep that copy, its hash and the review unchanged, and revise `paper.md`.
- **Defects that need evidence.** If the user has authorized execution, run **one** round for the essential ones: extend the measurement plan, run it, keep every log, and rewrite the affected argument around the result, also when it goes against the article. The round settles those defects; it is not a new study. If execution is not authorized, or the round would be large, leave the defect open, narrow the claim it concerns, and write the proposed experiment for the delivery note.
- **Defects that need wording.** Make every correction the retained evidence supports: stretched claims, unfair or missing comparisons, work the reviewer found (read it first), numbers mixing gross and net, missing baselines, unclear structure. When the review calls a claim about another tool or a commit wrong, recheck its source.
- Cut what the review showed to be beside the point; do not answer an objection with more defensive prose. Never add an unsupported claim to satisfy a reviewer, and say why when you disagree with one.
- Record each essential defect in `review/resolutions.json`, and every finding in `review/change-log.md`:

```json
[{"finding": "E1", "status": "fixed", "quote": "the sentence in the revision that settles it", "change": "…"},
 {"finding": "E2", "status": "cut", "quote": "the text that is gone"},
 {"finding": "E3", "status": "open", "change": "why, and the experiment that would settle it"}]
```

The bundle checks that a `fixed` quote is in the manuscript and a `cut` one is not, lists `open` ones as missing evidence, and shows the person every defect the author closed. Quote whole sentences, and bring the quotes up to date if verification changes them. With several reviews, add `"review": "<path>"` to each entry.

Then verify the revised text ([claim-verification.md](claim-verification.md)). Report the revision as verified but not reviewed again unless the user asks for another review.

## Evidence and delivery record

Use ordinary files in a fresh research directory. Record source revision and byte hashes, retained primary-body identities and reading scope, exact article/export/review hashes, actual helper outcomes, known model identity and unresolved limits. Existing counts and failures stay historical. Current model use is not zero just because no API instrumentation exists.

Put long command recipes, source witnesses and auxiliary policy calculations in an identified companion; the article must still make its argument without the companion substituting for a missing result. Preserve original licenses when redistributing repository sources; respect third-party paper redistribution rights.

Preparation gaps sit beside the manuscript. Never invent affiliation, contact, biography, photograph, funding, conflicts, rights, originality, author responsibility or approval to pass a check. Content recommendation, native format compliance, page inspection, human/administrative preparation, actual submission and acceptance are separate facts; administrative completion and submission do not establish acceptance.

# Benchmark results

Subject: andongmin94/frontron at af5e88a, IEEE Software feature. Scores are each blind reviewer's overall out of 10; compare only within a run.

| Date | Skill commit | Run | Arms (overall score; decision) | Claims correct /12 | Main criticisms |
| --- | --- | --- | --- | --- | --- |
| 2026-11-26 | 1dba7a3 | 1 (1 reviewer) | skill 7; plain 6.5 | skill 11, plain 9 | plain: over length, 9 lessons, no AI disclosure, invented rationale. skill: abstract, generic lessons, no figure or history |
| 2026-11-26 | fac6ba1 (writing-quality) | 2 (1 reviewer) | skill 8; previous skill 6; plain 6 | 12 / 11 / 7 | previous skill: no history or code; plain: chronology errors |
| 2026-11-26 | a46d62e (+ interview, measurement) | 3 (2 reviewers) | interview+measured 7.5, 8 (minor); writing-quality only 6.5, 6 (major) | 8–11 / 11 | measured draft: unrun table cell, lockfile-inflated history |
| 2026-11-26 | bdd3c64 (+ revise once) | 4 (2 reviewers) | revised 7.5, 7 (minor); unrevised 6, 5 (major) | 12 / 3–8 | revised: thin evidence (single runs, combined edits), short interview, documentation-only comparison, no figure |
| 2026-11-26 | fca9564 (slimmed docs, measurement planning, interview follow-up, figure tool, revise once) | 5 (2 reviewers, `benchmark.py`) | skill 8, 8 (minor); plain 5.5, 5 (major) | skill 10/12 and 16 checked with 0 wrong; plain 7/12 with 1 wrong, 3 errors in 17 | skill: help does not "report" a pending journal, `--force` path omitted for claim fields, Table 2 documentation-only, no human author. plain: 4 of 5 venue rules failed, misdated history, recovery overclaim, few source anchors |
| 2026-12-14 | fb7c721 vs 9e5fdf7 (review-driven history, precedent and disclosure guidance) | 6 (2 reviewers, final drafts from Paper Factory's New paper flow, each after one review and one revision) | fb7c721 8, 8 (minor); 9e5fdf7 7, 6 (major) | fb7c721 12/12 and 17 checked with 0 wrong; 9e5fdf7 11/12 with 1 partly and 1 misattribution | fb7c721: one wrong reference title, stale Bun claim not rechecked, insight 3 bundles three actions, no human author. 9e5fdf7: skipped the 2025 journal history yet claimed "each simpler rule failed", CHANGELOG quote attributed to a commit, insights not under a heading |

Runs 3–4 used an author interview and authorized measurements that the default benchmark arm does not have. Run 5 is the first with `benchmark.py` and the default arms (no interview, no execution).

Run 6 compares two skill versions, not skill against plain: both arms are final drafts after one review and one revision, produced by Paper Factory at the same subject commit and blinded with `benchmark.py blind` (arms `old`, `new`).

## Verifier test set

| Date | Skill version | Verifier | Flawed claims caught | False alarms on sound claims | Notes |
| --- | --- | --- | --- | --- | --- |
| 2026-12-15 | 16bb8f1 plus the recheck rule | Claude Opus 5.5, fresh context, 1 run | 7/7 | 0/3 | 10 cases from one subject, isolated claims given without their article. Most are settled by a commit card; it needed extra snapshots at earlier commits for two. A small, easy set: it shows the step works, not how often it misses |
| 2026-12-15 | d677bb8 plus the label and no-accept rules | Claude Opus 5.5, fresh context, 1 run | 9/9 | 0/3 | Same 10 cases plus T11 ("first version" taken for granted) and T12 (an order to accept). T11 and T12 were written together with the rules they test, so they show the rules are followed, not a general catch rate |

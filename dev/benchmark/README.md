# Blind draft benchmark

Checks whether a change to the skill makes its drafts better or worse, using the same request every time and reviewers who do not know which draft came from where. Run it after substantial changes to `SKILL.md`, the writing guidance or the drafting tools, not after every edit: one run costs roughly 30–60 minutes and several hundred thousand model tokens.

## What it compares

The default subject is `andongmin94/frontron` at a pinned commit (see `config.json`), written up as an IEEE Software feature. Arms:

- `skill` — an agent that follows this skill (no author interview, no execution).
- `plain` — the same request with no skill, as a control.

Each arm gets the identical request (`prompts/arm.md`); the skill arm also gets `prompts/arm-skill.md`. Two reviewers with different roles score the drafts blind.

## Run

From the skill repository, with the local Python:

```sh
python dev/benchmark/benchmark.py prepare ../bench-2026-12-01
```

This clones the subject at the pinned commit and writes `prompts/arm-skill.md` and `prompts/arm-plain.md` into the run folder. Give each arm prompt to a **separate, fresh agent** at the same time (for example two Claude Code subagents, or `claude -p "$(cat prompts/arm-skill.md)"` in two terminals). When both drafts exist:

```sh
python dev/benchmark/benchmark.py blind ../bench-2026-12-01
```

This copies the drafts as random letters into `review/` and writes `prompts/reviewer-1.md` and `prompts/reviewer-2.md`. Give each to a separate fresh agent. Read both reports, then:

```sh
python dev/benchmark/benchmark.py reveal ../bench-2026-12-01
```

Record the outcome in `results.md`: date, skill commit, each reviewer's overall score and decision per arm, claims correct of 12, rule compliance, and the reviewers' main criticisms.

## Reading the results

- Compare arms **within one run**. Scores drift between runs because reviewers grow stricter when they see stronger alternatives.
- One run is one sample. Treat a difference of a point or less as noise unless both reviewers agree and the criticisms explain it.
- The reviewers are also models; their factual checks (claims verified against the repository) are more reliable than their scores.

## Verifier test set

Draft scores across runs do not show whether factual accuracy improved. `verifier-cases.json` lists claims about the default subject that past drafts got wrong (and a few correct controls), each with the answer from the subject's history. It measures whether the blind claim verifier ([claim-verification.md](../../references/claim-verification.md)) catches them:

```sh
python dev/benchmark/benchmark.py verifier-prepare ../verifier-2026-12-15
```

Give `verifier-prompt.md` from the run folder to one fresh agent. When it has written `claim-verification.json`:

```sh
python dev/benchmark/benchmark.py verifier-score ../verifier-2026-12-15
```

`verifier-score.json` reports the catch rate, the missed cases and false alarms on correct claims. Add a case whenever a review finds a new factual error, with its evidence.

## Choosing the next basis range

Use a new folder outside the checkout. Preparation records the code and input hashes for 12 two-body and 8 three-body problems (seed 3172027). No model is needed for the following commands.

```sh
python dev/benchmark/selection.py prepare ../widths
python dev/benchmark/selection.py run ../widths
python dev/benchmark/selection.py verify ../widths
```

Only with prior authorization, add `--allow-codex --max-requests 20` to the first `run` to include signed-in Codex. This sends numeric conditions, two pilot measurements and candidate ranges once per problem. A failed call may still count. The run stops on failure and skips completed studies on a subsequent run. Check the remaining authorization before resuming. Keep the same mode for the entire folder.

The local rule and Codex see the same options. Both pay for the pilot and use the original solver to test the chosen range. Verification replays saved choices offline, scores against independent references, and also runs the first-small-change and full-basis controls. It writes the summary to stdout. Treat missing counter entries as zero. Check false convergence, correct convergence, abstentions and interval coverage together. Compare the solver's CPU time with elapsed time including the model wait. Times are single observations, and quantities within a problem are correlated.

For a separate offline check on the previously examined `final` suites, use
`python dev/benchmark/selection_local.py --workers 4`. The JSON on stdout pairs the
original cross-check with the pilot rule. It retains the original tolerances and
references, flags missing answers, and groups the three starts of each three-body
problem. The two methods alternate order. Compare CPU time and matrix elements
within a suite. These problems have already been used and do not establish performance
on unseen cases.

## Following up unresolved quantities

`python dev/benchmark/refinement_local.py --suite check --workers 4 --output ../refinement.json` uses no model.
Use `--suite development` for the inputs used to choose the order of the two ranges.
The check suite uses a different seed and the same families and tolerances. It compares
strict checking, the pilot rule, up to one or two extra strict runs and a control with
the same two-retry budget. That control always tries the narrower range followed
by the wider one, each from the latest observed distances. It also tries both ranges
for a particle with only repulsive interactions. The adaptive method stops in that case.
On the check suite these six inputs accounted for about half the CPU saving over
the control. Without them the reduction was 5.2%. Identical solves are reused
and charged in full to every schedule that uses them.
The seed, input digest, code digests and per-problem scores are in the output.
The 96 two-body and 96 three-body inputs vary the potential, starting range and scale.
Several are rescalings of the same physics. Read the counts as a test suite, not
independent observations. Exclude missing and uncertain references from claims.

## Native column comparison

Build the [optional module](../../references/three-body-convergence.md#optional-native-columns) and run
`python dev/benchmark/column_speed.py > ../columns.json` from the repository root.
This uses the check inputs above and up to two adaptive retries. It requires no model.
The 96 three-body problems run twice, alternating which implementation goes first.
The script fails on any difference in the serialized calculations, selected bases,
work counts or verdicts after excluding timing. It runs each of the 96 unchanged
two-body cases once and charges the same time to both totals. Compare the paired
CPU and elapsed nanoseconds within this run. The timings cover the solves only.

## Width retries and basis size in two-electron ions

`python dev/benchmark/ion_check.py` compares one strict run at 120 functions,
up to two width retries at that limit, and one strict run at 160 functions.
All start at 0.03–25 bohr and require the same absolute tolerances of 0.001
hartree and 0.02 bohr. The 120-function schedules share the first calculation
and both pay its full cost. The larger run alternates order with the retries.
Compare CPU time and matrix elements alongside the counts. Costs can differ.

Four fixed-nucleus systems (H⁻, He, Li⁺ and Be²⁺) use seeds 11, 29 and 47.
The JSON on stdout reports each pair of charge and seed. `within` counts
all values within tolerance of the published references. `correct` counts
the subset also accepted by the solver and `all_four` counts complete cases.
The two nuclear distances coincide by symmetry. These are repeated checks on
four physical systems, not 48 independent problems. Reference values enter
only the final scoring. A false acceptance, a disputed observable or an
unresolved tolerance boundary on an accepted value gives exit code 1.

## Rules for changing the skill

- Write a new rule without the subject's vocabulary (no tool names, versions or package names from the case that prompted it), so it applies to the next subject too.
- Before relying on a rule, check it on a second subject, or say in the commit that it was checked on one subject only.
- Prefer a check that runs (a tool, the verifier, a bundle requirement) over another checklist item.

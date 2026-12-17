# Authorized measurement: numbers you observed yourself

By default the skill reads the input project and never executes it, and reads other projects only for the first look of the study design. Citing a project's own test reports is weaker evidence than running them. When the user explicitly authorizes execution, run the test from the [study design](study-design.md) before drafting, and report results with kind `measured`.

## Scope of the authorization

- Get explicit permission for execution, naming the project. Permission to read is not permission to run.
- Run only in an isolated copy (a fresh clone in the working folder or a container), never in the user's checkout. Do not publish, push, release, sign in, or change global configuration. Installing declared dependencies is part of running; say so.
- Skip steps that take unreasonably long or need credentials, hardware or paid services, and record why.

## Plan before running

Write `measurement-plan.md` before executing anything:

1. Start from the question, not from sentences already written: what would the strongest alternative do on the same input, and which result would change the conclusion? A plan whose rows restate what the code says can only confirm it.
2. For each comparison, design the smallest experiment that could decide it: input, steps, what to record, the outcome you expect, and the one that would contradict it. Mark the rows whose outcome you cannot predict, and have at least one. Use inputs that real tools produce (a package manager rewriting its manifest, a formatter), not only hand-made edits.
3. **Isolate conditions.** One variable per run: one kind of user edit per scenario, each on a fresh copy, so every table row is its own experiment.
4. Include the failure cases the article discusses (interrupted operations, conflicting edits, unsupported setups), not only the happy path. Interrupt the real command (for example, kill the CLI during a write) when the article relies on recovery behaviour. When the project is not a command-line tool, choose the smallest run that shows the behaviour without special devices: a known signal through an audio engine offline, a recorded request against a server, a scripted frame through a renderer.
5. **Repeat timings** at least three times and report the median and range; one run is a smoke check, not a measurement.
6. Run the strongest **alternative** from the design on the same input and steps, so the comparison is measured, not only documented. When it exists only as an idea ("merge instead of refusing"), a small prototype in the working folder is enough; say that it is one. Running another tool needs its own permission.

Then run the plan, and record any deviation from it. Count every run, trials and screening included; when the total would pass what the user agreed to by more than a tenth, or a run needs something else installed or downloaded, stop and ask. Try one condition first and read its logs: did the failure really happen, is any state left over from the run before, and what do the flags you pass leave out?

## Cases collected from outside the project

Reading many files of other people's repositories or a public service executes nothing, but beyond the design's first look it needs the same agreement and the same count: the service, whose login is used, the number of requests, and that nothing is written (no stars, issues or messages). Add to the plan:

- Draw cases without looking at the outcome; cases picked by outcome give no share.
- A search service returns a capped list in an undocumented order. Draw across result pages and strata (size, date), record what fraction of the matches you could reach, and call the result a convenience sample, not a random one.
- Before the full collection, check that each search term and classifier finds a known positive and rejects a known negative.
- Where inclusion is a judgement (which changes count as fixes), write the rule first, have two independent readers apply it (a fresh-context agent given only the rule and the cases counts as one, named as such in the article), use the cases on which they agree and report the agreement.

## Record and report

- For every measurement keep the exact command, the commit, OS and tool versions, the date, the raw output log and a results table. Store them in the working folder and add each used result to the evidence ledger with kind `measured`.
- In the article, state once, in the setup paragraph, the environment, the number of runs, the flags and shortcuts that decide what the result means (a dry install, a file left outside the check), and any earlier run set that these runs replace, with the reason; do not generalise one machine or one sample project to all users. Distinguish your measurements from numbers the project reports.
- Report failures and surprises honestly, including measurements that contradict the documentation. Never edit the project to make a measurement pass.
- Put in a results table only what was actually run. If a cell comes from a dry run, a different scenario or the project's documentation, label it so or leave it empty. If two conditions were applied together, say so and do not split them into separate rows.
- State which commit or baseline every cited run belongs to, especially when a project's own validation predates the commit you analyse.

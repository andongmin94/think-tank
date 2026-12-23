"""Paired, offline evaluation. Use the same initial problems for each schedule.

The baseline and the one- and two-retry runs share the identical strict prefix;
charge every prefix in full. Do not interpret scaled copies as independent draws.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import math
from pathlib import Path
import random
import sys

import selection_local
import three_body
import two_body
import _refinement as engine
import refinement

SEEDS = {"development": 8273619, "check": 5289347}
METHODS = ("strict", "rule", "one", "two", "fixed")


def cases(seed=SEEDS["development"]):
    rng = random.Random(seed)

    def span():
        lower = math.exp(rng.uniform(math.log(0.015), math.log(0.65)))
        upper = math.exp(rng.uniform(math.log(1.8), math.log(55)))
        return lower, max(4 * lower, upper)

    for i in range(96):
        family = (*two_body.POTENTIALS, "cornell")[i % 4]
        mix = rng.uniform(0.4, 2.5) if family == "cornell" else 0.
        yield 2, i, (family, i // 4 % 3, rng.uniform(0.5, 2), rng.uniform(0.5, 2), *span(), 1, mix)
    for i in range(96):
        family = ("harmonic", "separable", "trap")[i % 3] if i < 90 else "escape"
        yield 3, i, (family, three_body._random_problem(rng, family), *span(), seed + i, 1)


def score(attempts, case, reference, error):
    selected, conflicts = engine.select(attempts)
    counts = Counter()
    for attempt in attempts:
        for key in ("solves", "matrix_elements"):
            counts[key] += attempt["cost"][key]
        counts["cpu_ns"] += attempt["timing"]["cpu_ns"]
    for name, q in attempts[selected]["quantities"].items():
        answer = reference[name]
        doubt = error.get(name, 0) if isinstance(error, dict) else (error or 0) if name == "energy" else 0
        if answer is None:
            counts["no_reference"] += 1
        elif name in conflicts:
            counts["conflict"] += 1
        elif q["verdict"] != "converged":
            counts[q["verdict"]] += 1
        else:
            distance = abs(q["value"] - answer)
            if abs(distance - case["tolerance"][name]) <= doubt:
                counts["uncertain"] += 1
            else:
                counts["correct" if distance <= case["tolerance"][name] else "false"] += 1
                counts["covered"] += int(q["interval"][0] <= answer <= q["interval"][1])
    return dict(counts)


def fixed_order(case, attempts):
    """Equal retry allowance, always try balanced then wide. Reuse and charge identical solves."""
    rows = [attempts[0]]
    for key in ("balanced", "wide"):
        current = rows[-1]["quantities"]
        if len(engine.passed(current)) == len(current) or engine.select(rows)[1]:
            break
        values = {k: q["value"] for k, q in current.items()}
        bounds = engine.basis.options(case, values)[key]
        entry = next((a for a in attempts if a["bounds"] == bounds), None)
        if entry is None:
            outcome, timing = engine.basis.trial({**case, **bounds}, "baseline")
            entry = {**outcome, "timing": timing}
        rows.append(entry)
    return rows


def evaluate(item):
    bodies, i, _ = item
    case, row, reference, error = selection_local.inputs(item)
    del row["problem"]  # The old suite grouped three starting ranges. This one samples just one.
    if i % 2:
        rule, timing = engine.basis.trial(case, "rule")
    report = engine.refine(case)
    if not i % 2:
        rule, timing = engine.basis.trial(case, "rule")
    attempts = report["attempts"]
    schedules = ([attempts[0]], [{**rule, "timing": timing}], attempts[:2], attempts, fixed_order(case, attempts))
    row["choices"] = [a["proposal"]["choice"] for a in attempts[1:]]
    row["selected"] = report["selected"]
    row["stop"] = report["stop"]
    row["scores"] = {method: score(prefix, case, reference, error)
                     for method, prefix in zip(METHODS, schedules, strict=True)}
    return bodies, row


def run(workers, seed):
    inputs = list(cases(seed))
    paths = (Path(__file__), Path(three_body.__file__), Path(two_body.__file__), Path(selection_local.__file__))
    hashes = {**refinement.code_hashes(2), **refinement.code_hashes(3),
              **{p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}}
    output = {"seed": seed, "inputs_sha256": hashlib.sha256(json.dumps(inputs).encode()).hexdigest(),
              "code_sha256": hashes, "totals": {}, "cases": {}}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for bodies, row in pool.map(evaluate, inputs):
            rows = output["cases"].setdefault(bodies, [])
            rows.append(row)
            totals = output["totals"].setdefault(bodies, {key: Counter() for key in METHODS})
            for name, scores in row["scores"].items():
                totals[name].update(scores)
            if len(rows) % 12 == 0:
                print(f"{bodies}-body {len(rows)}/96", file=sys.stderr, flush=True)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--suite", choices=SEEDS, default="development")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Use a new output path")
    output = run(args.workers, SEEDS[args.suite])
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(output, out, ensure_ascii=False, allow_nan=False, indent=2)
    print(json.dumps(output["totals"], indent=2))

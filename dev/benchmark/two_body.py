"""Compare three stopping rules on two-body S states with exact answers.

The rules in scripts/_two_body.py run first and never receive a reference. This file
computes the exact values afterwards and uses them only to score the finished judgements.
"""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
from itertools import product
import json
import math
import os
from pathlib import Path
import platform
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import _two_body as tb

# Zeros of Ai, NIST DLMF Table 9.9.1.
AIRY = (2.3381074104597670, 4.0879494441309706, 5.5205598280955511)
TOLERANCE = {"energy": 1e-4, "rms_radius": 1e-3}  # In each problem's natural units
POTENTIALS = ("coulomb", "oscillator", "linear")


def build(potential, level, mu=1.0, strength=1.0):
    """A problem and its natural energy and length, which follow from units alone."""
    problem = {"mu": mu, "inverse": 0.0, "linear": 0.0, "square": 0.0, "level": level}
    if potential == "coulomb":  # -strength/r
        problem["inverse"] = -strength
        return problem, mu * strength**2, 1 / (mu * strength)
    if potential == "oscillator":  # strength is the angular frequency
        problem["square"] = mu * strength**2 / 2
        return problem, strength, 1 / math.sqrt(mu * strength)
    problem["linear"] = strength  # strength*r
    length = (2 * mu * strength) ** (-1 / 3)
    return problem, strength * length, length


def exact(potential, level, energy, length):
    """Closed forms for l = 0, used for scoring only."""
    if potential == "coulomb":
        n = level + 1
        return {"energy": -energy / (2 * n * n), "rms_radius": length * n * math.sqrt((5 * n * n + 1) / 2)}
    if potential == "oscillator":
        return {"energy": energy * (2 * level + 1.5), "rms_radius": length * math.sqrt(2 * level + 1.5)}
    zero = AIRY[level]
    return {"energy": energy * zero, "rms_radius": length * zero * math.sqrt(8 / 15)}


def cases(split):
    """Potential, level, mu, strength, width range in natural lengths and tolerance multiplier.

    `dev` was used while writing the rule. `holdout` was scored once the rule was fixed. `stress` then looked
    for failures with extreme ranges and loose tolerances.
    """
    if split == "dev":
        for potential in POTENTIALS:
            for level in range(3):
                for low, high in ((0.05, 30), (0.1, 10), (0.1, 4), (0.1, 2), (0.5, 20), (0.5, 5), (0.5, 2), (1, 3)):
                    yield potential, level, 1.0, 1.0, low, high, 1
        return
    if split == "stress":
        for potential, level, low, width, loose in product(
                POTENTIALS, range(3), (0.001, 0.01, 0.1, 1, 5, 30), (1.5, 4, 20), (1, 30, 300)):
            yield potential, level, 1.0, 1.0, low, low * width, loose
        return
    rng = random.Random(20261222)
    for i in range(90):
        low = math.exp(rng.uniform(math.log(0.03), 0))
        high = max(3 * low, math.exp(rng.uniform(math.log(1.5), math.log(40))))
        yield (POTENTIALS[i % 3], rng.randrange(3), math.exp(rng.uniform(-1, 1)), math.exp(rng.uniform(-1, 1)),
               low, high, 1)


def evaluate(case):
    potential, level, mu, strength, low, high, loose = case
    problem, energy, length = build(potential, level, mu, strength)
    tolerance = {"energy": TOLERANCE["energy"] * loose * energy, "rms_radius": TOLERANCE["rms_radius"] * loose * length}
    judged = [tb.judge(problem, low * length, high * length, tolerance, method) for method in tb.METHODS]
    reference = exact(potential, level, energy, length)
    return [{"case": {"potential": potential, "level": level, "mu": mu, "strength": strength,
                      "r_min_natural": low, "r_max_natural": high, "tolerance_scale": loose},
             "judgement": result, "score": score(result, reference)} for result in judged]


def score(result, reference):
    found = {}
    for name, q in result["quantities"].items():
        error = q["value"] - reference[name]
        within = abs(error) <= q["tolerance"]
        if q["verdict"] == "converged":
            outcome = "correct" if within else "false_convergence"
        else:
            outcome = "unclaimed_but_within" if within else "unclaimed_and_off"
        interval = q["interval"]
        found[name] = {"reference": reference[name], "error": error, "outcome": outcome,
                       "interval_contains_reference": interval and interval[0] <= reference[name] <= interval[1]}
    return found


def summarize(records):
    table = {}
    for method in tb.METHODS:
        rows = [r for r in records if r["judgement"]["method"] == method]
        table[method] = {"cost": {k: sum(r["judgement"]["cost"][k] for r in rows)
                                  for k in ("solves", "matrix_elements", "cubic_work")}}
        for name in tb.QUANTITIES:
            count = Counter({k: 0 for k in ("correct", "false_convergence", "unclaimed_but_within", "unclaimed_and_off",
                                            "converged", "not_converged", "inconclusive", "interval_misses")})
            for r in rows:
                count[r["score"][name]["outcome"]] += 1
                count[r["judgement"]["quantities"][name]["verdict"]] += 1
                count["interval_misses"] += r["score"][name]["interval_contains_reference"] is False
            table[method][name] = dict(count)
    return {"cases": len(records) // len(tb.METHODS), "methods": table}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "holdout", "stress"), default="dev")
    parser.add_argument("--output", type=Path, help="New JSON file for every judgement, calculation and score")
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    args = parser.parse_args()
    if args.output and args.output.exists():
        parser.error(f"already exists: {args.output}")
    with ProcessPoolExecutor(args.workers) as pool:
        records = [r for rows in pool.map(evaluate, cases(args.split), chunksize=4) for r in rows]
    summary = summarize(records)
    if args.output:
        code = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (Path(tb.__file__), Path(__file__))}
        document = {"format": "think-tank.two-body-benchmark", "version": 1, "split": args.split,
                    "tolerance_natural": TOLERANCE, "python": platform.python_version(), "code_sha256": code,
                    "summary": summary, "records": records}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(document, stream, ensure_ascii=False, indent=1, allow_nan=False)
    print(json.dumps({"split": args.split, **summary}, indent=1))


if __name__ == "__main__":
    main()

"""Compare stopping rules on three-body ground states with known answers.

The rules in scripts/_three_body.py run first and never receive a reference. References are closed forms, sums of
two-body answers, or published values, and only score the finished judgements.
"""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import random
import sys

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import _three_body as tb
import two_body

TOLERANCE = {"energy": 1e-3, "distance": 1e-2}  # In each problem's natural units
# A. M. Frolov, arXiv:1509.05940v1, Tables I and III: infinite nuclear mass, charge: (energy, <r²> nucleus-electron)
IONS = {1: (-0.5277510165443771965925, 11.913699678051262), 2: (-2.90372437703411959831, 1.1934829950189353),
        3: (-7.27991341266930596491875, 0.44627901120132874), 4: (-13.65556623842358670208051, 0.23206731553080959)}
# A. M. Frolov, arXiv:1901.10749v2, Table I: energies of X+ e- e- by the mass of X in electron masses (1: Ps-)
UNIT_CHARGES = {1: -0.2620050702329801, 2: -0.3483716658903586, 3: -0.3921410128604004, 5: -0.4364970147071776,
                10: -0.4774837463598377, 20: -0.5012545580959544, 50: -0.5167931809776873, 200: -0.5249640908829953}


def pair(inverse=0.0, linear=0.0, square=0.0):
    return {"inverse": inverse, "linear": linear, "square": square}


def _problem(masses, *potentials):
    return {"masses": list(masses), "potentials": dict(zip(tb.PAIR_NAMES, potentials, strict=True))}


def _reduced(a, b):
    return 1 / ((1 / a if a else 0) + (1 / b if b else 0))


def _answer(energy, r12=None, r13=None, r23=None, error=0.0):
    """Mean square distances in, root mean squares out. None means that no checked answer exists."""
    values = dict(zip(tb.DISTANCES, (r12, r13, r23), strict=True))
    return ({"energy": energy, **{k: v and math.sqrt(v) for k, v in values.items()}}, error)


def harmonic(masses, squares):
    """Three springs. Two coupled oscillators in x1 = r1 - r3 and x2 = r2 - r3 with closed-form frequencies."""
    problem = _problem(masses, *(pair(square=k) for k in squares))
    inverse = [1 / m if m else 0.0 for m in masses]
    k12, k13, k23 = squares
    g = ((inverse[0] + inverse[2], inverse[2]), (inverse[2], inverse[1] + inverse[2]))  # Kinetic form
    v = ((2 * (k12 + k13), -2 * k12), (-2 * k12, 2 * (k12 + k23)))  # V = x v x / 2

    def root(m):  # Square root of a symmetric positive 2 by 2 matrix
        s = math.sqrt(m[0][0] * m[1][1] - m[0][1] * m[1][0])
        t = math.sqrt(m[0][0] + m[1][1] + 2 * s)
        return [[(m[i][j] + s * (i == j)) / t for j in range(2)] for i in range(2)]

    def times(a, b):
        return [[sum(a[i][k] * b[k][j] for k in range(2)) for j in range(2)] for i in range(2)]

    half = root(g)
    omega = root(times(times(half, v), half))
    det = omega[0][0] * omega[1][1] - omega[0][1] * omega[1][0]
    backward = [[omega[1][1] / det, -omega[0][1] / det], [-omega[1][0] / det, omega[0][0] / det]]
    c = times(times(half, backward), half)  # Per component <x x> = c / 2
    return problem, _answer(1.5 * (omega[0][0] + omega[1][1]), 1.5 * (c[0][0] + c[1][1] - 2 * c[0][1]),
                            1.5 * c[0][0], 1.5 * c[1][1])


def _two_body_ground(kind, mu, strength, mix):
    """Two-body problem, energy, <r²> and the uncertainty of the energy."""
    problem, energy, length = two_body.build(kind, 0, mu, strength, mix)
    if kind == "cornell":
        found, error = two_body.grid_reference(problem, length)
        return problem, found["energy"], found["rms_radius"] ** 2, error["energy"], energy, length
    found = two_body.exact(kind, 0, energy, length)
    return problem, found["energy"], found["rms_radius"] ** 2, 0.0, energy, length


def separable(first, second):
    """Two particles that ignore each other around a fixed center: a sum of two-body problems."""
    (p, e1, r1, d1, _, _), (q, e2, r2, d2, _, _) = _two_body_ground(*first), _two_body_ground(*second)
    terms = [pair(*(x[t] for t in tb.TERMS)) for x in (p, q)]
    return _problem((first[1], second[1], None), pair(), *terms), _answer(e1 + e2, r1 + r2, r1, r2, d1 + d2)


def trap(masses, omega, inverse, linear=0.0):
    """Two particles in one harmonic trap with any mutual force: free center of mass plus a two-body problem."""
    total, mu = sum(masses), _reduced(*masses)
    problem = _problem((*masses, None), pair(inverse, linear), *(pair(square=m * omega**2 / 2) for m in masses))
    relative = {"mu": mu, "inverse": inverse, "linear": linear, "square": mu * omega**2 / 2, "level": 0}
    found, error = two_body.grid_reference(relative, 1 / math.sqrt(mu * omega))
    center, r12 = 1.5 / (total * omega), found["rms_radius"] ** 2
    return problem, _answer(1.5 * omega + found["energy"], r12, center + (masses[1] / total) ** 2 * r12,
                            center + (masses[0] / total) ** 2 * r12, error["energy"])


def ion(charge):
    energy, square = IONS[charge]
    return (_problem((1.0, 1.0, None), pair(1.0), pair(-float(charge)), pair(-float(charge))),
            _answer(energy, None, square, square))


def unit_charges(mass):
    return _problem((1.0, 1.0, float(mass)), pair(1.0), pair(-1.0), pair(-1.0)), _answer(UNIT_CHARGES[mass])


def escape(masses, charge, push):
    """Particle 2 is repelled by both others, so it leaves: the energy is the pair's and distances to 2 are infinite."""
    mu = _reduced(masses[0], masses[2])
    problem = _problem(masses, pair(push), pair(-charge), pair(push))
    return problem, _answer(-mu * charge**2 / 2, math.inf, 3 / (mu * charge) ** 2, math.inf)


FAMILIES = {f.__name__: f for f in (harmonic, separable, trap, ion, unit_charges, escape)}


def units(family, arguments):
    """Natural energy and length by dimensional analysis."""
    if family == "harmonic":
        masses, (k12, k13, k23) = arguments
        mu, k = _reduced(masses[0], masses[2]), max(k13, k12, k23)
        omega = math.sqrt(2 * k / mu)
        return omega, 1 / math.sqrt(mu * omega)
    if family == "separable":
        found = [two_body.build(kind, 0, mu, strength, mix)[1:] for kind, mu, strength, mix in arguments]
        return max(e for e, _ in found), max(x for _, x in found)
    if family == "trap":
        return arguments[1], 1 / math.sqrt(_reduced(*arguments[0]) * arguments[1])
    if family == "escape":
        mu, charge = _reduced(arguments[0][0], arguments[0][2]), arguments[1]
    else:
        mu, charge = (1.0, arguments[0]) if family == "ion" else (_reduced(1, arguments[0]), 1)
    return mu * charge**2, 1 / (mu * charge)


RANGES = ((0.05, 40), (0.1, 15), (0.1, 5), (0.3, 3), (0.5, 30))  # In natural lengths


def _random_problem(rng, family):
    def spread(low, high):
        return math.exp(rng.uniform(math.log(low), math.log(high)))

    def two():
        kind = rng.choice((*two_body.POTENTIALS, "cornell"))
        return kind, spread(0.5, 2), spread(0.5, 2), spread(0.4, 2.5) if kind == "cornell" else 0.0

    if family == "harmonic":
        masses = [spread(0.3, 3) for _ in range(3)]
        kind = rng.randrange(3)  # Distinct particles, two equal ones, or a fixed center
        if kind == 1:
            masses[1] = masses[0]
            shared = spread(0.3, 3)
            return masses, (spread(0.3, 3), shared, shared)
        return (masses if kind == 0 else [*masses[:2], None]), tuple(spread(0.3, 3) for _ in range(3))
    if family == "separable":
        first = two()
        return first, first if rng.random() < 0.3 else two()
    if family == "trap":
        mass = spread(0.5, 2)
        other = mass if rng.random() < 0.5 else spread(0.5, 2)
        return (mass, other), spread(0.3, 3), rng.choice((-1, 1)) * spread(0.3, 3), rng.choice((0.0, 0.5))
    if family == "escape":
        return (spread(0.5, 2), spread(0.5, 2), rng.choice((None, spread(1, 10)))), spread(0.5, 2), spread(0.1, 1)
    raise ValueError(family)


def cases(split):
    """Family, arguments, width range in natural lengths, random seed and tolerance multiplier.

    `dev` was used while writing the rule. `stress` repeats its problems with other seeds and loose tolerances, which
    tempt a rule to stop at a small basis. `final` was scored once, after the rule and the criteria were fixed.
    """
    if split in ("dev", "stress"):
        rng = random.Random(20261226)
        problems = [("ion", (1,)), ("ion", (2,)), ("unit_charges", (1,)), ("unit_charges", (5,))]
        problems += [(f, _random_problem(rng, f)) for f in ("harmonic", "separable", "trap") for _ in range(4)]
        problems += [("escape", _random_problem(rng, "escape")) for _ in range(2)]
        for i, (family, arguments) in enumerate(problems):
            for j, (low, high) in enumerate(RANGES):
                for loose in (1,) if split == "dev" else (3, 10, 30):
                    yield family, arguments, low, high, 10 * i + j + (1 if split == "dev" else 5000 + 1000 * loose), loose
        return
    rng = random.Random(20261227)
    problems = [("ion", (z,)) for z in (3, 4)] + [("unit_charges", (m,)) for m in (2, 3, 10, 20, 50, 200)]
    problems += [(f, _random_problem(rng, f)) for f in ("harmonic", "separable", "trap") for _ in range(12)]
    problems += [("escape", _random_problem(rng, "escape")) for _ in range(6)]
    for i, (family, arguments) in enumerate(problems):
        for j in range(3):
            low = math.exp(rng.uniform(math.log(0.03), math.log(0.6)))
            high = max(4 * low, math.exp(rng.uniform(math.log(2), math.log(50))))
            yield family, arguments, low, high, 1000 + 10 * i + j, 1


def evaluate(case, **settings):
    family, arguments, low, high, seed, loose = case
    energy, length = units(family, arguments)
    tolerance = {"energy": TOLERANCE["energy"] * loose * energy,
                 **dict.fromkeys(tb.DISTANCES, TOLERANCE["distance"] * loose * length)}
    problem, (reference, error) = FAMILIES[family](*arguments)
    judged = [tb.judge(problem, low * length, high * length, tolerance, method, seed=seed, **settings)
              for method in tb.METHODS]
    return [{"case": {"family": family, "arguments": arguments, "r_min_natural": low, "r_max_natural": high,
                      "seed": seed, "tolerance_scale": loose}, "judgement": result, "score": score(result, reference, error)} for result in judged]


def score(result, reference, energy_error=0.0):
    found = {}
    for name, q in result["quantities"].items():
        answer = reference[name]
        if answer is None:
            found[name] = {"reference": None, "outcome": "no_reference"}
            continue
        error = q["value"] - answer
        within = abs(error) <= q["tolerance"]
        if q["verdict"] == "converged":
            outcome = "correct" if within else "false_convergence"
        else:
            outcome = "unclaimed_but_within" if within else "unclaimed_and_off"
        interval = q["interval"]
        found[name] = {"reference": answer if math.isfinite(answer) else "infinite",
                       "error": error if math.isfinite(error) else "infinite", "outcome": outcome,
                       "interval_contains_reference": interval and interval[0] <= answer <= interval[1]}
        if name == "energy":
            found[name]["below_exact"] = error < -(energy_error + q["evidence"]["roundoff"] + 1e-12 * abs(answer))
    return found


def summarize(records):
    table = {}
    for method in tb.METHODS:
        rows = [r for r in records if r["judgement"]["method"] == method]
        table[method] = {"cost": {k: sum(r["judgement"]["cost"][k] for r in rows)
                                  for k in ("solves", "matrix_elements")}}
        for label, names in (("energy", ("energy",)), ("distances", tb.DISTANCES)):
            count = Counter({k: 0 for k in ("correct", "false_convergence", "unclaimed_but_within", "unclaimed_and_off",
                                            "no_reference", "interval_misses")})
            for r in rows:
                for name in names:
                    count[r["score"][name]["outcome"]] += 1
                    count["interval_misses"] += r["score"][name].get("interval_contains_reference") is False
                    count["below_exact"] += r["score"][name].get("below_exact", False)
                    count[r["judgement"]["quantities"][name]["verdict"]] += 1
            table[method][label] = dict(count)
    return {"cases": len(records) // len(tb.METHODS), "methods": table}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "stress", "final"), default="dev")
    parser.add_argument("--output", type=Path, help="New JSON file for every judgement, calculation and score")
    parser.add_argument("--workers", type=int, default=min(12, os.cpu_count() or 1))
    args = parser.parse_args()
    if args.output and args.output.exists():
        parser.error(f"already exists: {args.output}")
    with ProcessPoolExecutor(args.workers) as pool:
        records = [r for rows in pool.map(evaluate, cases(args.split)) for r in rows]
    summary = summarize(records)
    if args.output:
        files = (Path(tb.__file__), Path(__file__), Path(two_body.__file__))
        document = {"format": "think-tank.three-body-benchmark", "version": 1, "split": args.split,
                    "tolerance_natural": TOLERANCE, "python": platform.python_version(),
                    "code_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
                    "summary": summary, "records": records}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(document, stream, ensure_ascii=False, indent=1, allow_nan=False)
    print(json.dumps({"split": args.split, **summary}, indent=1))


if __name__ == "__main__":
    main()

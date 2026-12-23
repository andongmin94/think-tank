"""Compare a larger single basis with width retries on four fixed-nucleus ions.

Do not use this diagnostic to tune or rescore the earlier three-body suite.
"""
from collections import Counter
import json
import sys

import three_body
import _refinement as engine
import dissociation

SEEDS = (11, 29, 47)
LIMITS = {"energy": 0.001, **dict.fromkeys(three_body.tb.DISTANCES, 0.02)}
UNITS = {"energy": "Eh", "distance": "a₀"}


def score(problem, attempts):
    chosen, disputed = engine.select(attempts)
    values = attempts[chosen]["quantities"]
    q = values["energy"]
    noise = q["evidence"]["roundoff"]
    if "energy" in disputed or noise > q["tolerance"]:
        noise = None
    samples = {k: [v["value"], v["tolerance"]] for k, v in values.items()}
    post = dissociation.compare(problem, q["value"], noise, q["verdict"] == "converged", UNITS, samples)
    checks = post["literature"]["checks"]
    passed = engine.passed(values) - disputed
    return {
        "correct": sum(checks[k]["within"] is True for k in passed),
        "false": sum(checks[k]["within"] is False for k in passed),
        "uncertain": sum(checks[k]["within"] is None for k in passed),
        "conflicts": len(disputed), "within": sum(x["within"] is True for x in checks.values()),
        "all_four": int(len(passed) == 4 and all(x["within"] is True for x in checks.values())),
        "energy_passed": int("energy" in passed),
        "binding_supported": int(post["status"] in ("below", "upper_only")),
        "runs": len(attempts), "matrix_elements": sum(a["cost"]["matrix_elements"] for a in attempts),
        "cpu_ns": sum(a["timing"]["cpu_ns"] for a in attempts),
    }


def evaluate(charge, seed, larger_first):
    problem, _ = three_body.ion(charge)
    case = {"bodies": 3, "problem": problem, "r_min": 0.03, "r_max": 25., "tolerance": LIMITS}

    def single():
        outcome, timing = engine.basis.trial({**case, "settings": {"max_basis": 160, "seed": seed}}, "baseline")
        return [{**outcome, "timing": timing}]

    if larger_first:
        larger = single()
    retries = engine.refine({**case, "settings": {"max_basis": 120, "seed": seed}})["attempts"]
    if not larger_first:
        larger = single()
    return {"strict120": score(problem, retries[:1]), "follow120": score(problem, retries),
            "strict160": score(problem, larger)}


def main():
    rows, totals = [], {}
    for i, seed in enumerate(SEEDS):
        for charge in range(1, 5):
            scores = evaluate(charge, seed, (charge + i) % 2 == 0)
            for method, counts in scores.items():
                totals.setdefault(method, Counter()).update(counts)
            rows.append({"charge": charge, "seed": seed, "scores": scores})
            print(f"Z={charge} seed={seed}", file=sys.stderr, flush=True)
    print(json.dumps({"cases": rows, "totals": totals}, allow_nan=False))
    return int(any(t["false"] or t["uncertain"] or t["conflicts"] for t in totals.values()))


if __name__ == "__main__":
    sys.exit(main())

"""Apply the pilot rule to the existing final suites. No account or model is used.

These problems have already been studied. Do not treat this as a new holdout.
The three starting ranges of a three-body problem form a single group.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
import sys

import three_body
import two_body
import _basis_selection as planner


def inputs(item):
    bodies, index, args = item
    if bodies == 2:
        family, level, mu, strength, lo, hi, scale, mix = args
        problem, energy, length = two_body.build(family, level, mu, strength, mix)
        if family == "cornell":
            reference, error = two_body.grid_reference(problem, length)
        else:
            reference, error = two_body.exact(family, level, energy, length), None
        cfg, study = {}, index
        limits = {"rms_radius": two_body.TOLERANCE["rms_radius"] * scale * length,
                  "energy": two_body.TOLERANCE["energy"] * scale * energy}
    else:
        family, params, lo, hi, seed, scale = args
        problem, (reference, error) = three_body.FAMILIES[family](*params)
        energy, length = three_body.units(family, params)
        cfg, study = {"seed": seed}, index // 3
        limits = dict.fromkeys(three_body.tb.DISTANCES, three_body.TOLERANCE["distance"] * scale * length)
        limits["energy"] = three_body.TOLERANCE["energy"] * scale * energy
    case = {"bodies": bodies, "problem": problem, "settings": cfg, "tolerance": limits,
            "r_min": lo * length, "r_max": hi * length}
    row = {"index": index + 1, "problem": study + 1, "family": family}
    return case, row, reference, error


def evaluate(item):
    bodies, index, _ = item
    case, row, reference, error = inputs(item)
    methods = ("baseline", "rule") if index % 2 == 0 else ("rule", "baseline")
    results = {name: planner.trial(case, name) for name in methods}
    score = two_body.score if bodies == 2 else three_body.score
    for method, (result, timing) in results.items():
        scores = score(result, reference, error)
        counts = Counter(s["outcome"] for s in scores.values())
        for key, s in scores.items():
            if s["outcome"] == "no_reference":
                continue
            if s["outcome"] in ("correct", "false_convergence"):
                counts["covered"] += int(s["interval_contains_reference"])
                if not s.get("outcome_certain", True) or (bodies == 3 and key == "energy" and
                        abs(abs(s["error"]) - case["tolerance"][key]) <= error):
                    raise ValueError(f"Uncertain score in {bodies}-body case {index + 1}, {key}")
            counts["inconclusive"] += int(result["quantities"][key]["verdict"] == "inconclusive")
        row[method] = {**counts, "cpu_ns": timing["cpu_ns"], "matrix_elements": result["cost"]["matrix_elements"],
                       "solves": result["cost"]["solves"]}
        if counts["false_convergence"]:
            row[method + "_errors"] = [k for k, s in scores.items() if s["outcome"] == "false_convergence"]
    row["choice"] = results["rule"][0]["decision"]["choice"]
    return row


def compare(workers):
    report = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for bodies, suite in ((2, two_body), (3, three_body)):
            cases = [(bodies, i, args) for i, args in enumerate(suite.cases("final"))]
            rows, totals = [], {"baseline": Counter(), "rule": Counter()}
            for row in pool.map(evaluate, cases):
                rows.append(row)
                for key, counts in totals.items():
                    counts.update(row[key])
                if len(rows) % 25 == 0:
                    print(f"{bodies}-body: {len(rows)}/{len(cases)}", file=sys.stderr, flush=True)
            report[bodies] = {"totals": totals, "cases": rows}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1)
    print(json.dumps(compare(parser.parse_args().workers), indent=2, allow_nan=False))

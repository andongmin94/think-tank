"""Compare the optional native matrix column against the original solver.

Run serially with alternating order. Nothing is sent to a model. Capture all
strict checks before compacting a follow-up and compare their exact JSON.
"""
from collections import Counter
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import sys

import refinement_local as suite
import three_body_fast as fast


def measure(case, accelerated):
    engine = suite.engine
    trial = engine.basis.trial
    rows = []

    def observe(*args, **kwargs):
        result, timing = trial(*args, **kwargs)
        rows.append(result["calculations"])
        return result, timing

    with fast.accelerated() if accelerated else nullcontext():
        engine.basis.trial = observe
        try:
            report = engine.refine(case)
        finally:
            engine.basis.trial = trial
    times = Counter()
    for attempt in report["attempts"]:
        times.update(attempt.pop("timing"))
    payload = json.dumps([report, rows], sort_keys=True, allow_nan=False, separators=(",", ":"))
    return report, hashlib.sha256(payload.encode()).hexdigest(), times


def run():
    inputs = list(suite.cases(suite.SEEDS["check"]))
    results = []
    counts, plain, native = Counter(), Counter(), Counter()
    for bodies, index, params in inputs:
        case, row, reference, error = suite.selection_local.inputs((bodies, index, params))
        if bodies == 3 and index % 2:
            _, digest, timing = measure(case, True)
        report, expected, baseline = measure(case, False)
        if bodies == 3:
            if not index % 2:
                _, digest, timing = measure(case, True)
            if expected != digest:
                raise ValueError(f"Different numbers, decisions, or basis trace for input {index+1}")
        else:
            # Two-body studies have no native column. Charge the same work to both schedules.
            timing = baseline
        attempts = report["attempts"]
        score = suite.score([{**a, "timing": {"cpu_ns": 0}} for a in attempts], case, reference, error)
        del score["cpu_ns"]
        counts.update(score)
        plain.update(baseline)
        native.update(timing)
        results.append({"bodies": bodies, "index": row["index"], "family": row["family"],
                        "trace_sha256": expected, "scores": score, "python": baseline, "fast": timing})
        if (index + 1) % 12 == 0:
            print(f"{bodies}-body {index + 1}/96", file=sys.stderr, flush=True)
    with fast.accelerated():
        hashes = {**suite.refinement.code_hashes(2), **suite.refinement.code_hashes(3)}
    for script in (__file__, suite.__file__, suite.selection_local.__file__, suite.two_body.__file__,
                   suite.three_body.__file__):
        hashes[Path(script).name] = hashlib.sha256(Path(script).read_bytes()).hexdigest()
    return {"inputs_sha256": hashlib.sha256(json.dumps(inputs).encode()).hexdigest(),
            "code_sha256": hashes, "python_version": sys.version, "scores": counts,
            "python": plain, "fast": native, "cases": results}


if __name__ == "__main__":
    print(json.dumps(run(), allow_nan=False))

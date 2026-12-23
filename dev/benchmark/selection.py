"""Small paired comparison of five schedules. All inputs are fixed before scoring.

Each folder is also a regular Think Tank study. `prepare` and `verify` are local.
`run --allow-codex` makes one explicit request per unfinished problem. Stop on error.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import random
import sys
import time

import two_body
import three_body

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import autoresearch
import basis_selection as selection
import convergence
from _publication_files import digest_file, ensure_unlinked
import research
import three_body_convergence

SEED = 3172027
# Deliberately include a short tail and an unnecessarily broad range, in natural length units.
RANGES = ((0.10, 10.0), (0.45, 2.5), (0.02, 35.0))
COUNT = 20


def problems():
    """Twelve two-body and eight three-body problems, generated without looking at any verdicts."""
    rng = random.Random(SEED)
    for i in range(12):
        level, kind = divmod(i, 4)
        family = (*two_body.POTENTIALS, "cornell")[kind]
        mix = rng.uniform(0.5, 2.0) if family == "cornell" else 0.0
        args = family, level, rng.uniform(0.5, 2.0), rng.uniform(0.5, 2.0), mix
        problem, energy, length = two_body.build(*args)
        low, high = RANGES[i % len(RANGES)]
        yield family, args, {"problem": problem, "settings": {"max_basis": 24},
                             "r_min": low * length, "r_max": high * length,
                             "tolerance": {"energy": 1e-4 * energy, "rms_radius": 1e-3 * length},
                             "units": {"energy": "", "rms_radius": ""}}
    for i, family in enumerate(("harmonic", "trap", "separable", "trap", "separable", "harmonic", "harmonic", "trap")):
        args = three_body._random_problem(rng, family)
        problem, _ = three_body.FAMILIES[family](*args)
        energy, length = three_body.units(family, args)
        low, high = RANGES[i % len(RANGES)]
        yield family, args, {"problem": problem, "spatially_symmetric": False,
                             "settings": {**three_body.tb.DEFAULTS, "method": "strict", "seed": SEED + i},
                             "r_min": low * length, "r_max": high * length,
                             "tolerance": {"energy": 1e-3 * energy, "distance": 1e-2 * length},
                             "units": {"energy": "", "distance": ""}}


def _folder(root, i):
    return root / f"case-{i:02d}"


def _code():
    return {p.name: digest_file(p) for p in (Path(__file__), Path(two_body.__file__), Path(three_body.__file__))} | {
        **selection.code_hashes(2), **selection.code_hashes(3)}


def prepare(root):
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise ValueError("Choose a new or empty folder for the twenty problems.")
    protocol = {"seed": SEED, "code_sha256": _code(), "inputs": []}
    for i, (family, _, given) in enumerate(problems(), 1):
        bodies = 2 if "mu" in given["problem"] else 3
        folder = _folder(root, i)
        question = f"{i}번 · {bodies}체 {family}에서 폭 범위에 따라 물리량별 수렴과 계산량이 어떻게 달라지는가?"
        research.initialize(folder / "research.json", argparse.Namespace(
            question=question, hypothesis="", alternative="", plan="", stop_when=""))
        if bodies == 2:
            source = convergence.document(question, **given)
        else:
            source, _ = three_body_convergence.document(question, given)
        path = folder / selection.SOURCES[bodies]
        autoresearch.write_atomic(path, research.serialize(source).encode(), new=True)
        protocol["inputs"].append({"bodies": bodies, "sha256": digest_file(path)})
        print(f"prepared {i}/{COUNT}", file=sys.stderr, flush=True)
    autoresearch.write_atomic(root / "protocol.json", research.serialize(protocol).encode(), new=True)


def _check(root):
    protocol = json.loads((root / "protocol.json").read_bytes())
    if protocol["seed"] != SEED or len(protocol["inputs"]) != COUNT or protocol["code_sha256"] != _code():
        raise ValueError("The frozen protocol or experiment code changed.")
    cases = []
    for i, spec in enumerate(protocol["inputs"], 1):
        folder, bodies = _folder(root, i), spec["bodies"]
        source = folder / selection.SOURCES[bodies]
        ensure_unlinked(source)
        if digest_file(source) != spec["sha256"]:
            raise ValueError(f"Changed source in {folder.name}")
        cases.append((folder, bodies, spec["sha256"]))
    return cases


def run(root, allow_codex, limit):
    pending = [(folder, bodies, stamp) for folder, bodies, stamp in _check(root)
               if not (folder / selection.FILES[bodies]).exists()]
    if allow_codex and (limit is None or len(pending) > limit):
        raise ValueError("Set --max-requests to cover the remaining problems before using Codex.")
    for folder, bodies, stamp in pending:
        print(f"starting {folder.name}", file=sys.stderr, flush=True)
        ensure_unlinked(folder / "research.json")
        with (folder / "research.json").open("rb") as guard:
            autoresearch.lock_project(guard)
            selection.compare(folder, bodies, allow_codex=allow_codex, expected_source=stamp)
        print(f"saved {folder.name}", file=sys.stderr, flush=True)


def _score(bodies, family, args, report):
    case = report["case"]
    if bodies == 2:
        p, e, length = two_body.build(*args)
        if family == "cornell":
            reference, error = two_body.grid_reference(p, length)
        else:
            reference, error = two_body.exact(family, p["level"], e, length), {}
    else:
        _, (reference, uncertainty) = three_body.FAMILIES[family](*args)
        error = {"energy": uncertainty}
    if report["reference"] is not None and any(
            abs(value - reference[name]) > 1e-10 * max(1, abs(value)) for name, value in report["reference"].items()):
        raise ValueError("Independent references disagree")
    results, timing = report["results"], report["timing"]
    solver = two_body.tb if bodies == 2 else three_body.tb
    row = {}
    for method in ("first_small_change", "full_basis", *results):
        if method not in results:
            start, cpu = time.perf_counter_ns(), time.process_time_ns()
            result = solver.judge(case["problem"], case["r_min"], case["r_max"], case["tolerance"], method, **case["settings"])
            measured = {"cpu_ns": time.process_time_ns() - cpu, "elapsed_ns": time.perf_counter_ns() - start, "wait_ns": 0}
        else:
            result, measured = results[method], timing[method]
        counts = Counter()
        for name, q in result["quantities"].items():
            value = reference[name]
            if value is None:
                counts["excluded"] += 1
                continue
            if q["verdict"] == "converged":
                distance = abs(q["value"] - value)
                if abs(distance - q["tolerance"]) <= error.get(name, 0):
                    raise ValueError("Reference uncertainty could change the score")
                counts["correct" if distance <= q["tolerance"] else "false"] += 1
                counts["covered"] += q["interval"][0] <= value <= q["interval"][1]
            else:
                counts[q["verdict"]] += 1
        if method == "codex":
            counts.update(measured.get("usage", {}))
            counts["predicted"] += int(result["observed"]["direction"] == result["decision"]["direction"])
            counts["different_choice"] += int(result["decision"]["choice"] != results["rule"]["decision"]["choice"])
        counts.update({k: measured[k] for k in ("cpu_ns", "elapsed_ns", "wait_ns")})
        counts.update({k: result["cost"][k] for k in ("solves", "matrix_elements")})
        row[method] = dict(counts)
    return row


def verify(root):
    rows, totals, methods = [], {2: {}, 3: {}}, None
    for (folder, bodies, stamp), (family, args, given) in zip(_check(root), problems(), strict=True):
        report = selection.compare(folder, bodies, verify=True, expected_source=stamp)
        if report["case"] != selection._case(bodies, given):
            raise ValueError(f"Input mismatch for {folder.name}")
        if methods is not None and methods != list(report["results"]):
            raise ValueError("Do not mix runs with and without Codex")
        methods = list(report["results"])
        row = _score(bodies, family, args, report)
        for method, counts in row.items():
            totals[bodies].setdefault(method, Counter()).update(counts)
        rows.append({"case": folder.name, "family": family, "bodies": bodies,
                     "sha256": digest_file(folder / selection.FILES[bodies]), "scores": row})
        print(f"verified {folder.name}", file=sys.stderr, flush=True)
    return {"protocol_sha256": digest_file(root / "protocol.json"), "totals": totals, "cases": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "run", "verify"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("root", type=Path)
        if name == "run":
            command.add_argument("--allow-codex", action="store_true")
            command.add_argument("--max-requests", type=int, choices=range(1, COUNT + 1))
    args = parser.parse_args()
    ensure_unlinked(args.root)
    if args.command == "prepare":
        prepare(args.root)
    elif args.command == "run":
        run(args.root, args.allow_codex, args.max_requests)
    else:
        print(research.serialize(verify(args.root)))


if __name__ == "__main__":
    main()

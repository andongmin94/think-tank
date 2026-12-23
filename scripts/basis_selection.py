"""Compare the saved two/three-body solver with a pilot-guided range selection.

Start from an existing convergence study. The candidate selector sees only numeric inputs and
the first two measurements. Neither a saved conclusion nor the research question goes to it.
Run is local unless --allow-codex is given. Verify is always local and never changes a file.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path
import platform
import sys

import _basis_selection as selection
from _publication_files import digest_file, ensure_unlinked
import autoresearch
import convergence
import research
import three_body_convergence

FORMAT = "think-tank.basis-selection"
FILES = {2: "two-body-selection.json", 3: "three-body-selection.json"}
SOURCES = {2: convergence.STATE, 3: three_body_convergence.STATE}


def code_hashes(bodies):
    files = ("_two_body.py", "convergence.py") if bodies == 2 else three_body_convergence.CODE
    return {name: digest_file(Path(__file__).with_name(name)) for name in
            (*files, "basis_selection.py", "_basis_selection.py", "_experiment_choice.py", "_agent_cli.py")}


def _positive(value):
    return type(value) in (int, float) and 0 < value < math.inf


def _case(bodies, given):
    """Rebuild an allowlist even if a study or its unit labels contain arbitrary text."""
    problem, settings = given["problem"], given["settings"]
    lo, hi, tolerance = given["r_min"], given["r_max"], given["tolerance"]
    basis = settings["max_basis"]
    if not (_positive(lo) and _positive(hi) and lo < hi and type(basis) is int):
        raise ValueError("기저 수와 폭 범위를 확인하세요.")
    clean = {"max_basis": basis}
    if bodies == 2:
        problem = {k: problem[k] for k in (*convergence.COEFFICIENTS, "level")}
        selection.two.check_problem(problem)
        if basis not in range(6, 41) or problem["level"] > 3:
            raise ValueError("2체 기저 수는 6~40, 준위는 0~3입니다.")
        limits = {k: tolerance[k] for k in selection.two.QUANTITIES}
    else:
        problem = {k: problem[k] for k in ("masses", "potentials")}
        if not isinstance(problem["masses"], list):
            raise ValueError("세 질량이 필요합니다.")
        selection.three.check_problem(problem)
        three_body_convergence._symmetry(problem, given["spatially_symmetric"])
        if basis not in range(30, 201) or type(settings["seed"]) is not int:
            raise ValueError("3체 기저 수는 30~200, 난수 시드는 정수입니다.")
        clean["seed"] = settings["seed"]
        limits = {"energy": tolerance["energy"], **dict.fromkeys(selection.three.DISTANCES, tolerance["distance"])}
    if not all(map(_positive, limits.values())):
        raise ValueError("허용 오차는 양수여야 합니다.")
    return {"bodies": bodies, "problem": problem, "r_min": lo, "r_max": hi, "tolerance": limits, "settings": clean}


def analytic_reference(case):
    """Independent checks after selection. For coupled springs differentiate E with respect to each k."""
    p = case["problem"]
    if case["bodies"] == 2:
        mu, n = p["mu"], p["level"] + 1
        if p["linear"]:
            return None
        if not p["square"] and p["inverse"] < 0:
            length = -1 / (mu * p["inverse"])
            return {"energy": -mu * p["inverse"]**2 / (2 * n**2),
                    "rms_radius": length * n * math.sqrt((5 * n**2 + 1) / 2)}
        if not p["inverse"] and p["square"] > 0:
            omega = math.sqrt(2 * p["square"] / mu)
            quanta = 2 * p["level"] + 1.5
            return {"energy": quanta * omega, "rms_radius": math.sqrt(quanta / (mu * omega))}
        return None
    pots = p["potentials"]
    if any(pair["inverse"] or pair["linear"] for pair in pots.values()):
        return None
    a, b, c = (1 / m if m else 0 for m in p["masses"])
    k = [pots[name]["square"] for name in selection.three.PAIR_NAMES]
    g = [a + b, a + c, b + c]
    mass_det = a*b + a*c + b*c
    freq_product = 2 * math.sqrt(mass_det * (k[0]*k[1] + k[0]*k[2] + k[1]*k[2]))
    if not freq_product:
        return None
    freq_sum = math.sqrt(2 * math.fsum(x * y for x, y in zip(g, k, strict=True)) + 2 * freq_product)
    lengths = {name: math.sqrt(1.5 * (g[i] + 2 * mass_det * (k[i-1] + k[i-2]) / freq_product) / freq_sum)
               for i, name in enumerate(selection.three.DISTANCES)}
    return {"energy": 1.5 * freq_sum, **lengths}


def _check_baseline(source, result):
    measured = result["quantities"]
    if (len(source["quantities"]) != len(measured)
            or {q["id"] for q in source["quantities"]} != set(measured)
            or len(source["calculations"]) != result["cost"]["solves"]
            or any(q[k] != measured[q["id"]][k] for q in source["quantities"] for k in ("value", "tolerance", "verdict"))):
        raise ValueError("기존 수렴 판정과 재계산이 다릅니다. 원래 결과부터 재검산하세요.")


def compare(project, bodies, *, allow_codex=False, verify=False, expected_source=None):
    source_path = project / SOURCES[bodies]
    path = project / FILES[bodies]
    for file in (project / "research.json", source_path, path):
        ensure_unlinked(file)
    if not verify and path.exists():
        raise FileExistsError(f"기존 {path.name}을 덮어쓰지 않습니다. 비교를 다시 하려면 새 연구를 만드세요.")
    raw = source_path.read_bytes()
    source_hash = hashlib.sha256(raw).hexdigest()
    if expected_source is not None and expected_source != source_hash:
        raise ValueError("연구 결과가 변경되었습니다. 새로고침 후 다시 확인하세요.")
    source = json.loads(raw)
    study = research.read_project(project / "research.json")
    hashes = code_hashes(bodies)
    scripts = ("_two_body.py", "convergence.py") if bodies == 2 else three_body_convergence.CODE
    if (source.get("schema_version") != 1 or source["question"] != study["question"]
            or source["code_sha256"] != {k: hashes[k] for k in scripts}):
        raise ValueError("원래 수렴 검증의 질문, 형식 또는 계산 코드가 다릅니다.")
    case = _case(bodies, source["input"])
    methods = ["baseline", "rule"]
    if verify:
        saved = json.loads(path.read_bytes())
        if (saved.pop("record_sha256") != autoresearch.digest(saved)
                or saved["source_sha256"] != source_hash or saved["code_sha256"] != hashes):
            raise ValueError("비교 기록, 원래 결과 또는 계산 코드가 달라졌습니다.")
        allow_codex = "codex" in saved["results"]
    if allow_codex:
        methods.append("codex")
    results, timing = {}, {}
    for method in methods:
        recorded = saved["results"]["codex"]["decision"] if verify and method == "codex" else None
        result, measured = selection.trial(case, method, project=None if verify else project, recorded=recorded)
        if method == "baseline":
            _check_baseline(source, result)
        results[method] = result
        timing[method] = saved["timing"][method] if verify else measured
    document = {"format": FORMAT, "schema_version": 1, "bodies": bodies, "source_sha256": source_hash,
                "code_sha256": hashes, "python": saved["python"] if verify else platform.python_version(),
                "case": case, "results": results, "timing": timing, "reference": analytic_reference(case)}
    if digest_file(source_path) != source_hash or research.read_project(project / "research.json") != study:
        raise ValueError("비교 중 원래 연구가 변경되었습니다.")
    if verify:
        if autoresearch.digest(document) != autoresearch.digest(saved):
            raise ValueError("다시 계산한 수치 또는 선택 기록이 저장된 내용과 다릅니다.")
    else:
        document["record_sha256"] = autoresearch.digest(document)
        autoresearch.write_atomic(path, research.serialize(document).encode("utf-8"), new=True)
    return document


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "verify"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("project", type=Path)
        command.add_argument("--bodies", type=int, choices=(2, 3), required=True)
        command.add_argument("--source-sha256", help="Require this unchanged convergence result")
        if name == "run":
            command.add_argument("--allow-codex", action="store_true",
                                 help="Send only numeric inputs, pilot measurements and candidates to signed-in Codex once")
    args = parser.parse_args(argv)
    verify = args.command == "verify"
    try:
        ensure_unlinked(args.project / "research.json")
        with (args.project / "research.json").open("rb") as guard:
            autoresearch.lock_project(guard)
            report = compare(args.project, args.bodies, allow_codex=not verify and args.allow_codex,
                             verify=verify, expected_source=args.source_sha256)
        print(json.dumps({"file": str(args.project / FILES[args.bodies]), "verified": verify,
                          "methods": list(report["results"]), "requests": int(not verify and "codex" in report["results"])}))
        return 0
    except (OSError, ValueError, ArithmeticError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        message = str(exc) if not isinstance(exc, FileNotFoundError) else "연구 폴더와 기존 수렴 검증 파일을 확인하세요."
        print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

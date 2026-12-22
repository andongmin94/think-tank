"""Judge a three-body ground state and save it as three-body-convergence.json in a research project.

Standard library only. The file holds no exact answer and no score. `verify` recalculates everything from the saved
conditions and seed without writing. Gaussian widths are not saved because the seed and conditions rebuild them.
"""

import argparse
import json
import math
from pathlib import Path
import platform
import sys

import _three_body as tb
from _publication_files import digest_file, ensure_unlinked
from autoresearch import lock_project, write_atomic
import research

STATE = "three-body-convergence.json"
FORMAT = "think-tank.three-body-convergence"
CODE = ("_three_body.py", "three_body_convergence.py")
LABELS = {"energy": "에너지", **{f"rms_r{n}": f"입자 {n[0]}–{n[1]}의 제곱평균제곱근 거리" for n in tb.PAIR_NAMES}}
NEXT = {
    "changed": "최대 기저 수를 늘리거나 폭 범위를 바꿔 다시 계산하세요.",
    "margin": "최대 기저 수를 늘려 추정 오차를 줄이세요.",
    "budget": "최대 기저 수나 폭 범위를 바꿔 남은 검사를 마치세요.",
    "overlap": "폭 범위를 넓히거나 최대 기저 수를 줄여 다시 계산하세요.",
    "roundoff": "폭 범위를 넓히거나 더 높은 정밀도로 다시 계산하세요.",
}
SCATTERING = " 폭을 넓힐수록 거리가 계속 커지면 세 입자가 묶인 상태가 아닐 수 있습니다."
LIMITATIONS = (
    "정해진 형태의 쌍 퍼텐셜을 쓰는 비상대론적 3체 바닥상태(L = 0) 모형 계산이며 스핀에 의존하는 힘은 없다. "
    "아래쪽 오차와 거리 오차는 계산 조건을 바꿔 얻은 추정이며 참오차를 보장하지 않는다. "
    "에너지의 위쪽 한계는 정확한 산술에서 변분 원리가 보장하고, 배정밀도 반올림은 추정값을 더했다. "
    "에너지가 수렴해도 세 입자가 묶여 있다는 뜻은 아니다. 한 입자가 떠난 뒤 남는 쌍의 에너지보다 낮은지 따로 비교해야 한다."
)


class Unconfirmed(Exception):
    """Another environment took another path, so its numbers can neither confirm nor refute the file."""


def _symmetry(problem, confirmed):
    """State which exchange symmetry the calculation assumes. Three identical particles need the user's word."""
    images = tb.symmetry(problem)
    if len(images) == 6:
        if not confirmed:
            raise ValueError("세 입자가 모두 같습니다. 이 계산은 입자를 바꿔도 그대로인 공간 상태만 다루므로 스핀 1/2인 같은 입자 셋에는 맞지 않습니다. "
                             "대칭인 공간 상태가 맞다면 --spatially-symmetric을 붙이세요.")
        return {"identical_particles": [1, 2, 3], "confirmed_by_user": True,
                "assumption": "세 입자를 서로 바꿔도 공간 상태가 그대로라고 사용자가 지정했다."}
    if confirmed:
        raise ValueError("--spatially-symmetric은 세 입자의 질량과 퍼텐셜이 모두 같을 때만 쓸 수 있습니다.")
    if len(images) == 2:
        pair = next(name for k, name in enumerate(tb.PAIR_NAMES) if images[1][k] == k)
        return {"identical_particles": [int(c) for c in pair], "confirmed_by_user": False,
                "assumption": f"입자 {pair[0]}, {pair[1]}의 질량과 퍼텐셜이 같아, 둘을 바꿔도 그대로인 공간 상태라고 가정했다. "
                              "스핀 1/2인 같은 입자라면 스핀 단일항에 해당한다."}
    return {"identical_particles": [], "confirmed_by_user": False, "assumption": "같은 입자가 없어 교환 대칭을 가정하지 않았다."}


def _error(name, q):
    """One side can be known without the other: an upper bound survives a failed convergence check."""
    noise = q["evidence"]["roundoff"]
    estimate = {"value": q["error_estimate"], "kind": "estimate"} if q["verdict"] == "converged" else None
    if name != "energy":
        return estimate and {"lower": estimate, "upper": dict(estimate),
                             "method": "기저 수, 양쪽 폭 범위, 난수를 바꿀 때 생긴 변화의 합에 안전 계수를 곱하고 반올림 추정을 더했다."}
    if noise > q["tolerance"]:
        return None
    return {"lower": estimate, "upper": {"value": noise, "kind": "bound"},
            "method": "위쪽은 변분 상한에 반올림 추정을 더했다. 아래쪽은 수렴일 때만 조건 변화로 추정한다."}


def _environment():
    return {"python": platform.python_version(), "platform": platform.platform(), "machine": platform.machine()}


def document(question, given):
    """Calculate from the saved input alone. Return the file's content and the judgement behind it."""
    problem, units, tolerance = given["problem"], given["units"], given["tolerance"]
    tb.check_problem(problem)
    symmetry = _symmetry(problem, given["spatially_symmetric"])
    judged = tb.judge(problem, given["r_min"], given["r_max"],
                      {"energy": tolerance["energy"], **dict.fromkeys(tb.DISTANCES, tolerance["distance"])}, **given["settings"])
    rows = judged["calculations"]
    start = [row for row in rows if row["purpose"] == "grow"
             and (row["r_min"], row["r_max"]) == (given["r_min"], given["r_max"])][-1]
    quantities = []
    for name, q in judged["quantities"].items():
        base, compared = q["evidence"]["calculation"], q["evidence"]["compared"]
        notes = {start["index"]: "처음 폭 범위에서 얻은 값"}
        notes.update({index: f"{tb.CHECKS[check]} 검사" for check, index in compared.items()})
        notes[base] = "보고한 값"
        reason, following = dict(q["reason"]), NEXT.get(q["reason"]["code"], "")
        if abs(start[name] - q["value"]) > q["tolerance"]:
            reason["message"] += " 처음 폭 범위에서 얻은 값과는 허용치보다 크게 다릅니다."
        if name != "energy" and reason["code"] == "changed":
            following += SCATTERING
        quantities.append({
            "id": name, "label": LABELS[name], "unit": units["energy" if name == "energy" else "distance"],
            "value": q["value"], "error": _error(name, q), "tolerance": q["tolerance"], "verdict": q["verdict"],
            "reason": reason, "next_step": following,
            "evidence": [{"calculation": f"c{i}", "value": rows[i - 1][name], "note": notes[i]} for i in sorted(notes)]})
    length = f" {units['distance']}".rstrip()
    calculations = [{
        "id": f"c{row['index']}", "label": f"기저 {row['size']}개, 폭 {row['r_min']:.4g}~{row['r_max']:.4g}{length}",
        "conditions": [{"label": "기저 수", "value": str(row["size"])},
                       {"label": "최소 폭", "value": f"{row['r_min']:.6g}{length}"},
                       {"label": "최대 폭", "value": f"{row['r_max']:.6g}{length}"},
                       {"label": "난수 시드", "value": str(row["seed"])}],
        "extends": row["extends"] and f"c{row['extends']}",
        "values": {name: row[name] for name in tb.QUANTITIES}, "roundoff": row["roundoff"],
        "rejected": row["rejected"], "selection": row["selection"], "cost": {"solves": 1}} for row in rows]
    done = all(q["verdict"] == "converged" for q in quantities)
    return {"format": FORMAT, "schema_version": 1, "question": question,
            "status": "completed" if done else "budget_exhausted", "limitations": LIMITATIONS, "symmetry": symmetry,
            "quantities": quantities, "calculations": calculations,
            "budget": {"solves": judged["conditions"]["max_solves"], "max_basis": judged["conditions"]["max_basis"]},
            "cost": judged["cost"], "input": given,
            "code_sha256": {name: digest_file(Path(__file__).with_name(name)) for name in CODE},
            "environment": _environment()}, judged


def run(project, args):
    path = project / STATE
    question = research.read_project(project / "research.json")["question"]
    if path.exists():
        raise FileExistsError(f"기존 파일을 덮어쓸 수 없습니다. {STATE}. 조건을 바꾸려면 새 연구 폴더를 만드세요.")
    masses = [None if m == math.inf else m for m in (args.m1, args.m2, args.m3)]
    potentials = {pair: {term: getattr(args, f"{term}{pair}") for term in tb.TERMS} for pair in tb.PAIR_NAMES}
    result, _ = document(question, {
        "problem": {"masses": masses, "potentials": potentials}, "spatially_symmetric": args.spatially_symmetric,
        "r_min": args.r_min, "r_max": args.r_max,
        "tolerance": {"energy": args.energy_tol, "distance": args.distance_tol},
        "units": {"energy": args.energy_unit, "distance": args.length_unit},
        "settings": {**tb.DEFAULTS, "method": "strict", "max_basis": args.max_basis, "seed": args.seed}})
    write_atomic(path, research.serialize(result).encode("utf-8"), new=True)
    return {"status": result["status"], "verdicts": {q["id"]: q["verdict"] for q in result["quantities"]},
            "assumption": result["symmetry"]["assumption"]}


def _limits(judged):
    """How far a correct file may differ when mathematical functions or sums round differently.

    Either side may be off by its rounding estimate. The eigenvalue iteration stops at a relative energy change of
    1e-13, which leaves an error of about its square root, 3e-7, in the state and so in a distance.
    """
    def slack(name, value):
        return (1e-12 if name == "energy" else 1e-6) * abs(value)

    rows = [{n: 2 * r["roundoff"][n] + slack(n, r[n]) for n in tb.QUANTITIES} for r in judged["calculations"]]
    errors = {}
    for name, q in judged["quantities"].items():
        used = [q["evidence"]["calculation"], *q["evidence"]["compared"].values()]
        # Each change combines two values, and the safety factor multiplies the sum of all changes.
        errors[name] = (2 * judged["conditions"]["safety"] * len(used) * max(rows[i - 1][name] for i in used)
                        + 0.01 * q["evidence"]["roundoff"])
    return rows, errors


def _settle(saved, new, key, limit):
    """Replace a saved number by the new one if they agree within the limit. Everything else must match exactly."""
    a, b = saved[key], new[key]
    if type(a) is float and type(b) is float and abs(a - b) <= limit:
        saved[key] = b


def _reconcile(saved, new, judged):
    rows, errors = _limits(judged)
    for old, fresh, limit in zip(saved["calculations"], new["calculations"], rows, strict=False):
        for name in tb.QUANTITIES:
            _settle(old["values"], fresh["values"], name, limit[name])
            _settle(old["roundoff"], fresh["roundoff"], name, 0.01 * fresh["roundoff"][name])
    for old, fresh in zip(saved["quantities"], new["quantities"], strict=False):
        name = fresh["id"]
        limits = {f"c{i}": row[name] for i, row in enumerate(rows, 1)}
        _settle(old, fresh, "value", max(limits.values()))
        for a, b in zip(old["evidence"], fresh["evidence"], strict=False):
            _settle(a, b, "value", limits[b["calculation"]])
        for side in ("lower", "upper"):
            if old["error"] and fresh["error"] and old["error"][side] and fresh["error"][side]:
                _settle(old["error"][side], fresh["error"][side], "value", errors[name])


def _path_changed(saved, new, judged):
    """Whether rounding could have led to another basis or another decision after equal calculations."""
    for index, (old, fresh) in enumerate(zip(saved["calculations"], new["calculations"], strict=False)):
        if old["selection"] != fresh["selection"]:
            return True
        if old != fresh:
            return index >= 3 and old["conditions"] != fresh["conditions"]  # The first three sizes are never a decision.
    _, errors = _limits(judged)
    for name, q in judged["quantities"].items():
        if any(abs(x - q["tolerance"]) <= errors[name] for x in
               (q["error_estimate"], q["evidence"]["roundoff"], *q["evidence"]["changes"].values())):
            return True
    return len(saved["calculations"]) != len(new["calculations"])


def verify(project):
    saved = json.loads((project / STATE).read_text(encoding="utf-8"))
    if saved.get("format") != FORMAT or type(saved.get("schema_version")) is not int or saved["schema_version"] != 1:
        raise ValueError(f"지원하지 않는 {STATE}입니다.")
    if saved["code_sha256"] != {name: digest_file(Path(__file__).with_name(name)) for name in CODE}:
        raise ValueError("계산 코드가 저장할 때와 다릅니다.")
    new, judged = document(research.read_project(project / "research.json")["question"], saved["input"])
    if saved == new:
        return {"verified": True, "comparison": "exact"}
    same_environment = saved["environment"] == new["environment"]
    if set(saved["environment"]) != set(new["environment"]):
        raise ValueError("계산 환경 기록이 올바르지 않습니다.")
    recorded = ", ".join(map(str, saved["environment"].values()))
    saved["environment"] = new["environment"]
    _reconcile(saved, new, judged)
    if saved == new:
        if same_environment:
            raise ValueError("같은 환경인데 값의 끝자리가 저장된 내용과 다릅니다. 파일이 수정되었거나 CPU가 다를 수 있습니다.")
        return {"verified": True, "comparison": "within_rounding", "saved_environment": recorded}
    if not same_environment and _path_changed(saved, new, judged):
        raise Unconfirmed("계산 환경이 달라 반올림 차이로 다른 기저나 판정 경로가 선택되었습니다. 저장된 내용이 틀렸다는 뜻은 아니지만 맞는지도 확인하지 못했습니다. "
                          f"저장한 환경({recorded})에서 verify를 실행하세요. 이런 일이 잦으면 폭 범위가 너무 좁은지 확인하세요.")
    raise ValueError("다시 계산한 결과가 저장된 내용과 다릅니다.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("run", help=f"Calculate, judge and save {STATE}", allow_abbrev=False)
    start.add_argument("project", type=Path)
    for i in (1, 2, 3):
        start.add_argument(f"--m{i}", type=float, required=True, help=f"Mass of particle {i} (hbar = 1). One may be inf")
    for pair in tb.PAIR_NAMES:
        for term, power in zip(tb.TERMS, ("1/r", "r", "r^2"), strict=True):
            start.add_argument(f"--{term}{pair}", type=float, default=0.0,
                               help=f"Coefficient of {power} between particles {pair[0]} and {pair[1]}")
    for name, meaning in (("r-min", "Smallest Gaussian width"), ("r-max", "Largest Gaussian width"),
                          ("energy-tol", "Absolute energy tolerance"),
                          ("distance-tol", "Absolute tolerance of the three rms distances")):
        start.add_argument(f"--{name}", type=float, required=True, help=meaning)
    start.add_argument("--energy-unit", default="")
    start.add_argument("--length-unit", default="")
    start.add_argument("--max-basis", type=int, default=tb.DEFAULTS["max_basis"], choices=range(30, 201), metavar="30-200")
    start.add_argument("--seed", type=int, default=tb.DEFAULTS["seed"], help="Seed of the random basis")
    start.add_argument("--spatially-symmetric", action="store_true",
                       help="Confirm that a symmetric spatial state is right for three identical particles")
    commands.add_parser("verify", help="Recalculate without writing").add_argument("project", type=Path)
    args = parser.parse_args(argv)
    code = 2
    try:
        for name in ("research.json", STATE):
            ensure_unlinked(args.project / name)
        with (args.project / "research.json").open("rb") as guard:
            lock_project(guard)
            result = run(args.project, args) if args.command == "run" else verify(args.project)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, Unconfirmed) as exc:
        message = str(exc)
        if isinstance(exc, FileNotFoundError):
            message = f"{Path(exc.filename or '').name} 파일이 없습니다. research.py init으로 연구를 만든 뒤 run, verify 순서로 실행하세요."
        found = {"error": message}
        if isinstance(exc, Unconfirmed):
            code, found = 3, {"unconfirmed": message}
        sys.stderr.write(json.dumps(found, ensure_ascii=False) + "\n")
        return code
    print(json.dumps({"file": str(args.project / STATE), **result}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Judge a two-body S-state calculation and save it as convergence.json in a research project.

Standard library only. The file holds no exact answer and no score. `verify` recalculates
everything from the saved conditions without writing.
"""

import argparse
import json
from pathlib import Path
import platform
import sys

import _two_body as tb
from _publication_files import digest_file, ensure_unlinked
from autoresearch import lock_project, write_atomic
import research

STATE = "convergence.json"
COEFFICIENTS = ("mu", "inverse", "linear", "square")
LABELS = {"energy": "에너지", "rms_radius": "제곱평균제곱근 반지름"}
NEXT = {
    "changed": "최대 기저 수를 늘리거나 폭 범위를 바꿔 다시 계산하세요.",
    "margin": "최대 기저 수를 늘려 추정 오차를 줄이세요.",
    "budget": "계산 한도를 늘려 남은 검사를 마치세요.",
    "overlap": "폭 간격을 넓히거나 기저 수를 줄여 다시 계산하세요.",
    "roundoff": "폭 간격을 넓히거나 더 높은 정밀도로 다시 계산하세요.",
}
LIMITATIONS = (
    "정해진 형태의 퍼텐셜을 쓰는 2체 S파 모형 계산이다. 아래쪽 오차와 반지름 오차는 계산 조건을 바꿔 얻은 추정이며 참오차를 보장하지 않는다. "
    "에너지의 위쪽 한계는 정확한 산술에서 변분 원리가 보장하고, 배정밀도 반올림은 추정값을 더했다."
)


def _error(name, q):
    """One side can be known without the other: an upper bound survives a failed convergence check."""
    noise = q["evidence"]["roundoff"]
    estimate = {"value": q["error_estimate"], "kind": "estimate"} if q["verdict"] == "converged" else None
    if name != "energy":
        return estimate and {"lower": estimate, "upper": dict(estimate),
                             "method": "기저 수와 양쪽 폭 범위를 바꿀 때 생긴 변화의 합에 안전 계수를 곱하고 반올림 추정을 더했다."}
    if noise > q["tolerance"]:
        return None
    return {"lower": estimate, "upper": {"value": noise, "kind": "bound"},
            "method": "위쪽은 변분 상한에 반올림 추정을 더했다. 아래쪽은 수렴일 때만 조건 변화로 추정한다."}


def document(question, problem, r_min, r_max, tolerance, units, settings):
    judged = tb.judge(problem, r_min, r_max, tolerance, **settings)
    rows = judged["calculations"]
    start = [row for row in rows if row["purpose"] == "grow" and (row["r_min"], row["r_max"]) == (r_min, r_max)][-1]
    quantities = []
    for name, q in judged["quantities"].items():
        base, compared = q["evidence"]["calculation"], q["evidence"]["compared"]
        notes = {start["index"]: "처음 폭 범위에서 얻은 값"}
        notes.update({index: f"{tb.CHECKS[check]} 검사" for check, index in compared.items()})
        notes[base] = "보고한 값"
        reason = dict(q["reason"])
        if abs(start[name] - q["value"]) > q["tolerance"]:
            reason["message"] += " 처음 폭 범위에서 얻은 값과는 허용치보다 크게 다릅니다."
        quantities.append({
            "id": name, "label": LABELS[name], "unit": units[name], "value": q["value"], "error": _error(name, q),
            "tolerance": q["tolerance"], "verdict": q["verdict"], "reason": reason,
            "next_step": NEXT.get(q["reason"]["code"], ""),
            "evidence": [{"calculation": f"c{i}", "value": rows[i - 1][name], "note": notes[i]} for i in sorted(notes)]})
    done = all(q["verdict"] == "converged" for q in quantities)
    length = f" {units['rms_radius']}".rstrip()
    calculations = [{
        "id": f"c{row['index']}", "label": f"기저 {row['size']}개, 폭 {row['r_min']:.4g}~{row['r_max']:.4g}{length}",
        "conditions": [{"label": "기저 수", "value": str(row["size"])},
                       {"label": "최소 폭", "value": f"{row['r_min']:.6g}{length}"},
                       {"label": "최대 폭", "value": f"{row['r_max']:.6g}{length}"},
                       {"label": "독립 방향 수", "value": str(row["kept"])}],
        "cost": {"solves": 1}} for row in rows]
    return {"schema_version": 1, "question": question, "status": "completed" if done else "budget_exhausted",
            "limitations": LIMITATIONS, "quantities": quantities, "calculations": calculations,
            "budget": {"solves": judged["conditions"]["max_solves"], "max_basis": judged["conditions"]["max_basis"]},
            "input": {"problem": problem, "r_min": r_min, "r_max": r_max, "tolerance": tolerance, "units": units,
                      "settings": settings},
            "code_sha256": {name: digest_file(Path(__file__).with_name(name)) for name in ("_two_body.py", "convergence.py")},
            "python": platform.python_version()}


def run(project, args):
    path = project / STATE
    problem = {**{k: getattr(args, k) for k in COEFFICIENTS}, "level": args.level}
    question = research.read_project(project / "research.json")["question"]
    if path.exists():
        raise FileExistsError(f"기존 파일을 덮어쓸 수 없습니다. {STATE}. 조건을 바꾸려면 새 연구 폴더를 만드세요.")
    result = document(question, problem, args.r_min, args.r_max,
                      {"energy": args.energy_tol, "rms_radius": args.radius_tol},
                      {"energy": args.energy_unit, "rms_radius": args.length_unit}, {"max_basis": args.max_basis})
    write_atomic(path, research.serialize(result).encode("utf-8"), new=True)
    return {"status": result["status"], "verdicts": {q["id"]: q["verdict"] for q in result["quantities"]}}


def verify(project):
    saved = json.loads((project / STATE).read_text(encoding="utf-8"))
    if type(saved.get("schema_version")) is not int or saved["schema_version"] != 1:
        raise ValueError("지원하지 않는 convergence.json입니다.")
    given = saved["input"]
    result = document(research.read_project(project / "research.json")["question"], given["problem"], given["r_min"],
                      given["r_max"], given["tolerance"], given["units"], given["settings"])
    if saved["code_sha256"] != result["code_sha256"]:
        raise ValueError("계산 코드가 저장할 때와 다릅니다.")
    if {**saved, "python": None} != {**result, "python": None}:
        raise ValueError("다시 계산한 결과가 저장된 내용과 다릅니다.")
    return {"verified": True}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("run", help="Calculate, judge and save convergence.json", allow_abbrev=False)
    start.add_argument("project", type=Path)
    start.add_argument("--mu", type=float, required=True, help="Reduced mass (hbar = 1)")
    for name, term in (("inverse", "1/r"), ("linear", "r"), ("square", "r^2")):
        start.add_argument(f"--{name}", type=float, default=0.0, help=f"Coefficient of {term} in the potential, for example --{name}=-0.5"
                           if name == "inverse" else f"Coefficient of {term} in the potential")
    start.add_argument("--level", type=int, default=0, help="Radial excitation, counted from 0")
    for name, meaning in (("r-min", "Smallest Gaussian width"), ("r-max", "Largest Gaussian width"),
                          ("energy-tol", "Absolute energy tolerance"), ("radius-tol", "Absolute radius tolerance")):
        start.add_argument(f"--{name}", type=float, required=True, help=meaning)
    start.add_argument("--energy-unit", default="")
    start.add_argument("--length-unit", default="")
    start.add_argument("--max-basis", type=int, default=tb.DEFAULTS["max_basis"], choices=range(6, 41), metavar="6-40")
    commands.add_parser("verify", help="Recalculate without writing").add_argument("project", type=Path)
    args = parser.parse_args(argv)
    try:
        for name in ("research.json", STATE):
            ensure_unlinked(args.project / name)
        with (args.project / "research.json").open("rb") as guard:
            lock_project(guard)
            result = run(args.project, args) if args.command == "run" else verify(args.project)
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError) as exc:
        message = str(exc)
        if isinstance(exc, FileNotFoundError):
            message = f"{Path(exc.filename or '').name} 파일이 없습니다. research.py init으로 연구를 만든 뒤 run, verify 순서로 실행하세요."
        sys.stderr.write(json.dumps({"error": message}, ensure_ascii=False) + "\n")
        return 2
    print(json.dumps({"file": str(args.project / STATE), **result}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

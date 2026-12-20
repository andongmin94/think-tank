"""Start a research question, run a convergence check or verify a saved result."""

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import io
from itertools import pairwise
import json
import math
from pathlib import Path
import sys
import uuid

from _publication_files import digest_file, ensure_unlinked

# Paper Factory reads every point in the project as a u64 size and an f64 value.
MAX_SIZE = 2**64 - 1


def demo(atol: float | None) -> dict:
    """Composite midpoint quadrature with an independent analytic reference."""
    if atol is None:
        atol = 1e-6
    size, limit = 4, 4096
    conditions = {"method": "midpoint", "integrand": "x^2", "interval": [0, 1], "reference": "1/3",
                  "initial_size": size, "factor": 2, "max_size": limit, "atol": atol}
    points, errors = [], []
    while True:
        value = math.fsum(((i + 0.5) / size) ** 2 for i in range(size)) / size
        points.append({"size": size, "value": value})
        # For these dyadic midpoints, subtract before rounding the reference to a float.
        error = abs(3 * value - 1) / 3
        errors.append(error)
        if error <= atol or size == limit:
            break
        size *= 2

    if error <= atol:
        decision = "tolerance_met"
        reason = f"허용치를 충족했습니다(절대오차 {error:.6g} ≤ {atol:g})."
        next_step = "분할을 중단하고 중점법의 이론 오차 1/(12·size²)와 각 단계의 오차를 대조하세요."
    else:
        decision = "budget_reached"
        reason = f"분할 상한에 도달했습니다(절대오차 {error:.6g} > 허용치 {atol:g})."
        next_step = "추가 분할을 중단하고 더 높은 차수의 적분법을 같은 계산 예산으로 비교하세요."
    return {"kind": "demo", "conditions": conditions, "points": points,
            "metrics": {"absolute_errors": errors, "evaluations": sum(p["size"] for p in points)},
            "decision": decision, "conclusion": f"내장 예제 ∫₀¹ x² dx = 1/3 기준, size={size}에서 {reason}",
            "next_step": next_step}


def valid_point(size: object, value: object) -> bool:
    return (type(size) is int and 0 < size <= MAX_SIZE
            and type(value) in (float, int) and math.isfinite(value))


def read_csv(path: Path) -> tuple[list[dict], dict]:
    """Parse and fingerprint the same bytes. No commands or formulas are evaluated."""
    ensure_unlinked(path)
    if not path.is_file():
        raise ValueError(f"Expected a CSV file at {path}")
    data = path.read_bytes()
    rows = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if next(rows, None) != ["size", "value"]:
        raise ValueError("CSV header must be size,value")
    values = {}
    for row in rows:
        if not row:
            continue
        try:
            size_text, value_text = row
            if "_" in size_text or "_" in value_text:
                raise ValueError
            size, value = int(size_text), float(value_text)
            if not valid_point(size, value):
                raise ValueError
        except ValueError as exc:
            raise ValueError(f"CSV line {rows.line_num} requires an integer size in 1..{MAX_SIZE} and a finite value") from exc
        if size in values:
            raise ValueError(f"Duplicate size {size} on CSV line {rows.line_num}")
        values[size] = value
    if not values:
        raise ValueError("CSV must contain at least one data point")
    points = [{"size": size, "value": values[size]} for size in sorted(values)]
    return points, {"path": str(path.absolute()), "sha256": hashlib.sha256(data).hexdigest()}


def analyze_csv(points: list[dict], atol: float | None) -> dict:
    """Screen ordered observations for changes, without estimating an unknown true error."""
    steps = [b["value"] - a["value"] for a, b in pairwise(points)]
    changes = [abs(step) if math.isfinite(step) else None for step in steps]
    next_size = 2 * points[-1]["size"]
    target = f"size={next_size}에서" if next_size <= MAX_SIZE else "현재 범위 안의 다른 크기에서"
    if len(points) < 3:
        decision = "insufficient"
        reason = f"자료가 {len(points)}개여서 두 번의 변화를 비교할 수 없습니다."
        next_step = f"{target} 같은 조건으로 측정해 서로 다른 크기를 3개 이상 확보하세요."
    elif None in changes:
        decision = "overflow"
        reason = "인접 차이가 부동소수점 표현 범위를 넘습니다."
        next_step = "값의 단위를 조정한 뒤 전체 표를 다시 분석하세요."
    elif min(steps) < 0 < max(steps):
        decision = "oscillating"
        reason = "크기를 늘리면서 값의 변화 방향이 바뀌었습니다."
        next_step = "방향이 바뀐 구간에서 같은 크기로 반복 측정해 수치 진동과 측정 잡음을 구분하세요."
    elif any(new >= old and new > 0 for old, new in pairwise(changes)):
        decision = "unstable"
        reason = "인접 변화량이 줄지 않은 구간이 있습니다."
        next_step = "크기 간격과 고정 조건을 점검하고 변화량이 줄지 않은 구간을 더 촘촘히 측정하세요."
    elif changes[-1] == 0:
        decision = "plateau"
        reason = "마지막 두 값이 같습니다."
        next_step = "출력 자릿수와 계산 정밀도를 높여 반올림 때문에 같아 보이는지 확인하세요."
    elif atol is not None and max(changes[-2:]) <= atol:
        decision = "check_reference"
        reason = f"마지막 두 절대 변화량이 모두 허용치 {atol:g} 이하입니다."
        next_step = "크기 증가는 보류하고 독립적인 기준값이나 다른 계산법으로 편향을 점검하세요."
    else:
        decision = "refine"
        reason = f"최근 두 절대 변화량은 {changes[-2]:.6g}에서 {changes[-1]:.6g}로 감소했습니다."
        if atol is not None:
            reason += f" 두 번 연속 허용치 {atol:g} 이하라는 조건을 충족하지 못했습니다."
        next_step = f"예산이 허용하면 {target} 같은 조건으로 측정해 감소 추세를 다시 확인하세요."

    return {"kind": "csv", "conditions": {"method": "adjacent_absolute_change", "order": "size", "atol": atol},
            "points": points, "metrics": {"absolute_changes": changes}, "decision": decision,
            "conclusion": f"{reason} 인접 변화만으로 참오차나 수렴을 확정할 수 없습니다.", "next_step": next_step}


def read_project(path: Path) -> dict:
    project = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(project, dict) or type(project.get("schema_version")) is not int
            or project["schema_version"] != 1 or not isinstance(project.get("question"), str)
            or not project["question"].strip() or not isinstance(project.get("hypothesis"), str)
            or not isinstance(project.get("runs"), list)
            or project.get("status") != ("completed" if project["runs"] else "ready")):
        raise ValueError("Invalid or unsupported research.json. Expected a version 1 research project")
    ids = set()
    for run in project["runs"]:
        if (not isinstance(run, dict) or run.get("kind") not in ("csv", "demo")
                or not all(isinstance(run.get(k), str) and run[k].strip() for k in ("id", "conclusion", "next_step"))
                or run["id"] in ids or not isinstance(run.get("points"), list) or not run["points"]):
            raise ValueError("Invalid or duplicate run in research.json")
        ids.add(run["id"])
        for point in run["points"]:
            if not isinstance(point, dict) or not valid_point(point.get("size"), point.get("value")):
                raise ValueError("Invalid point in research.json")
    return project


def serialize(project: dict) -> str:
    return json.dumps(project, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def initialize(path: Path, args: argparse.Namespace) -> dict:
    if not args.question.strip():
        raise ValueError("Question must contain text")
    project = {"schema_version": 1, "question": args.question, "hypothesis": args.hypothesis,
               "status": "ready", "runs": []}
    for key in ("alternative", "plan", "stop_when"):
        if value := getattr(args, key):
            project[key] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    if any(path.parent.iterdir()):
        raise ValueError("Choose a new or empty project directory")
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(serialize(project))
    return {"status": "ready"}


def append_run(path: Path, args: argparse.Namespace) -> dict:
    # One writer from read through replace, even when the app and CLI share a project.
    pending = path.with_name(".research.json.tmp")
    stream = pending.open("x", encoding="utf-8", newline="\n")
    try:
        with stream:
            project = read_project(path)
            if args.demo:
                result = demo(args.atol)
            else:
                points, source = read_csv(args.input)
                result = {**analyze_csv(points, args.atol), "input": source}
            run = {"id": uuid.uuid4().hex, "created_at": datetime.now(timezone.utc).isoformat(),
                   "python": sys.version.split()[0], "platform": sys.platform,
                   "code_sha256": digest_file(Path(__file__)), **result}
            project["runs"].append(run)
            project["status"] = "completed"
            stream.write(serialize(project))
        pending.replace(path)
    except BaseException:
        pending.unlink(missing_ok=True)
        raise
    return {"status": "completed", "id": run["id"], "decision": run["decision"]}


def verify(path: Path, run_id: str | None, source: Path | None) -> dict:
    runs = read_project(path)["runs"]
    run = next((r for r in reversed(runs) if run_id is None or r["id"] == run_id), None)
    if run is None:
        raise ValueError("No matching run")
    if run.get("code_sha256") != digest_file(Path(__file__)):
        raise ValueError("Analyzer SHA-256 differs from the recorded version")
    atol = run["conditions"]["atol"]
    if run["kind"] == "demo":
        if source is not None:
            raise ValueError("A demo has no CSV input")
        result = demo(atol)
    else:
        points = run["points"]
        if source is not None:
            points, metadata = read_csv(source)
            if metadata["sha256"] != run["input"]["sha256"]:
                raise ValueError("Input SHA-256 differs from the recorded CSV")
        result = analyze_csv(points, atol)
    if any(run.get(key) != value for key, value in result.items()):
        raise ValueError("Recalculated result differs from the saved run")
    return {"id": run["id"], "verified": True, "csv_file_checked": source is not None}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Start in a new or empty folder")
    init.add_argument("project", type=Path)
    init.add_argument("--question", required=True)
    init.add_argument("--hypothesis", default="")
    init.add_argument("--alternative", help="Competing explanation")
    init.add_argument("--plan", help="Observations, controls and comparison")
    init.add_argument("--stop-when", help="Decision rule and budget")
    run = commands.add_parser("run", help="Append a convergence check", allow_abbrev=False)
    run.add_argument("project", type=Path)
    choice = run.add_mutually_exclusive_group(required=True)
    choice.add_argument("--demo", action="store_true", help="Integrate x^2 on [0,1] by the midpoint rule")
    choice.add_argument("--input", type=Path, help="UTF-8 CSV with header size,value")
    run.add_argument("--atol", type=float, help="Absolute tolerance for demo error (default 1e-6) or CSV changes")
    check = commands.add_parser("verify", help="Recalculate a saved result without appending")
    check.add_argument("project", type=Path)
    check.add_argument("--run-id", help="Defaults to the last run")
    check.add_argument("--input", type=Path, help="Also compare the original CSV bytes and points")
    args = parser.parse_args(argv)
    path = args.project / "research.json"
    try:
        ensure_unlinked(path)
        if args.command == "init":
            result = initialize(path, args)
        elif args.command == "run":
            if args.atol is not None and (not math.isfinite(args.atol) or args.atol <= 0):
                raise ValueError("--atol must be positive and finite")
            result = append_run(path, args)
        else:
            result = verify(path, args.run_id, args.input)
    except (OSError, ValueError, csv.Error, OverflowError, TypeError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps({"file": str(path), **result}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

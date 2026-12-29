"""Run or independently reproduce a local batch. Only verified results can produce a manuscript table.

A folder holds a numeric model.json and inputs/*.json in the existing convergence input format.
The time limit applies to extra checks. A running solve is never interrupted mid-calculation.
"""
import argparse
from contextlib import nullcontext
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
import time

import _basis_budget as budget
import _basis_policy as policy
import _basis_retry as retry
from _publication_files import digest_file, ensure_unlinked
import autoresearch
import basis_selection as base

REPORT = "basis-queue.json"
FORMAT = "think-tank.basis-queue.v1"


def code_hashes(bodies):
    files = ("basis_queue.py", "_basis_budget.py", "_basis_retry.py", "_basis_policy.py", "_refinement.py",
             "autoresearch.py", "research.py", "_research_models.py", "_publication_files.py")
    return {**base.code_hashes(bodies), **{n: digest_file(Path(__file__).with_name(n)) for n in files}}


def _read(path, limit):
    ensure_unlinked(path)
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"일반 JSON 파일과 크기를 확인하세요. {path.name}")
    raw = path.read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def inputs(folder, bodies):
    data = folder / "inputs"
    ensure_unlinked(data)
    model, digest = _read(folder / "model.json", policy.MAX_BYTES)
    budget.validate(model, bodies)
    files, cases = [], []
    for path in sorted(data.glob("*.json"), key=lambda p: p.name):
        doc, stamp = _read(path, 4 * 1024**2)
        given = doc.get("input", doc)
        if bodies == 3 and type(given.get("spatially_symmetric")) is not bool:
            raise ValueError("각 3체 입력에 공간 대칭 확인 여부를 명시하세요.")
        case = base._case(bodies, given)
        solver = base.selection.two if bodies == 2 else base.selection.three
        expected = {**solver.DEFAULTS, **case["settings"], "method": "strict"}
        if any(k not in expected or expected[k] != v for k, v in given["settings"].items()):
            raise ValueError(f"기본 교차검산과 다른 계산 설정이 있습니다. {path.name}")
        if policy._regime(case) not in model["initial"]["regimes"]:
            raise ValueError(f"학습 범위를 벗어난 계산 조건입니다. {path.name}")
        files.append({"file": path.name, "sha256": stamp})
        cases.append(case)
    if not files:
        raise ValueError("inputs 폴더에 계산할 조건 JSON이 없습니다.")
    return model, cases, {"model_sha256": digest, "inputs": files, "code_sha256": code_hashes(bodies)}


def _ns(v):
    if type(v) is not int or v < 0:
        raise ValueError("측정 시간을 확인하세요.")
    return v


def run(cases, model, limit_ns, mode, saved=None):
    """The same replay path recomputes each decision. Reuse clocks only, never saved solver results."""
    _ns(limit_ns)
    rows = []
    for i, case in enumerate(cases):
        row = budget.begin(case, model)
        if saved is not None:
            for key in ("initial_ns", "elapsed_ns"):
                row[key] = _ns(saved["rows"][i][key])
        if row["initial_ns"] > row["elapsed_ns"]:
            raise ValueError("첫 검산 시간이 전체보다 깁니다.")
        rows.append(row)
    return dispatch(cases, rows, limit_ns, mode, saved)


def dispatch(cases, rows, limit_ns, mode, saved=None):
    """Finish measured first passes in priority order. Mutates only rows admitted to a retry."""
    start = time.perf_counter_ns()
    queue = budget.order(rows, mode)
    sort_ns = time.perf_counter_ns() - start if saved is None else _ns(saved["sort_ns"])
    spent, admitted = 0, []
    for i in queue:
        if spent >= limit_ns:
            break
        row = rows[i]
        key = row["offer"]["choice"]
        attempt, selected, timing = retry.timed_check(cases[i], row["first"], key)
        if saved is not None:
            timing = saved["rows"][i]["timing"]
        if (set(timing) != {"elapsed_ns", "cpu_ns", "wait_ns"} or _ns(timing["wait_ns"]) != 0
                or _ns(timing["elapsed_ns"]) == 0):
            raise ValueError("추가 검산 시간 또는 외부 대기 기록에 오류가 있습니다.")
        _ns(timing["cpu_ns"])
        spent += timing["elapsed_ns"]
        # A late result cannot earn a new acceptance. Its conflicts still invalidate old ones.
        late = spent > limit_ns
        row.update(retry=attempt, timing=timing, selected=0 if late else selected["selected"],
                   conflicts=selected["conflicts"], late=late)
        admitted.append(i)
    return {"limit_ns": limit_ns, "mode": mode, "sort_ns": sort_ns, "extra_ns": spent, "attempted": admitted,
            "rows": rows, "elapsed_ns": sum(x["elapsed_ns"] for x in rows) + sort_ns + spent}


def final(row):
    if "retry" in row and (row["selected"] or row["conflicts"]):
        return retry.select(row["first"], row["retry"])["quantities"]
    return row["first"]["quantities"]


def summary(result):
    rows = result["rows"]
    first = sum(len(retry.held(row["first"])) for row in rows)
    unresolved = sum(q["verdict"] != "converged" for row in rows for q in final(row).values())
    return {"count": len(rows), "first_held": first, "held": unresolved, "retried": len(result["attempted"]),
            "conflicts": sum(len(r.get("conflicts", [])) for r in rows),
            "elapsed_ns": result["elapsed_ns"], "extra_ns": result["extra_ns"], "limit_ns": result["limit_ns"]}


def table(report):
    """All free-form user text, including file names and units, stays outside the article."""
    result = report["result"]
    s = summary(result)
    out = [f"# {report['bodies']}체 조건별 검산 결과", "",
           f"입력 {s['count']}개 중 {s['retried']}개를 한 번 더 검산했다. "
           f"보류한 물리량은 {s['first_held']}개에서 {s['held']}개로 바뀌었다. "
           f"충돌한 {s['conflicts']}개는 채택하지 않았다.",
           f"계산과 선택에는 {s['elapsed_ns']/1e9:.4f}초가 걸렸다. "
           f"추가 검산은 예산 {s['limit_ns']/1e9:.4f}초 중 {s['extra_ns']/1e9:.4f}초를 사용했다."]
    if s["extra_ns"] > s["limit_ns"]:
        out.append("마지막 계산이 남은 시간을 넘겨 새 수렴값을 채택하지 않았다.")
    out += ["", "수렴은 수치 검사에 따른 판정이다. 독립 기준값으로 확인한 정답 수와 연구자의 작업시간은 따로 측정해야 한다.",
            "입력 순서는 파일 이름순이다. 각 입력의 단위와 물리 가정을 확인한다.", "",
            "| 입력 | 물리량 | 첫 판정 | 최종 판정 | 채택값 | 허용 오차 | 경험적 구간 |",
            "| --- | --- | --- | --- | ---: | ---: | --- |"]
    labels = {"energy": "에너지", "rms_radius": "반지름", "rms_r12": "거리 12",
              "rms_r13": "거리 13", "rms_r23": "거리 23"}
    for i, row in enumerate(result["rows"], 1):
        for name, q in final(row).items():
            before = "수렴" if row["first"]["quantities"][name]["verdict"] == "converged" else "보류"
            value = interval = "—"
            verdict = "충돌" if name in row.get("conflicts", []) else "보류"
            if q["verdict"] == "converged":
                value, verdict = str(q["value"]), "수렴"
                interval = " ~ ".join(map(str, q["interval"]))
            out.append(f"| {i} | {labels[name]} | {before} | {verdict} | {value} | {q['tolerance']} | {interval} |")
    out += ["", "## 재현 정보", "", f"- 입력과 판정 기록 `{report['record_sha256']}`",
            f"- 검산 모형 `{report['model_sha256']}`",
            f"- 추가 검산 순서 `{result['mode']}`", ""]
    return "\n".join(out)


def execute(folder, bodies, *, verify=False, limit_ns=0, mode="rate"):
    """Pin all inputs in both directions and never replace an existing result."""
    dest = folder / REPORT
    ensure_unlinked(dest)
    if not verify and dest.exists():
        raise FileExistsError("기존 묶음 결과를 덮어쓰지 않습니다. 재현을 선택하세요.")
    model, cases, manifest = inputs(folder, bodies)
    header = {"format": FORMAT, "bodies": bodies, **manifest}
    stored = None
    if verify:
        raw = dest.read_bytes()
        report = json.loads(raw)
        stamp = report.pop("record_sha256")
        if stamp != autoresearch.digest(report) or any(report[k] != val for k, val in header.items()):
            raise ValueError("저장한 입력, 계산 코드, 모형 또는 판정 기록이 달라졌습니다.")
        stored = report["result"]
        limit_ns, mode = stored["limit_ns"], stored["mode"]
    result = run(cases, model, limit_ns, mode, saved=stored)
    doc = {**header, "python": report["python"] if verify else platform.python_version(), "result": result}
    doc["record_sha256"] = autoresearch.digest(doc)
    if inputs(folder, bodies)[2] != manifest:
        raise ValueError("계산 중 원본이나 도구가 바뀌었습니다.")
    ensure_unlinked(dest)
    if verify:
        if doc["record_sha256"] != stamp or dest.read_bytes() != raw:
            raise ValueError("예측, 추가 검산 순서 또는 물리량을 재현하지 못했습니다.")
    else:
        data = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        with dest.open("xb") as stream:
            stream.write(data)
    return doc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--fast", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "verify", "fit"):
        cmd = sub.add_parser(name, allow_abbrev=False)
        cmd.add_argument("path", type=Path)
        cmd.add_argument("--bodies", choices=(2, 3), type=int, required=True)
        if name == "run":
            cmd.add_argument("--budget-seconds", type=float, required=True)
            cmd.add_argument("--order", choices=budget.ORDERS, default="rate")
        elif name == "fit":
            cmd.add_argument("--initial", type=Path, required=True)
            cmd.add_argument("--method", choices=("fixed", "learned"), required=True)
            cmd.add_argument("--leaf", type=int, required=True)
            cmd.add_argument("--min-rate", type=float, required=True)
            cmd.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.fast and (args.bodies != 3 or args.command == "fit"):
            raise ValueError("--fast는 3체 계산 전용입니다.")
        if args.command == "fit":
            initial, _ = _read(args.initial, policy.MAX_BYTES)
            ensure_unlinked(args.path)
            ensure_unlinked(args.output)
            with args.path.open(encoding="utf-8-sig") as stream:
                records = [json.loads(x) for x in stream]
            model = budget.train(initial, args.method, records, leaf=args.leaf)
            model["min_rate"] = args.min_rate
            budget.validate(model, args.bodies)
            data = json.dumps(model, allow_nan=False, separators=(",", ":")).encode()
            if len(data) > policy.MAX_BYTES:
                raise ValueError("학습한 모형이 8 MiB를 넘었습니다.")
            with args.output.open("xb") as stream:
                stream.write(data)
            print(json.dumps({"examples": len(records), "sha256": hashlib.sha256(data).hexdigest()}))
            return 0
        fast = nullcontext()
        if args.fast:
            import three_body_fast
            fast = three_body_fast.accelerated()
        verify = args.command == "verify"
        seconds = 0 if verify else args.budget_seconds
        if not 0 <= seconds < math.inf:
            raise ValueError("추가 검산 시간은 0 이상의 유한한 초 단위 값이어야 합니다.")
        with fast:
            doc = execute(args.path, args.bodies, verify=verify, limit_ns=round(seconds * 1e9),
                          mode="rate" if verify else args.order)
        reply = {**summary(doc["result"]), "record_sha256": doc["record_sha256"],
                 "file_sha256": digest_file(args.path / REPORT), "verified": verify}
        if verify:
            reply["markdown"] = table(doc)
        print(json.dumps(reply, allow_nan=False))
        return 0
    except (OSError, ImportError, ArithmeticError, ValueError, TypeError, KeyError, IndexError,
            AttributeError, RecursionError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

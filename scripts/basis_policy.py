"""Fit, apply or compare a numeric width policy. Network access is off by default.

Run on a saved convergence study to compare four methods. Solve handles one
standalone settings object without running the other methods. A replay derives
every numerical judgment again, including the forest choice, without a request.
"""

import argparse
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import platform
import sys

import _basis_policy as policy
from _publication_files import digest_file, ensure_unlinked
import autoresearch
import basis_selection as base
import research


FORMAT = "think-tank.basis-policy"


def read_model(path, bodies):
    ensure_unlinked(path)
    if not path.is_file() or path.stat().st_size > policy.MAX_BYTES:
        raise ValueError("8 MiB 이하의 폭 선택 모형 JSON을 지정하세요.")
    model = json.loads(path.read_bytes())
    policy.validate(model, bodies)
    return model


def code_hashes(bodies):
    return {**base.code_hashes(bodies), **{name: digest_file(Path(__file__).with_name(name)) for name in
            ("basis_policy.py", "_basis_policy.py", "research.py", "autoresearch.py", "_publication_files.py")}}


def compare(project, bodies, *, model=None, probe=False, verify=False, source_sha256=None):
    src = project / base.SOURCES[bodies]
    dest = project / base.FILES[bodies]
    metadata = project / "research.json"
    for path in (metadata, src, dest):
        ensure_unlinked(path)
    if not verify and dest.exists():
        raise FileExistsError(f"기존 {dest.name}을 덮어쓰지 않습니다.")
    if verify and (probe or model is not None):
        raise ValueError("재현은 저장한 모형과 선택만 사용합니다.")
    project_info = research.read_project(metadata)
    raw = src.read_bytes()
    source = json.loads(raw)
    stamp = hashlib.sha256(raw).hexdigest()
    hashes = code_hashes(bodies)
    names = ("_two_body.py", "convergence.py") if bodies == 2 else base.three_body_convergence.CODE
    if (source.get("schema_version") != 1 or source["question"] != project_info["question"]
            or (source_sha256 is not None and source_sha256 != stamp)
            or source["code_sha256"] != {k: hashes[k] for k in names}):
        raise ValueError("원본 수렴 결과, 분석 도구 또는 질문이 다릅니다.")
    case = base._case(bodies, source["input"])
    if verify:
        saved = json.loads(dest.read_bytes())
        if (saved.pop("record_sha256") != autoresearch.digest(saved) or saved["format"] != FORMAT
                or saved["source_sha256"] != stamp or saved["code_sha256"] != hashes):
            raise ValueError("모형 비교 기록, 원본 또는 계산 코드가 달라졌습니다.")
        model = saved["model"]
        probe = saved["probe"]
        if type(probe) is not bool:
            raise ValueError("비교 기록의 호출 조건이 잘못됐습니다.")
    policy.validate(model, bodies)
    results, timing = {}, {}

    def unchanged():
        if digest_file(src) != stamp or research.read_project(metadata) != project_info:
            raise ValueError("비교하는 동안 원본 연구가 바뀌었습니다.")

    for method in ("baseline", "rule", "fixed", "learned"):
        if method in ("baseline", "rule"):
            result, duration = base.selection.trial(case, method)
        else:
            result, duration = policy.trial(case, model, method)
        if method == "baseline":
            base._check_baseline(source, result)
        results[method], timing[method] = result, duration
    if probe:
        unchanged()
        replay = saved["results"].get("codex", {}).get("decision") if verify else None
        diagnostic = policy.probe(case, model, project=None if verify else project, replay=replay)
        if diagnostic is not None:
            results["codex"], timing["codex"] = diagnostic
    if verify:
        timing = {key: saved["timing"][key] for key in results}
    for key, t in timing.items():
        if (any(type(t[k]) is not int or t[k] < 0 for k in ("cpu_ns", "elapsed_ns", "wait_ns"))
                or t["wait_ns"] > t["elapsed_ns"] or (key != "codex" and t["wait_ns"] != 0)):
            raise ValueError("시간 기록을 확인하세요.")
    report = {"format": FORMAT, "schema_version": 1, "bodies": bodies, "source_sha256": stamp,
              "code_sha256": hashes, "python": saved["python"] if verify else platform.python_version(),
              "model": model, "model_sha256": autoresearch.digest(model), "probe": probe,
              "case": case, "results": results, "timing": timing, "reference": base.analytic_reference(case)}
    unchanged()
    if verify:
        if autoresearch.digest(report) != autoresearch.digest(saved):
            raise ValueError("모형, 선택 또는 결과를 재현하지 못했습니다.")
    else:
        report["record_sha256"] = autoresearch.digest(report)
        autoresearch.write_atomic(dest, research.serialize(report).encode("utf-8"), new=True)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--fast", action="store_true", help="Use the installed native three-body kernel")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "verify", "solve", "fit"):
        p = commands.add_parser(name, allow_abbrev=False)
        p.add_argument("path", type=Path, help="Study, single input JSON (solve) or graded JSONL (fit)")
        p.add_argument("--bodies", choices=(2, 3), type=int, required=True)
        if name in ("run", "verify"):
            p.add_argument("--source-sha256")
        if name != "verify":
            p.add_argument("--model", type=Path, required=True)
        if name == "fit":
            p.add_argument("--weight", type=float, required=True)
            p.add_argument("--leaf", type=int, default=10)
        if name == "run":
            p.add_argument("--probe-codex", action="store_true",
                           help="One signed-in request on a near tie with a moving pilot. Only numbers and choices.")
    args = parser.parse_args(argv)
    path, bodies = args.path, args.bodies
    try:
        if args.fast and (bodies != 3 or args.command == "fit"):
            raise ValueError("--fast는 3체 수치 계산 전용입니다.")
        if args.command == "fit":
            with path.open(encoding="utf-8-sig") as f:
                rows = [json.loads(line) for line in f]
            trained = policy.train(rows, cost_weight=args.weight, leaf=args.leaf)
            policy.validate(trained, bodies)
            data = json.dumps(trained, allow_nan=False, separators=(",", ":")).encode()
            if len(data) > policy.MAX_BYTES:
                raise ValueError("모형이 8 MiB를 초과했습니다.")
            ensure_unlinked(args.model)
            with args.model.open("xb") as f:
                f.write(data)
            print(json.dumps({"model_sha256": autoresearch.digest(trained), "examples": len(rows)}))
            return 0
        kernel = nullcontext()
        if args.fast:
            import three_body_fast
            kernel = three_body_fast.accelerated()
        verify = args.command == "verify"
        model = None if verify else read_model(args.model, bodies)
        with kernel:
            if args.command == "solve":
                payload = json.loads(path.read_bytes())
                case = base._case(bodies, payload.get("input", payload))
                result, timing = policy.trial(case, model, "learned")
                print(json.dumps({"case": case, "result": result, "timing": timing,
                                  "model_sha256": autoresearch.digest(model), "code_sha256": code_hashes(bodies)},
                                 allow_nan=False))
                return 0
            ensure_unlinked(path / "research.json")
            with (path / "research.json").open("rb") as guard:
                autoresearch.lock_project(guard)
                report = compare(path, bodies, model=model, verify=verify, probe=not verify and args.probe_codex,
                                 source_sha256=args.source_sha256)
        print(json.dumps({"verified": verify, "methods": list(report["results"]),
                          "requests": int(not verify and "codex" in report["results"])}))
        return 0
    except (OSError, ImportError, ValueError, ArithmeticError, KeyError, TypeError, AttributeError,
            IndexError, RecursionError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

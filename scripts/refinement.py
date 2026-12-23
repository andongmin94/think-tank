"""Run or replay limited follow-up checks on a saved two- or three-body convergence study.

The original record, comparisons and input files remain untouched. A run is local unless
--allow-codex is explicitly chosen. Verification never requests a model.
"""

import argparse
import hashlib
import json
from pathlib import Path
import platform
import sys

from _publication_files import digest_file, ensure_unlinked
import _refinement as engine
import autoresearch
import basis_selection as selection
import research

FILES = {2: "two-body-refinement.json", 3: "three-body-refinement.json"}
FORMAT = "think-tank.refinement"


def code_hashes(bodies):
    extra = ("_refinement.py", "refinement.py", "research.py", "autoresearch.py", "_publication_files.py")
    return {**selection.code_hashes(bodies), **{k: digest_file(Path(__file__).with_name(k)) for k in extra}}


def study(project, bodies, *, rounds=2, allow_codex=False, verify=False, expected_source=None):
    source_path = project / selection.SOURCES[bodies]
    path = project / FILES[bodies]
    for file in (project / "research.json", source_path, path):
        ensure_unlinked(file)
    if not verify and path.exists():
        raise FileExistsError(f"{path.name}에 이미 추가 검산 기록이 있습니다. 기존 기록을 덮어쓰지 않습니다.")
    raw = source_path.read_bytes()
    stamp = hashlib.sha256(raw).hexdigest()
    if expected_source is not None and expected_source != stamp:
        raise ValueError("원래 수렴 결과가 변경되었습니다. 새로고침하세요.")
    source = json.loads(raw)
    current = research.read_project(project / "research.json")
    hashes = code_hashes(bodies)
    names = ("_two_body.py", "convergence.py") if bodies == 2 else selection.three_body_convergence.CODE
    if (source["schema_version"] != 1 or current["question"] != source["question"]
            or source["code_sha256"] != {k: hashes[k] for k in names}):
        raise ValueError("수렴 결과의 질문, 형식 또는 계산 코드가 다릅니다.")
    case = selection._case(bodies, source["input"])
    settings = source["input"]["settings"]
    expected = case["settings"]
    if bodies == 3:
        expected = {**engine.basis.three.DEFAULTS, **expected, "method": "strict"}
    if settings != expected:
        raise ValueError("원래 수렴 검증의 설정을 재현할 수 없습니다.")
    replay = None
    if verify:
        saved = json.loads(path.read_bytes())
        if (saved.pop("record_sha256") != autoresearch.digest(saved)
                or saved["source_sha256"] != stamp or saved["code_sha256"] != hashes):
            raise ValueError("추가 검산 기록, 수렴 결과 또는 계산 코드가 달라졌습니다.")
        replay = saved["report"]
        rounds, allow_codex = replay["rounds"], replay["allow_codex"]
        if type(replay["wait_ns"]) is not int or replay["wait_ns"] < 0:
            raise ValueError("저장된 응답 시간을 확인하세요.")

    def unchanged():
        if digest_file(source_path) != stamp or research.read_project(project / "research.json") != current:
            raise ValueError("추가 검산 중 원래 연구가 변경되었습니다.")

    def check(result):
        selection._check_baseline(source, result)
        unchanged()

    report = engine.refine(case, rounds=rounds, allow_codex=allow_codex, project=None if verify else project,
                           replay=replay, check_source=check)
    document = {"format": FORMAT, "schema_version": 1, "bodies": bodies, "source_sha256": stamp,
                "code_sha256": hashes, "python": saved["python"] if verify else platform.python_version(),
                "report": report}
    unchanged()
    if verify:
        if autoresearch.digest(document) != autoresearch.digest(saved):
            raise ValueError("다시 계산한 조건, 수치 또는 판정이 기록과 다릅니다.")
    else:
        document["record_sha256"] = autoresearch.digest(document)
        autoresearch.write_atomic(path, research.serialize(document).encode("utf-8"), new=True)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "verify"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("project", type=Path)
        command.add_argument("--bodies", type=int, choices=(2, 3), required=True)
        command.add_argument("--source-sha256")
        if name == "run":
            command.add_argument("--rounds", type=int, choices=(1, 2), default=2)
            command.add_argument("--allow-codex", action="store_true",
                                 help="Allow one numeric-only request if the first retry took at least eight seconds")
    args = parser.parse_args(argv)
    verify = args.command == "verify"
    try:
        ensure_unlinked(args.project / "research.json")
        with (args.project / "research.json").open("rb") as guard:
            autoresearch.lock_project(guard)
            report = study(args.project, args.bodies, rounds=2 if verify else args.rounds,
                           allow_codex=not verify and args.allow_codex,
                           verify=verify, expected_source=args.source_sha256)
        selected = report["attempts"][report["selected"]]
        print(json.dumps({"file": str(args.project / FILES[args.bodies]), "verified": verify,
                          "requests": int(not verify and report["gate"] == "asked"),
                          "additional": len(report["attempts"]) - 1, "stop": report["stop"],
                          "selected": report["selected"], "disputed": report["disputed"],
                          "converged": sorted(engine.passed(selected["quantities"]) - set(report["disputed"]))}))
        return 0
    except (OSError, ValueError, ArithmeticError, IndexError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        message = str(exc) if not isinstance(exc, FileNotFoundError) else "원래 연구 파일과 추가 검산 기록을 확인하세요."
        print(json.dumps({"error": message}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

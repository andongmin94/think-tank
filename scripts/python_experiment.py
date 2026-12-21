"""Run a local Python experiment with an explicit device and no online services."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from _publication_files import digest_file, ensure_unlinked
import _scholar_python as experiments


def run(script, output, device, *, data=None, verify=False, budget=None, python_version=None):
    """Never execute code selected by a result file. The caller chooses the script every time."""
    ensure_unlinked(script)
    ensure_unlinked(output)
    if script.suffix.lower() != ".py" or not script.is_file() or script.stat().st_size > experiments.MAX_CODE:
        raise ValueError("128 KiB 이하의 .py 파일을 지정하세요.")
    raw = script.read_bytes()
    code = raw.decode("utf-8-sig")
    result_path, model_path = output / "results.json", output / experiments.MODEL
    if verify:
        experiments._checked(result_path, 32 * 1024)
        prior = json.loads(result_path.read_text(encoding="utf8"))
        if not isinstance(prior, dict) or not isinstance(prior.get("runtime"), dict):
            raise ValueError("저장된 실험 실행 환경이 없습니다.")
        python_version = experiments.sandbox.replay_version(python_version, prior["runtime"].get("python"))
    runtime = experiments.preflight(device, budget, python_version=python_version)
    inputs = {"code_sha256": sha256(raw).hexdigest(), "runtime": runtime}
    csv = None
    if data is not None:
        ensure_unlinked(data)
        if data.suffix.lower() != ".csv" or not data.is_file() or not 0 < data.stat().st_size <= 2 * 1024**3:
            raise ValueError("실험에 제공할 2 GiB 이하의 CSV 한 개를 지정하세요.")
        inputs["download_sha256"] = digest_file(data)
        csv = data, inputs["download_sha256"]
    if verify:
        if any(prior.get(k) != inputs.get(k) for k in ("code_sha256", "download_sha256", "runtime")):
            raise ValueError("스크립트, 입력 데이터 또는 선택한 실행 환경이 다릅니다.")
        if device == "cuda" and experiments._weights(model_path, budget) != prior.get("model_sha256"):
            raise ValueError("저장한 모델 가중치가 변경되었습니다.")
    elif output.exists():
        raise ValueError("새 결과 폴더를 지정하세요. 기존 폴더는 덮어쓰지 않습니다.")

    pending = experiments.workspaces(output.with_name(f".{output.name}.training"), runtime, inputs,
                                     ("experiment",), verify)
    with pending as slots, tempfile.TemporaryDirectory(prefix="tt-local-") as work:
        folder = Path(work) / "job"
        values = experiments._run(folder, runtime, code, csv, **({"slot": slots["experiment"]} if slots else {}))
        result = {**inputs, **values}
        if verify:
            if result != prior:
                raise ValueError("저장한 지표, 학습 기록 또는 모델 가중치가 재실행과 다릅니다.")
        else:
            output.mkdir(parents=True)
            if device == "cuda":
                experiments._keep_weights(folder, model_path, result["model_sha256"], False, budget)
            with result_path.open("x", encoding="utf8", newline="\n") as stream:
                json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
                stream.write("\n")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=("run", "verify"), help="Both actions execute the chosen .py in isolation")
    parser.add_argument("script", type=Path, help="UTF-8 program defining experiment(data_path, device)")
    parser.add_argument("output", type=Path, help="New output directory for run, existing directory for verify")
    parser.add_argument("--device", choices=("cpu", "cuda"), required=True)
    parser.add_argument("--csv", type=Path, help="Single explicit input, staged as a read-only copy")
    experiments.add_training_args(parser)
    args = parser.parse_args()
    try:
        report = run(args.script.absolute(), args.output.absolute(), args.device, data=args.csv,
                     verify=args.action == "verify", budget=experiments.training_budget(args, args.device),
                     python_version=args.python_version)
        print(json.dumps({"action": args.action, **report}))
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, f"로컬 Python 실험 실패. {exc}\n")


if __name__ == "__main__":
    main()

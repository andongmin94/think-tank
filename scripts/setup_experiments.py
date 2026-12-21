"""Install the opt-in Windows experiment runtime without changing the user's Python."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from _publication_files import ensure_unlinked
import _scholar_python as experiments
import _scholar_sandbox as sandbox


# Official CPython x64 wheels. The ABI and integrity pin must refer to the same build.
TORCH = {
    "3.15": {"version": "2.16.0", "cuda": "cu132",
             "cpu": "877efe513f9b262c04ce58be578d597ddbb90f8777d2ba7489cee4653040ca6f",
             "cu132": "865228764c65ea6e5c76665177222c049b070b4c12336f17fcb73cb3332f44ce"},
    "3.12": {"version": "2.14.1", "cuda": "cu130",
             "cpu": "c52adc3bd526ff7fc5bdcc58fc4a76e6214d09951b646ffe5256ebd7ba60cef1",
             "cu130": "0a09031e93632d14ef49553acd6211ece3ae9cdc0969a369b8c24e3cc4d15be9"},
}
LIBRARIES = ("numpy==2.5.5", "scipy==1.18.1", "scikit-learn==1.10.0", "pandas==3.1.2", "safetensors==0.8.0")


def _install(device, version, run_uv):
    runtime = sandbox.ROOT / ".uv-python"
    ensure_unlinked(runtime)
    known = sandbox.windows_versions(version)
    if not any((runtime / f"cpython-{v}-windows-x86_64-none" / "python.exe").is_file() for v in known):
        run_uv("python", "install", "--install-dir", str(runtime), "--no-bin", "--no-registry", version)
    selected = run_uv("python", "find", "--managed-python", "--system", "--no-project", version,
                      stdout=subprocess.PIPE).stdout.strip()
    # uv may return the official minor-version junction. Only its verified, exact target is used.
    resolved = Path(selected).resolve()
    if not resolved.is_relative_to(runtime.resolve()):
        raise ValueError("프로젝트 .uv-python 아래에서 확인한 Python만 사용할 수 있습니다.")
    actual = resolved.parent.name.removeprefix("cpython-").removesuffix("-windows-x86_64-none")
    if actual not in sandbox.windows_versions(version) or resolved != sandbox.interpreter(actual):
        raise ValueError("요청한 전용 Python 버전과 설치 경로가 다릅니다.")
    venv = sandbox.environment(resolved, create=True)
    if not venv.exists():
        run_uv("venv", "--python", str(resolved), venv.name)
    venv = sandbox.environment(resolved)
    packages = venv / "Lib" / "site-packages"
    # The CUDA wheel also runs CPU experiments. Never downgrade it on a CPU setup.
    family = sandbox.series(actual)
    build = TORCH[family]
    tag = build["cuda"] if device == "cuda" or any(packages.glob("torch-*+cu*.dist-info")) else "cpu"
    abi = "cp" + family.replace(".", "")
    wheel = (f"https://download-r2.pytorch.org/whl/{tag}/"
             f"torch-{build['version']}%2B{tag}-{abi}-{abi}-win_amd64.whl#sha256={build[tag]}")
    required = [f"torch-{build['version']}+{tag}"]
    required.extend(spec.replace("-", "_").replace("==", "-") for spec in LIBRARIES)
    if not all((packages / (name + ".dist-info")).is_dir() for name in required):
        run_uv("pip", "install", "--python", str(venv / "Scripts" / "python.exe"), "--only-binary", ":all:",
               "--default-index", "https://pypi.org/simple", "torch @ " + wheel, *LIBRARIES)
    sandbox.allow_runtime_read(resolved)
    return actual


def _candidates(requested):
    if requested not in (None, sandbox.VERSION):
        yield sandbox.COMPATIBLE if requested == "3.12" else requested
        return
    yield sandbox.PREFERRED
    # Check again after the preferred attempt. An older uv may only offer an earlier 3.15.
    versions = sandbox.windows_versions(sandbox.VERSION) or [sandbox.VERSION]
    yield from (v for v in versions if v != sandbox.PREFERRED)
    if requested is None:
        yield sandbox.COMPATIBLE


def uv_executable():
    name = "uv.exe" if os.name == "nt" else "uv"
    local = sandbox.ROOT / ".uv-bin" / name
    installed = shutil.which(name)
    if installed and Path(installed).is_absolute() and Path(installed) != local:
        return installed
    ensure_unlinked(local)
    if local.is_file() and os.access(local, os.X_OK):
        return str(local)
    raise ValueError("uv를 찾지 못했습니다. scripts/bootstrap.ps1 또는 sh scripts/bootstrap.sh를 실행하세요.")


def install(device, python_version=None):
    sandbox.require_windows()
    root = sandbox.ROOT
    uv = uv_executable()
    env = {**os.environ, "UV_PYTHON_DOWNLOADS": "manual", "UV_PYTHON_INSTALL_DIR": str(root / ".uv-python"),
           "UV_LINK_MODE": "copy", "UV_NO_CACHE": "1", "UV_NO_CONFIG": "1"}

    def run_uv(*args, **kwargs):
        result = subprocess.run([uv, *args], cwd=root, env=env, stderr=subprocess.PIPE,
                                encoding="utf8", errors="replace", **kwargs)
        if result.returncode:
            reason = result.stderr.strip()
            lower = reason.lower()
            if (args[:2] == ("python", "install") and "no download found" in lower) or (
                    args[:2] == ("pip", "install") and any(s in lower for s in (
                        "no compatible wheel", "no wheels with a matching", "requires python", "no matching distribution"))):
                raise sandbox.Unavailable(reason)
            raise ValueError(reason or f"uv 실행 실패 ({result.returncode})")
        return result

    failure = None
    for version in _candidates(python_version):
        if failure:
            print(f"{failure}\n프로젝트 전용 Python {version}을 확인합니다.", file=sys.stderr)
        try:
            return _install(device, version, run_uv)
        except sandbox.Unavailable as exc:
            failure = exc
    raise failure


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--device", choices=("cpu", "cuda"), required=True)
    parser.add_argument("--check", action="store_true", help="Probe the existing runtime without installing anything")
    experiments.add_training_args(parser)
    args = parser.parse_args(argv)
    try:
        budget = experiments.training_budget(args, args.device)
        version = args.python_version if args.check else install(args.device, args.python_version)
        info = experiments.probe(args.device, budget, python_version=version)
        venv = sandbox.environment(sandbox.interpreter(info["python"]))
        if args.python_version in (None, sandbox.VERSION) and info["python"] != sandbox.PREFERRED:
            info["fallback"] = (f"Python {sandbox.PREFERRED} 환경이 없거나 호환되지 않습니다. "
                                f"--check --python-version {sandbox.PREFERRED}으로 원인을 확인하세요.")
        print(json.dumps({**info, "venv": venv.name}))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Python 실험 환경 준비 실패. {exc}\n")


if __name__ == "__main__":
    main()

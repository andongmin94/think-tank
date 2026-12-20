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


# Official CPython 3.12 x64 wheels from the PyTorch installation index.
TORCH = {
    "cpu": ("cpu", "c52adc3bd526ff7fc5bdcc58fc4a76e6214d09951b646ffe5256ebd7ba60cef1"),
    "cuda": ("cu130", "0a09031e93632d14ef49553acd6211ece3ae9cdc0969a369b8c24e3cc4d15be9"),
}
LIBRARIES = ("numpy==2.5.5", "scipy==1.18.1", "scikit-learn==1.10.0", "pandas==3.1.2", "safetensors==0.8.0")


def install(device):
    if os.name != "nt" or sys.maxsize <= 2**32:
        raise ValueError("64비트 Windows에서 실행하세요.")
    root = sandbox.ROOT
    runtime = root / ".uv-python"
    ensure_unlinked(runtime)
    uv = shutil.which("uv")
    if not uv:
        raise ValueError("공식 uv 프로그램을 먼저 설치하세요.")
    env = {**os.environ, "UV_PYTHON_DOWNLOADS": "manual", "UV_PYTHON_INSTALL_DIR": str(runtime),
           "UV_LINK_MODE": "copy", "UV_NO_CACHE": "1", "UV_NO_CONFIG": "1"}

    def run_uv(*args, **kwargs):
        return subprocess.run([uv, *args], cwd=root, env=env, check=True, **kwargs)

    if not (runtime / f"cpython-{sandbox.VERSION}-windows-x86_64-none" / "python.exe").is_file():
        run_uv("python", "install", "--install-dir", str(runtime), "--no-bin", "--no-registry", sandbox.VERSION)
    selected = run_uv("python", "find", "--managed-python", "--system", "--no-project", sandbox.VERSION,
                      stdout=subprocess.PIPE, encoding="utf8").stdout.strip()
    python = sandbox.interpreter()
    if Path(selected).resolve() != python.resolve() or not python.resolve().is_relative_to(runtime.resolve()):
        raise ValueError("프로젝트 .uv-python 아래에서 확인한 Python만 사용할 수 있습니다.")
    venv = sandbox.environment(python, create=True)
    if not venv.exists():
        run_uv("venv", "--python", selected, venv.name)
    venv = sandbox.environment(python)
    packages = venv / "Lib" / "site-packages"
    # The CUDA wheel also runs CPU experiments. Never downgrade it on a CPU setup.
    if any(packages.glob("torch-2.14.1+cu130.dist-info")):
        device = "cuda"
    tag, digest = TORCH[device]
    wheel = (f"https://download-r2.pytorch.org/whl/{tag}/"
             f"torch-2.14.1%2B{tag}-cp312-cp312-win_amd64.whl#sha256={digest}")
    required = ["torch-2.14.1+" + tag]
    required.extend(spec.replace("-", "_").replace("==", "-") for spec in LIBRARIES)
    if not all((packages / (name + ".dist-info")).is_dir() for name in required):
        run_uv("pip", "install", "--python", str(venv / "Scripts" / "python.exe"), "--only-binary", ":all:",
               "--default-index", "https://pypi.org/simple", "torch @ " + wheel, *LIBRARIES)
    sandbox.allow_runtime_read()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--device", choices=("cpu", "cuda"), required=True)
    parser.add_argument("--check", action="store_true", help="Probe the existing runtime without installing anything")
    experiments.add_training_args(parser)
    args = parser.parse_args()
    try:
        budget = experiments.training_budget(args, args.device)
        if not args.check:
            install(args.device)
        print(json.dumps(experiments.probe(args.device, budget)))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Python 실험 환경 준비 실패. {exc}\n")


if __name__ == "__main__":
    main()

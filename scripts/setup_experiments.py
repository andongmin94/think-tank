"""Install the opt-in Windows experiment runtime without changing the user's Python."""

import argparse
import json
import os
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
    runtime, packages = root / "python", root / "packages"
    ensure_unlinked(runtime)
    ensure_unlinked(packages)
    uv = shutil.which("uv")
    if not uv:
        raise ValueError("공식 uv 프로그램을 먼저 설치하세요.")
    command = [uv, "--no-config", "--no-cache"]
    matches = list(runtime.glob("cpython-3.12.*-windows-x86_64-none/python.exe"))
    if not matches:
        subprocess.run([*command, "python", "install", "3.12", "--install-dir", str(runtime),
                        "--no-bin", "--no-registry"], check=True)
        matches = list(runtime.glob("cpython-3.12.*-windows-x86_64-none/python.exe"))
    if len(matches) != 1:
        raise ValueError("전용 CPython 3.12 x64 설치 위치를 확인하세요.")
    ensure_unlinked(matches[0])
    # The CUDA wheel also runs CPU experiments. Never downgrade it on a CPU setup.
    if any(packages.glob("torch-2.14.1+cu130.dist-info")):
        device = "cuda"
    tag, digest = TORCH[device]
    wheel = (f"https://download-r2.pytorch.org/whl/{tag}/"
             f"torch-2.14.1%2B{tag}-cp312-cp312-win_amd64.whl#sha256={digest}")
    required = ["torch-2.14.1+" + tag]
    required.extend(spec.replace("-", "_").replace("==", "-") for spec in LIBRARIES)
    if not all((packages / (name + ".dist-info")).is_dir() for name in required):
        subprocess.run([*command, "pip", "install", "--python", str(matches[0]), "--target", str(packages),
                        "--link-mode", "copy", "--only-binary", ":all:", "--default-index", "https://pypi.org/simple",
                        "torch @ " + wheel, *LIBRARIES], check=True)
    sandbox.allow_runtime_read()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--device", choices=("cpu", "cuda"), required=True)
    parser.add_argument("--check", action="store_true", help="Probe the existing runtime without installing anything")
    args = parser.parse_args()
    try:
        if not args.check:
            install(args.device)
        print(json.dumps(experiments.probe(args.device)))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Python 실험 환경 준비 실패. {exc}\n")


if __name__ == "__main__":
    main()

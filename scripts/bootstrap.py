"""Prepare Think Tank from its uv-managed interpreter. stdout is one JSON document."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from _git_runtime import git_executable
from _publication_files import ensure_unlinked
import _scholar_sandbox as sandbox
import setup_experiments as setup


def managed_python():
    runtime = sandbox.ROOT / ".uv-python"
    ensure_unlinked(runtime)
    python = Path(sys.executable).resolve(strict=True)
    base = python.parent if os.name == "nt" else python.parent.parent
    if (sys.prefix != sys.base_prefix or sys.version.split()[0] != sandbox.PREFERRED
            or base.parent != runtime.resolve() or not base.name.startswith(f"cpython-{sandbox.PREFERRED}-")
            or base != Path(sys.base_prefix).resolve()):
        raise ValueError(f"프로젝트 .uv-python의 Python {sandbox.PREFERRED}으로 실행하세요.")
    if os.name == "nt" and python != sandbox.interpreter(sandbox.PREFERRED):
        raise ValueError("프로젝트 관리 Python 경로가 일치하지 않습니다.")
    return python


def environment(python):
    if os.name == "nt":
        return sandbox.environment(python, create=True)
    free = None
    for name in (".venv", f".venv-{sandbox.VERSION}", f".venv-{sandbox.PREFERRED}"):
        folder = sandbox.ROOT / name
        cfg = sandbox.venv_settings(folder)
        if not folder.exists():
            free = free or folder
            continue
        # On Unix uv links bin/python to the managed executable.
        exe = folder / "bin" / "python"
        ensure_unlinked(exe.parent)
        if (cfg.get("include-system-site-packages") == "false" and exe.is_file()
                and exe.resolve() == python and Path(cfg.get("home", "")).resolve() == python.parent):
            ensure_unlinked(folder / "lib" / f"python{sandbox.VERSION}" / "site-packages")
            return folder
    if free is None:
        raise ValueError("기존 가상환경을 보존하려면 새 프로젝트 경로가 필요합니다.")
    return free


def install_unix_training(folder, device, install):
    # Unix training uses native DDP. AppContainer execution is Windows-only.
    build = setup.TORCH[sandbox.VERSION]
    version = build["version"]
    if sys.platform == "darwin":
        install(f"torch=={version}")
    else:
        packages = folder / "lib" / f"python{sandbox.VERSION}" / "site-packages"
        cuda_installed = (any(packages.glob("torch-*+cu*.dist-info"))
                          or (packages / "torch/lib/libtorch_cuda.so").is_file())
        if device == "cuda" or not cuda_installed:
            tag = build["cuda"] if device == "cuda" else "cpu"
            # Only PyTorch packages belong on its wheel index. Resolve general dependencies from PyPI.
            install("--torch-backend", tag, f"torch=={version}+{tag}")
    install(*(pin for pin in setup.LIBRARIES if pin.startswith(("numpy==", "safetensors=="))))


def prepare(device=None, llm=False):
    os.chdir(sandbox.ROOT)
    python = managed_python()
    uv = setup.uv_executable()
    if sys.platform == "darwin" and device == "cuda":
        raise ValueError("macOS에서는 --device cpu를 사용하세요.")
    if llm and not device:
        device = "cpu"
    # Keep uv and any child processes inside this installation, even with an active user venv.
    for key in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "UV_PYTHON", "UV_TARGET", "UV_PREFIX",
                "UV_PIP_TARGET", "UV_PIP_PREFIX", "UV_PIP_SYSTEM_PYTHON", "UV_VENV_CLEAR"):
        os.environ.pop(key, None)
    os.environ.update(UV_PYTHON_DOWNLOADS="manual", UV_PYTHON_INSTALL_DIR=str(sandbox.ROOT / ".uv-python"),
                      UV_NO_CONFIG="1", UV_NO_CACHE="1", UV_LINK_MODE="copy")

    git_executable(os.environ.copy(), install=True)

    def run(*args):
        subprocess.run(args, check=True, stdout=sys.stderr)

    folder = environment(python)
    if not folder.exists():
        run(uv, "venv", "--python", python, folder.name)
    exe = folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not exe.is_file() or environment(python) != folder:
        raise ValueError("프로젝트 가상환경이 올바르지 않습니다.")
    # Check the actual launcher before asking uv to write any packages.
    run(exe, "-I", "-S", "-B", "-c",
        "import sys, pathlib; p = pathlib.Path; "
        "sys.exit(not (p(sys.prefix).resolve()==p(sys.argv[1]) and "
        "p(sys.base_prefix).resolve()==p(sys.argv[2]) and sys.version.split()[0]==sys.argv[3]))",
        folder.resolve(), Path(sys.base_prefix).resolve(), sandbox.PREFERRED)

    def install(*requirements):
        run(uv, "pip", "install", "--python", exe, "--only-binary", ":all:", *requirements)

    install("-r", "requirements.txt")
    if device:
        print(f"PyTorch ({device}) 환경을 준비합니다.", file=sys.stderr)
        if os.name == "nt":
            setup.install(device, sandbox.PREFERRED)
        else:
            install_unix_training(folder, device, install)
    if llm:
        install("-r", "requirements-llm.txt")
        os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
        if os.name == "nt":
            sandbox.allow_runtime_read(python)
    run(uv, "pip", "check", "--python", exe)
    imports = "import docx, PIL, pypandoc, pypdfium2, pyparsing"
    run(exe, "-I", "-B", "-c", imports + (", transformers, peft" if llm else ""))
    if device:
        if os.name == "nt":
            setup.experiments.probe(device, python_version=sandbox.PREFERRED)
        else:
            run(exe, "-I", "-B", "-c", f"import torch, numpy, safetensors; torch.ones(1, device='{device}').item()")
    return exe


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--device", choices=("cpu", "cuda"), help="Install and check the optional PyTorch runtime")
    parser.add_argument("--llm", action="store_true", help="Include local fine-tuning packages (CPU by default)")
    parser.add_argument("--agent", choices=("codex", "claude", "both"),
                        help="Prepare selected native CLI tools without logging in or calling a model")
    args = parser.parse_args(argv)
    try:
        result = {"python": str(prepare(args.device, args.llm))}
        if args.agent:
            from _agent_cli import prepare_agent
            names = ("codex", "claude") if args.agent == "both" else (args.agent,)
            result["agents"] = {name: prepare_agent(name) for name in names}
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Think Tank 환경 준비 실패. {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()

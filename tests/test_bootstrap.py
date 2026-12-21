"""Project-local bootstrap contracts, without downloading tools, packages or models."""

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from types import SimpleNamespace

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import bootstrap


def test_uv_lookup_prefers_path_then_trusted_local_executable(tmp_path, monkeypatch):
    monkeypatch.setattr(bootstrap.sandbox, "ROOT", tmp_path)
    uv = tmp_path / ".uv-bin" / ("uv.exe" if os.name == "nt" else "uv")
    uv.parent.mkdir()
    uv.touch(mode=0o700)
    public = str(tmp_path / "public" / uv.name)
    monkeypatch.setattr(bootstrap.setup.shutil, "which", lambda name: public)
    assert bootstrap.setup.uv_executable() == public
    monkeypatch.setattr(bootstrap.setup.shutil, "which", lambda name: None)
    assert bootstrap.setup.uv_executable() == str(uv)
    uv.unlink()
    with pytest.raises(ValueError, match="bootstrap"):
        bootstrap.setup.uv_executable()
    if os.name != "nt":
        uv.symlink_to("/bin/sh")
        with pytest.raises(ValueError, match="symlinks"):
            bootstrap.setup.uv_executable()


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell")
@pytest.mark.parametrize("failure", ["offline", "interrupted", "hash", "junction"])
def test_powershell_never_publishes_invalid_uv(tmp_path, failure):
    (tmp_path / "scripts").mkdir()
    shutil.copyfile(SCRIPTS / "bootstrap.ps1", tmp_path / "scripts/bootstrap.ps1")
    (tmp_path / "other").mkdir()
    command = r"""
    $ErrorActionPreference = 'Stop'
    $env:PATH = ''
    if ($env:FAILURE -eq 'junction') {
        $null = New-Item -ItemType Junction -Path .uv-bin -Target (Resolve-Path other).Path
    }
    function Invoke-WebRequest($Uri, $OutFile, [switch]$UseBasicParsing, $TimeoutSec) {
        if ($env:FAILURE -in 'offline','junction') { throw 'unexpected request' }
        [IO.File]::WriteAllText($OutFile, 'invalid')
        if ($env:FAILURE -eq 'interrupted') { throw 'mock interrupted' }
    }
    & .\scripts\bootstrap.ps1
    """
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command],
                            cwd=tmp_path, capture_output=True, timeout=30,
                            env={**os.environ, "FAILURE": failure, "UV_OFFLINE": str(int(failure == "offline"))})
    error = {"offline": b"UV_OFFLINE", "interrupted": b"mock interrupted", "hash": b"SHA256", "junction": b"linked"}
    assert result.returncode and not result.stdout and error[failure] in result.stderr
    assert not list((tmp_path / ".uv-bin").glob("*")) and not (tmp_path / ".uv-python").exists()


@pytest.mark.skipif(not shutil.which("sh"), reason="POSIX sh not installed")
@pytest.mark.parametrize(("system", "arch", "target"), [
    ("Linux", "x86_64", "x86_64-unknown-linux-gnu"), ("Darwin", "arm64", "aarch64-apple-darwin")])
def test_sh_downloads_only_verified_uv_and_reuses_it_offline(tmp_path, system, arch, target):
    def script(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n" + text + "\n", encoding="utf8", newline="\n")
        path.chmod(0o755)

    (tmp_path / "scripts").mkdir()
    shutil.copyfile(SCRIPTS / "bootstrap.sh", tmp_path / "scripts/bootstrap.sh")
    script(tmp_path / ".uv-python/cpython-3.15.3-test/bin/python3.15", "echo ready")
    script(tmp_path / "fake-uv", 'echo "$UV_PYTHON_INSTALL_DIR/cpython-3.15.3-test/bin/python3.15"')
    if system == "Linux" and Path("/lib/ld-musl-x86_64.so.1").exists():
        target = target.replace("-gnu", "-musl")
    archive = tmp_path / "release"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(tmp_path / "fake-uv", f"uv-{target}/uv")
        tar.add(tmp_path / "fake-uv", f"uv-{target}/uvx")
    tools = tmp_path / "tools"
    for name in ("tar", "mkdir", "mktemp", "ln", "rm", "chmod", "rmdir"):
        script(tools / name, f'PATH=/usr/bin:/bin; exec {name} "$@"')
    digest = sha256(archive.read_bytes()).hexdigest()
    script(tools / ("sha256sum" if system == "Linux" else "shasum"), """
    PATH=/usr/bin:/bin
    if command -v sha256sum >/dev/null; then exec sha256sum; else exec shasum -a 256; fi""")
    script(tools / "uname", f'if [ "$1" = -m ]; then echo {arch}; else echo {system}; fi')
    script(tools / "curl", f"""
    for arg do
        if [ "$arg" = -o ]; then save=1
        elif [ "$save" = 1 ]; then file="$arg"; save=0; fi
    done
    case "$arg" in
        https://github.com/astral-sh/uv/releases/latest/download/uv-{target}.tar.gz.sha256)
            echo "$DIGEST  uv-{target}.tar.gz" ;;
        https://github.com/astral-sh/uv/releases/latest/download/uv-{target}.tar.gz)
            /bin/cat release > "$file" ;;
        *) exit 2 ;;
    esac""")
    # Git for Windows prepends its own tools when sh.exe starts. Set PATH inside the shell.
    cmd = [shutil.which("sh"), "-c", 'PATH="$PWD/$TEST_BIN" exec /bin/sh scripts/bootstrap.sh']
    env = {**os.environ, "TEST_BIN": "tools", "UV_OFFLINE": "0", "DIGEST": "0" * 64}
    failed = subprocess.run(cmd, cwd=tmp_path, env=env, capture_output=True)
    assert failed.returncode and b"SHA256" in failed.stderr and not list((tmp_path / ".uv-bin").iterdir())
    env["DIGEST"] = digest
    assert subprocess.check_output(cmd, cwd=tmp_path, env=env).strip() == b"ready"
    uv = tmp_path / ".uv-bin/uv"
    assert list(uv.parent.iterdir()) == [uv] and uv.read_bytes() == (tmp_path / "fake-uv").read_bytes()
    env.update(UV_OFFLINE="1", TEST_BIN="scripts")
    assert subprocess.check_output(cmd, cwd=tmp_path, env=env).strip() == b"ready"
    uv.unlink()
    rejected = subprocess.run(cmd, cwd=tmp_path, env=env, capture_output=True)
    assert rejected.returncode and b"UV_OFFLINE" in rejected.stderr
    if os.name != "nt":
        uv.symlink_to(tmp_path / "fake-uv")
        rejected = subprocess.run(cmd, cwd=tmp_path, env=env, capture_output=True)
        assert rejected.returncode and b"linked" in rejected.stderr


@pytest.fixture
def project(tmp_path, monkeypatch):
    platform = "windows-x86_64-none" if os.name == "nt" else "linux-x86_64-gnu"
    base = tmp_path / ".uv-python" / f"cpython-3.15.3-{platform}"
    python = base / ("python.exe" if os.name == "nt" else "bin/python3.15")
    python.parent.mkdir(parents=True)
    python.touch()
    monkeypatch.setattr(bootstrap.sandbox, "ROOT", tmp_path)
    monkeypatch.setattr(bootstrap, "sys", SimpleNamespace(
        executable=str(python), prefix=str(base), base_prefix=str(base), version="3.15.3",
        stderr=sys.stderr, platform=sys.platform))
    monkeypatch.setattr(bootstrap, "os", SimpleNamespace(
        name=os.name, chdir=lambda path: path == tmp_path,
        environ={"VIRTUAL_ENV": "/other", "UV_PIP_TARGET": "/other", "UV_VENV_CLEAR": "1", "UV_OFFLINE": "1"}))
    monkeypatch.setattr(bootstrap.setup, "uv_executable", lambda: "uv")
    monkeypatch.setattr(bootstrap, "git_executable", lambda env, *, install: "git")
    return python


def create_venv(folder, python):
    exe = folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    exe.parent.mkdir(parents=True)
    if os.name == "nt":
        exe.touch()
    else:
        exe.symlink_to(python)
    (folder / "pyvenv.cfg").write_text(f"home = {python.parent}\ninclude-system-site-packages = false\n", encoding="utf8")
    return exe


def test_managed_entry_rejects_external_or_wrong_patch(project, tmp_path, monkeypatch):
    assert bootstrap.managed_python() == project
    monkeypatch.setattr(bootstrap.sys, "version", "3.15.2")
    with pytest.raises(ValueError, match="3.15.3"):
        bootstrap.managed_python()
    monkeypatch.setattr(bootstrap.sys, "version", "3.15.3")
    other = tmp_path / "outside"
    other.touch()
    monkeypatch.setattr(bootstrap.sys, "executable", str(other))
    with pytest.raises(ValueError, match="uv-python"):
        bootstrap.managed_python()


def test_prepare_preserves_unrelated_environments_and_returns_one_json_line(project, tmp_path, monkeypatch, capsys):
    for name in (".venv", ".venv-3.15"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "pyvenv.cfg").write_bytes(b"home = other\n")
    chosen = tmp_path / ".venv-3.15.3"
    commands = []

    def run(cmd, *, stdout, check):
        assert stdout is bootstrap.sys.stderr and check
        commands.append(cmd)
        if cmd[1] == "venv":
            assert cmd == ("uv", "venv", "--python", project, chosen.name)
            create_venv(chosen, project)

    monkeypatch.setattr(bootstrap.subprocess, "run", run)
    bootstrap.main([])
    out, _ = capsys.readouterr()
    exe = chosen / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    assert len(out.splitlines()) == 1 and json.loads(out) == {"python": str(exe)}
    assert ("uv", "pip", "check", "--python", exe) in commands
    assert [c[-1] for c in commands if c[1:3] == ("pip", "install")] == ["requirements.txt"]
    assert all(c[0] in ("uv", exe) for c in commands)
    env = bootstrap.os.environ
    assert env["UV_PYTHON_INSTALL_DIR"] == str(tmp_path / ".uv-python")
    assert env["UV_PYTHON_DOWNLOADS"] == "manual" and env["UV_OFFLINE"] == "1"
    assert not {"UV_PIP_TARGET", "VIRTUAL_ENV", "UV_VENV_CLEAR"} & env.keys()
    bootstrap.main([])
    assert sum(c[1] == "venv" for c in commands) == 1
    for name in (".venv", ".venv-3.15"):
        assert (tmp_path / name / "pyvenv.cfg").read_bytes() == b"home = other\n"


def test_failed_install_never_switches_python_or_prints_success(project, tmp_path, monkeypatch, capsys):
    exe = create_venv(tmp_path / ".venv", project)
    installs = []

    def fail(cmd, **kwargs):
        if cmd[1:3] == ("pip", "install"):
            installs.append(cmd)
            raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(bootstrap.subprocess, "run", fail)
    with pytest.raises(SystemExit) as error:
        bootstrap.main(["--device", "cpu"])
    assert error.value.code and not capsys.readouterr().out
    assert len(installs) == 1 and installs[0][4] == exe


def test_llm_requires_explicit_opt_in_and_probes_imports(project, tmp_path, monkeypatch):
    create_venv(tmp_path / ".venv", project)
    commands = []
    monkeypatch.setattr(bootstrap.subprocess, "run", lambda cmd, **kwargs: commands.append(cmd))
    monkeypatch.setattr(bootstrap.setup, "install", lambda device, patch: commands.append((device, patch)))
    monkeypatch.setattr(bootstrap.sandbox, "allow_runtime_read", lambda python: commands.append(("acl", python)))
    monkeypatch.setattr(bootstrap.setup.experiments, "probe",
                        lambda device, python_version: commands.append(("probe", device, python_version)))
    bootstrap.prepare(llm=True)
    assert any(cmd[-1] == "requirements-llm.txt" for cmd in commands)
    assert any("transformers, peft" in str(cmd[-1]) for cmd in commands)
    assert bootstrap.os.environ["HF_HUB_OFFLINE"] == "1"
    if os.name == "nt":
        assert ("cpu", "3.15.3") in commands and ("probe", "cpu", "3.15.3") in commands
        assert ("acl", project) in commands


@pytest.mark.parametrize("installed", [False, True])
def test_linux_cpu_preserves_cuda_and_pins_shared_dependencies(tmp_path, monkeypatch, installed):
    monkeypatch.setattr(bootstrap, "sys", SimpleNamespace(platform="linux"))
    if installed:
        (tmp_path / "lib/python3.15/site-packages/torch-2.16.0+cu132.dist-info").mkdir(parents=True)
    requests = []
    bootstrap.install_unix_training(tmp_path, "cpu", lambda *args: requests.extend(args))
    if installed:
        assert "--torch-backend" not in requests
    else:
        assert requests[:3] == ["--torch-backend", "cpu", "torch==2.16.0+cpu"]
    assert {"numpy==2.5.5", "safetensors==0.8.0"} <= set(requests)


@pytest.mark.skipif(not shutil.which("sh"), reason="POSIX sh not installed")
def test_sh_launcher_checks_path_and_passes_flags(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copyfile(SCRIPTS / "bootstrap.sh", scripts / "bootstrap.sh")
    python = tmp_path / ".uv-python/cpython-3.15.3-linux-x86_64-gnu/bin/python3.15"
    python.parent.mkdir(parents=True)
    python.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n', encoding="utf8", newline="\n")
    python.chmod(0o755)
    uv = tmp_path / "uv"
    uv.write_text('#!/bin/sh\n[ "$UV_PYTHON_DOWNLOADS" = manual ] || exit 2\n'
                  'echo "$UV_PYTHON_INSTALL_DIR/cpython-3.15.3-linux-x86_64-gnu/bin/python3.15"\n',
                  encoding="utf8", newline="\n")
    uv.chmod(0o755)
    cmd = [shutil.which("sh"), "scripts/bootstrap.sh", "--device", "cpu", "--llm"]
    env = {**os.environ, "PATH": str(tmp_path)}
    output = subprocess.check_output(cmd, cwd=tmp_path, env=env, encoding="utf8")
    assert output.splitlines()[-3:] == ["--device", "cpu", "--llm"]
    if os.name != "nt":
        # The uv result may be an alias in the same directory, but the real binary must stay local.
        alias = python.with_name("python3")
        alias.symlink_to(python.name)
        uv.write_text(uv.read_text(encoding="utf8").replace("/bin/python3.15", "/bin/python3"), encoding="utf8")
        assert subprocess.check_output(cmd, cwd=tmp_path, env=env, encoding="utf8") == output
        python.unlink()
        python.symlink_to("/bin/sh")
        rejected = subprocess.run(cmd, cwd=tmp_path, env=env, capture_output=True)
        assert rejected.returncode and b'Expected project-local Python' in rejected.stderr
    uv.write_text('#!/bin/sh\necho /bin/sh\n', encoding="utf8", newline="\n")
    rejected = subprocess.run(cmd, cwd=tmp_path, env=env, capture_output=True)
    assert rejected.returncode and not rejected.stdout and b'Expected project-local Python' in rejected.stderr

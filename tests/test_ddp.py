"""Configuration, fail-closed input handling, and opt-in real DDP tests."""

import argparse
import importlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
ddp = importlib.import_module("_scholar_ddp")
SPEC = json.loads((ROOT / "examples" / "ddp_classification.json").read_bytes())
LOCAL = ["--ddp-device", "cpu", "--ddp-backend", "gloo", "--ddp-nodes", "1",
         "--ddp-workers", "2", "--training-hours", "1"]
REMOTE = ["--ddp-nodes", "2", "--ddp-workers", "1", "--allow-ddp-network",
          "--master-addr", "127.0.0.1", "--master-port", "31030"]
REAL = pytest.mark.skipif(os.getenv("THINK_TANK_TEST_DDP") != "1", reason="requires project-local PyTorch")


def parse(*extra, device="ddp"):
    parser = argparse.ArgumentParser()
    ddp.add_args(parser)
    ddp.pyexp.add_training_args(parser)
    return ddp.configure(parser.parse_args([*LOCAL, *extra]), device)


def test_explicit_runtime_and_endpoint():
    cpu, endpoint = parse()
    assert cpu == dict(device="cpu", backend="gloo", nodes=1, workers=2, hours=1, gpu_ids=[], gpu_memory_percent=0)
    assert endpoint is None
    cuda, _ = parse("--ddp-device", "cuda", "--ddp-backend", "nccl")
    assert cuda["gpu_ids"] == [0, 1] and cuda["gpu_memory_percent"] == 85
    for ip in ("127.0.0.1", "10.20.30.40", "172.31.4.7", "192.168.9.9"):
        config, endpoint = parse(*REMOTE, "--master-addr", ip)
        assert config == dict(cpu, nodes=2, workers=1) and endpoint == (ip, 31030)
        assert ip not in ddp.guide(config)
    with pytest.raises(ValueError):
        parse(device="cpu")
    for extra in (["--ddp-workers", "1"], ["--ddp-nodes", "0"], ["--ddp-nodes", "33"],
                  ["--ddp-device", "cuda", "--gpu-ids", "1,1"], ["--ddp-device", "cuda", "--gpu-ids", "1"],
                  ["--ddp-backend", "nccl"], ["--gpu-memory-percent", "30"], ["--training-hours", "169"],
                  ["--allow-ddp-network"], ["--master-addr", "10.1.1.1"], ["--ddp-nodes", "2"],
                  [*REMOTE, "--ddp-nodes", "32", "--ddp-workers", "9"], [*REMOTE, "--master-port", "80"],
                  [*REMOTE, "--master-port", "65536"], REMOTE[:4] + REMOTE[5:]):
        with pytest.raises(ValueError):
            parse(*extra)
    for addr in ("localhost", "::1", "127.0.0.2", "example.org", "172.32.0.1", "0.0.0.0", "8.8.8.8", "169.254.1.1"):
        with pytest.raises(ValueError):
            parse(*REMOTE, "--master-addr", addr)
    for key in ("nodes", "workers", "hours", "gpu_memory_percent"):
        with pytest.raises(ValueError):
            ddp.validate(dict(cpu, **{key: False}))


def test_only_declarative_plans_and_distinct_target():
    assert ddp.parse(json.dumps(SPEC), False) == ddp.EXAMPLE
    csv = dict(SPEC, features=["x"], target="y", task="regression")
    assert ddp.metric(ddp.parse(json.dumps(csv), True)) == "mse"
    for bad in (dict(SPEC, code="print(4)"), dict(SPEC, steps=True), dict(SPEC, hidden=[]),
                dict(SPEC, learning_rate=float("nan")), dict(SPEC, optimizer="exec"), dict(SPEC, hidden=[65537]),
                dict(SPEC, features=["a"]), dict(SPEC, evaluation="eval"), dict(SPEC, checkpoint_every=200)):
        with pytest.raises(ddp.PlanError):
            ddp.parse(json.dumps(bad), False)
    for bad in (dict(csv, features=["y"]), dict(csv, features=["x", "x"]), SPEC):
        with pytest.raises(ddp.PlanError):
            ddp.parse(json.dumps(bad), True)
    for raw in ('{"task":"regression",' + json.dumps(SPEC)[1:], "print(4)", "[]", "0" * (129 * 1024)):
        with pytest.raises(ddp.PlanError):
            ddp.parse(raw, False)


@pytest.mark.skipif(os.name != "nt", reason="Windows worker bootstraps a venv with -S")
def test_windows_ddp_can_locate_cuda_wheels_without_an_activated_venv(tmp_path, monkeypatch):
    config, _ = parse()
    venv = tmp_path / "실험 환경"
    packages = venv / "Lib" / "site-packages"
    packages.mkdir(parents=True)
    monkeypatch.setattr(ddp.pyexp, "preflight", lambda *a, **kw: dict(python="3.15.2", torch="2.16.0+cu132"))
    monkeypatch.setattr(ddp.sandbox, "interpreter", lambda version: Path(sys.executable))
    monkeypatch.setattr(ddp.sandbox, "environment", lambda python: venv)
    _, command = ddp._runtime(config)
    command[-1] += "import site, json; print(json.dumps([sys.path, site.getsitepackages()]))"
    paths, sites = json.loads(subprocess.check_output(command))
    assert str(packages) in paths
    assert packages in map(Path, sites)


def test_project_patch_priority_and_uv_junction_replay(tmp_path, monkeypatch):
    sandbox = ddp.sandbox
    monkeypatch.setattr(sandbox, "ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "require_windows", lambda: None)
    root = tmp_path / ".uv-python"
    for patch in (2, 3, 4):
        base = root / f"cpython-3.15.{patch}-windows-x86_64-none"
        base.mkdir(parents=True)
        (base / "python.exe").touch()
    assert sandbox.windows_versions("3.15") == ["3.15.3", "3.15.4", "3.15.2"]
    assert sandbox.windows_versions("3.15.2") == ["3.15.2"]
    alias = root / "cpython-3.15-windows-x86_64-none"
    env = tmp_path / ".venv-3.15"
    (env / "Scripts").mkdir(parents=True)
    (env / "Scripts/python.exe").touch()
    (env / "pyvenv.cfg").write_text(f"home = {alias}\ninclude-system-site-packages = false\n", encoding="utf8")
    old = sandbox.interpreter("3.15.2")
    current = sandbox.interpreter("3.15.3")
    # Model uv changing its junction, including on hosts where symlinks require privileges.
    target = current.parent
    resolve = Path.resolve
    monkeypatch.setattr(Path, "resolve", lambda self, *a, **kw: target if self == alias else resolve(self, *a, **kw))
    assert sandbox.environment(current) == sandbox.environment(old) == env
    assert sandbox.interpreter("3.15.2") == old
    for target in (tmp_path / current.parent.name, root / "cpython-3.12.16-windows-x86_64-none"):
        target.mkdir()
        (target / "python.exe").touch()
        with pytest.raises(sandbox.Unavailable):
            sandbox.environment(old)

    (tmp_path / ".venv").mkdir()
    (env / "pyvenv.cfg").write_text(f"home = {old.parent}\ninclude-system-site-packages = false\n", encoding="utf8")
    assert sandbox.environment(current, create=True) == tmp_path / ".venv-3.15.3"
    assert sandbox.environment(old) == env


def test_linux_ddp_prefers_315_and_pins_the_probed_command(tmp_path, monkeypatch):
    config, _ = parse()
    monkeypatch.setattr(ddp.sandbox, "ROOT", tmp_path)
    versions = {".venv": "3.12.16", ".venv-3.15": "3.15.2"}
    for name, version in versions.items():
        env = tmp_path / name
        (env / "bin").mkdir(parents=True)
        (env / "bin/python").touch()
        (env / "pyvenv.cfg").write_text(f"version = {version}\ninclude-system-site-packages = false\n", encoding="utf8")
    missing = set()

    def probe(cmd, **kwargs):
        name = Path(cmd[0]).parents[1].name
        if name in missing:
            raise subprocess.CalledProcessError(1, cmd)
        return json.dumps(dict(python=versions[name], torch="2.14.1", cuda=None, gpus=0, gloo=True, nccl=False))

    monkeypatch.setattr(subprocess, "check_output", probe)
    info, command = ddp._linux_runtime(config, None, False)
    assert info["python"] == "3.15.2" and command[0] == str(tmp_path / ".venv-3.15/bin/python")
    assert ddp._linux_runtime(config, "3.12", False)[0]["python"] == "3.12.16"
    missing.add(".venv-3.15")
    assert ddp._linux_runtime(config, None, False)[0]["python"] == "3.12.16"
    with pytest.raises(ValueError, match="3.15.2"):
        ddp._linux_runtime(config, "3.15.2", False)

    missing.clear()
    # A patch-specific match takes priority over the venv's name.
    versions[".venv"] = "3.15.3"
    (tmp_path / ".venv/pyvenv.cfg").write_text(
        "version_info = 3.15\ninclude-system-site-packages = false\n", encoding="utf8")
    for requested in (None, "3.15", "3.15.3"):
        info, command = ddp._linux_runtime(config, requested, False)
        assert info["python"] == "3.15.3" and command[0] == str(tmp_path / ".venv/bin/python")
    assert ddp._linux_runtime(config, "3.15.2", False)[0]["python"] == "3.15.2"
    missing.add(".venv")
    assert ddp._linux_runtime(config, None, False)[0]["python"] == "3.15.2"
    with pytest.raises(ValueError, match="3.15.3"):
        ddp._linux_runtime(config, "3.15.3", False)
    dedicated = tmp_path / ".venv-3.15.3"
    (dedicated / "bin").mkdir(parents=True)
    (dedicated / "bin/python").touch()
    (dedicated / "pyvenv.cfg").write_text("include-system-site-packages = false\n", encoding="utf8")
    versions[dedicated.name] = "3.15.2"
    assert ddp._linux_runtime(config, None, False)[1][0] == str(tmp_path / ".venv-3.15/bin/python")
    versions[dedicated.name] = "3.15.3"
    assert ddp._linux_runtime(config, None, False)[1][0] == str(dedicated / "bin/python")


def test_reject_before_workers_and_keep_endpoint_out_of_result(tmp_path, monkeypatch):
    config, endpoint = parse(*REMOTE)
    monkeypatch.setattr(ddp, "_runtime", lambda c, version: (dict(ddp_config=c, world_size=2), []))
    monkeypatch.setattr(ddp, "_launch", lambda *a: pytest.fail("no workers expected"))
    primary = dict(code=json.dumps(SPEC))
    for other in (SPEC, dict(SPEC, evaluation="aggregate", steps=200)):
        result = ddp.compare(dict(kind="synthetic", metrics=[{"key": "accuracy"}]), [], primary,
                             dict(code=json.dumps(other)), None, tmp_path, config, endpoint=endpoint)
        assert not result["passed"] and "replicate" in result["errors"]
        assert endpoint[0] not in json.dumps(result)
    for verify in (False, True):
        wrong = dict(code=json.dumps(dict(SPEC, evaluation="aggregate")))
        result = ddp.compare(dict(kind="synthetic", metrics=[{"key": "accuracy"}]), [], wrong, wrong,
                             None, tmp_path, config, endpoint=endpoint, verify=verify)
        assert set(result["errors"]) == {"experiment"}
    assert not list(tmp_path.iterdir())


def test_membership_is_explicit_and_checked_before_spawn(tmp_path):
    config, endpoint = parse(*REMOTE)
    for rank in (-1, 0, 2, True):
        with pytest.raises(ValueError):
            ddp._launch(tmp_path, config, endpoint, rank, None, None)
    with pytest.raises(ValueError):
        ddp._launch(tmp_path, config, None, 1, None, None)


def _pair(action, plan, output, csv, *, interrupt=False):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    args = [*LOCAL[:4], *LOCAL[-2:], *REMOTE[:-1], port]
    command = [sys.executable, "-B", "-X", "utf8", str(ddp.WORKER)]
    children = []
    try:
        for role in ([action, str(plan), str(output), "--csv", str(csv)], ["join", "--node-rank", "1"]):
            children.append(subprocess.Popen(command + role + args, cwd=ROOT, stdout=subprocess.PIPE,
                                             stderr=subprocess.STDOUT, encoding="utf8"))
        if interrupt:
            slot = output / ".training"
            path = slot / "experiment" / "progress.safetensors"
            deadline = time.monotonic() + 120
            while (not path.exists() and all(p.poll() is None for p in children)
                   and time.monotonic() < deadline):
                time.sleep(0.02)
            if path.exists():
                (slot / "pause.request").touch()
        logs = [child.communicate(timeout=150)[0] for child in children]
        assert all(("127.0.0.1" not in log) for log in logs)
        if interrupt:
            assert all(child.returncode != 0 for child in children) and all("일시정지" in log for log in logs), logs
            assert path.is_file() and not (output / "model.safetensors").exists()
            with path.open("rb") as f:
                header = json.loads(f.read(int.from_bytes(f.read(8), "little")))
            step = json.loads(header["__metadata__"]["state"])["step"]
            assert 0 < step < json.loads(plan.read_bytes())["steps"]
        else:
            assert all(p.returncode == 0 for p in children), logs
            return json.loads(logs[0])
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
            child.wait(timeout=30)


@REAL
def test_remote_pause_rejoin_and_fresh_replay(tmp_path):
    """Separate coordinator and join processes, a new TCP port for each launch, no shared run path on join."""
    csv = tmp_path / "회귀.csv"
    csv.write_text("x,z,y\n1,,3\n" + "".join(f"{i%19},{i%7},{i%19/19+i%7/7}\n" for i in range(513)), encoding="utf8")
    plan, output = tmp_path / "plan.json", tmp_path / "회귀 결과"
    spec = dict(SPEC, task="regression", features=["x", "z"], target="y", steps=700, checkpoint_every=50)
    plan.write_text(json.dumps(spec), encoding="utf8")
    _pair("run", plan, output, csv, interrupt=True)
    first = _pair("run", plan, output, csv)
    assert first["passed"] and first["training"]["experiment"]["steps"] == 700
    assert first["values"]["experiment"]["mse"] < 0.01
    assert first["dataset_sha256"] == ddp.digest_file(csv)
    assert not (output / ".training").exists()
    assert _pair("verify", plan, output, csv) == first
    assert "127.0.0.1" not in (output / "results.json").read_text(encoding="utf8")


@REAL
def test_local_two_ranks_retrain_and_detect_tampering(tmp_path):
    options, _ = parse()
    plan = dict(kind="synthetic", metrics=[dict(key="accuracy")])
    args = (plan, [], dict(code=json.dumps(SPEC)), dict(code=json.dumps(dict(SPEC, evaluation="aggregate"))),
            None, tmp_path, options)
    result = ddp.compare(*args)
    assert result["passed"] and result["runtime"]["world_size"] == 2
    assert result["values"]["experiment"] == result["values"]["replicate"]
    assert result["values"]["experiment"]["accuracy"] > 0.90
    model = tmp_path / "scholar" / "model.safetensors"
    assert result["model_sha256"] == ddp.digest_file(model)
    assert not (model.parent / ".training").exists()
    with model.open("r+b") as stream:
        stream.seek(-1, os.SEEK_END)
        value = stream.read(1)[0]
        stream.seek(-1, os.SEEK_END)
        stream.write(bytes([value ^ 1]))
    with pytest.raises(ValueError, match="해시"):
        ddp.compare(*args, verify=True)

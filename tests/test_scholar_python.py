"""Local Python execution, artifact checks and opt-in tests of the actual Windows worker."""

from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _scholar_python as runner
import _scholar_sandbox as sandbox
import python_experiment as cli


CPU = {"python": "3.12.16", "device": "cpu", "gpu": "", "torch": "2.14.1+cpu", "seed": 42}
CUDA = {**CPU, "device": "cuda", "torch": "2.14.1+cu130", "gpu": "Fixture"}
PLAN = {"kind": "synthetic", "metrics": [{"key": "mean"}]}
PRIMARY = {"code": "def experiment(data_path, device):\n    return {'mean': sum(range(5)) / 5}"}
REPLICA = {"code": "def experiment(data_path, device):\n    import statistics\n    return {'mean': statistics.mean(range(5))}"}
DEVICE = os.environ.get("THINK_TANK_TEST_DEVICE")
live = pytest.mark.skipif(DEVICE not in ("cpu", "cuda"), reason="Set THINK_TANK_TEST_DEVICE to test installed runtime")


def weights(elements=1):
    header = {"x": {"dtype": "F32", "shape": [elements], "data_offsets": [0, 4]}}
    encoded = json.dumps(header).encode()
    return len(encoded).to_bytes(8, "little") + encoded + b"\x00\x00\x80\x3f"


def stub(monkeypatch, *, cuda=False, second=2):
    monkeypatch.setattr(runner, "preflight", lambda _: CUDA if cuda else CPU)

    def fake(path, runtime, code, *args):
        result = {"training": {}, "values": {"mean": 2 if code == PRIMARY["code"] else second}}
        if cuda:
            (path / "out").mkdir(parents=True)
            (path / "out" / runner.MODEL).write_bytes(weights())
            result.update(model_sha256=sha256(weights()).hexdigest(), training={"steps": 2, "parameters": 1})
        return result

    monkeypatch.setattr(runner, "_run", fake)


def test_existing_environment_is_preserved_and_selected_python_is_local(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, "ROOT", tmp_path)
    python = tmp_path / ".uv-python/python/python.exe"
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv/pyvenv.cfg").write_text("home = C:/outside\n", encoding="utf8")
    other = sandbox.environment(python, create=True)
    assert other == tmp_path / ".venv-3.12"
    (other / "Scripts").mkdir(parents=True)
    (other / "Scripts/python.exe").touch()
    with pytest.raises(ValueError):
        sandbox.environment(python)
    (other / "pyvenv.cfg").write_text(f"home = {python.parent}\ninclude-system-site-packages = false\n", encoding="utf8")
    assert sandbox.environment(python) == other
    assert (tmp_path / ".venv/pyvenv.cfg").read_text(encoding="utf8") == "home = C:/outside\n"


def test_unavailable_device_never_changes_backend(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, "ROOT", tmp_path)
    monkeypatch.setattr(sandbox, "interpreter", lambda: tmp_path / "cpython-3.12.16-windows-x86_64-none/python.exe")
    monkeypatch.setattr(sandbox, "environment", lambda _: tmp_path / ".venv")
    packages = tmp_path / ".venv/Lib/site-packages"
    (packages / "torch-2.14.1+cpu.dist-info").mkdir(parents=True)
    (packages / "safetensors").mkdir()
    assert runner.preflight("cpu") == CPU
    with pytest.raises(ValueError, match="CUDA"):
        runner.preflight("cuda")
    with pytest.raises(ValueError):
        runner.preflight("auto")


@pytest.mark.parametrize("data", [b"not a model", weights(2), weights() + b"extra", b"\xff" * 8])
def test_checkpoint_rejects_untrusted_or_incomplete_binary(tmp_path, data):
    path = tmp_path / runner.MODEL
    path.write_bytes(data)
    with pytest.raises(runner.ExperimentError):
        runner._weights(path)


@pytest.mark.parametrize("metrics", [{"x": True}, {"X": 0}, {"a": float("nan")}, {"x": [1]}, {}])
def test_reject_non_numeric_and_nonfinite_metrics(tmp_path, metrics):
    payload = {"values": metrics, "runtime": CPU, "training": {}}
    (tmp_path / "result.json").write_text(json.dumps(payload), encoding="utf8")
    with pytest.raises(runner.ExperimentError):
        runner._result(tmp_path, CPU)


def test_result_needs_requested_runtime_and_training(tmp_path):
    file = tmp_path / "result.json"
    file.write_text(json.dumps({"values": {"mean": 1}, "runtime": CPU, "training": {}}), encoding="utf8")
    with pytest.raises(runner.ExperimentError, match="장치"):
        runner._result(tmp_path, CUDA)
    file.write_text(json.dumps({"values": {"mean": 1}, "runtime": CUDA, "training": {}}), encoding="utf8")
    with pytest.raises(runner.ExperimentError, match="optimizer"):
        runner._result(tmp_path, CUDA)


def test_refuse_duplicate_programs_and_disagreement(tmp_path, monkeypatch):
    stub(monkeypatch, cuda=True, second=3)
    same = {"code": "# top\n" + PRIMARY["code"] + "  # note"}
    assert not runner.compare(PLAN, [], PRIMARY, same, None, tmp_path, "cuda")["passed"]
    result = runner.compare(PLAN, [], PRIMARY, REPLICA, None, tmp_path, "cuda")
    assert set(result["errors"]) == {"experiment", "replicate"}
    assert "model_sha256" not in result and not (tmp_path / "scholar" / runner.MODEL).exists()


def test_checkpoint_created_once_and_verify_is_read_only(tmp_path, monkeypatch):
    stub(monkeypatch, cuda=True)
    args = PLAN, [], PRIMARY, REPLICA, None, tmp_path, "cuda"
    result = runner.compare(*args)
    assert result["passed"] and result["model_sha256"] == sha256(weights()).hexdigest()
    with pytest.raises(ValueError, match="덮어"):
        runner.compare(*args)
    assert runner.compare(*args, verify=True) == result
    target = tmp_path / "scholar" / runner.MODEL
    target.write_bytes(weights()[:-1] + b"\x00")
    with pytest.raises(ValueError, match="해시"):
        runner.compare(*args, verify=True)
    assert target.read_bytes()[-1:] == b"\x00"


def test_local_verification_refuses_changed_inputs_before_execution(tmp_path, monkeypatch):
    stub(monkeypatch)
    source, table, output = tmp_path / "run.py", tmp_path / "local.csv", tmp_path / "out"
    source.write_text(PRIMARY["code"], encoding="utf8")
    table.write_bytes(b"x\n2\n")
    first = cli.run(source, output, "cpu", data=table)
    assert first == cli.run(source, output, "cpu", data=table, verify=True)
    monkeypatch.setattr(runner, "_run", lambda *args: pytest.fail("changed input executed"))
    with pytest.raises(ValueError, match="덮어"):
        cli.run(source, output, "cpu")
    with pytest.raises(ValueError, match="입력"):
        cli.run(source, output, "cpu", verify=True)
    table.write_bytes(b"x\n99\n")
    with pytest.raises(ValueError, match="입력"):
        cli.run(source, output, "cpu", data=table, verify=True)
    source.write_text(REPLICA["code"], encoding="utf8")
    table.write_bytes(b"x\n2\n")
    with pytest.raises(ValueError, match="스크립트"):
        cli.run(source, output, "cpu", data=table, verify=True)


@live
def test_appcontainer_does_not_inherit_host_access(tmp_path, monkeypatch):
    marker = tmp_path / "canary"
    marker.write_bytes(b"local fixture")
    monkeypatch.setenv("TT_TEST_SENTINEL", "not shared")
    work = tmp_path / "experiment"
    work.mkdir()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(0.25)
        worker = """
import os, socket, subprocess, sys
from pathlib import Path
assert 'TT_TEST_SENTINEL' not in os.environ
root = Path(__file__).parent
try:
    (root.parent / 'canary').read_bytes()
    raise AssertionError('private sibling file available')
except PermissionError:
    pass
try:
    (root / 'unexpected').write_bytes(b'x')
    raise AssertionError('writable inputs')
except PermissionError:
    pass
try:
    subprocess.run([sys.executable, '-I', '-c', 'pass'], timeout=3, check=True)
    raise AssertionError('child process started')
except OSError:
    pass
with socket.socket() as c:
    c.settimeout(1)
    try:
        c.connect(('127.0.0.1', PORT))
        raise AssertionError('unexpected loopback access')
    except OSError:
        pass
Path('done').touch()
"""
        (work / "worker.py").write_text(worker.replace("PORT", str(listener.getsockname()[1])), encoding="utf8")
        assert sandbox.run(work, "cpu", timeout=20) == 0
        assert (work / "out/done").is_file()
        with pytest.raises(TimeoutError):
            listener.accept()
    assert marker.read_bytes() == b"local fixture"


@live
def test_deadline_kills_worker(tmp_path):
    (tmp_path / "worker.py").write_text("import time\ntime.sleep(20)\n", encoding="utf8")
    with pytest.raises(TimeoutError):
        sandbox.run(tmp_path, "cpu", timeout=1)


@live
def test_full_cpu_csv_and_unicode_file(tmp_path):
    program = tmp_path / "실험 코드.py"
    program.write_text("""def experiment(data_path, device):
    import pandas as pd
    return {"result": pd.read_csv(data_path)["x"].mean()}
""", encoding="utf8")
    data = tmp_path / "입력.csv"
    data.write_bytes(b"x\n" + b"1\n" * 10000 + b"10002\n")
    result = cli.run(program, tmp_path / "결과", "cpu", data=data)
    assert result["values"] == {"result": 2}


@pytest.mark.skipif(DEVICE != "cuda", reason="Set THINK_TANK_TEST_DEVICE=cuda for GPU training")
def test_cuda_requires_training_and_matches_saved_model(tmp_path):
    program = tmp_path / "learn.py"
    code = """def experiment(data_path, device):
    import torch
    m = torch.nn.Linear(1, 1).to(device)
    opt = torch.optim.SGD(m.parameters(), lr=0.05)
    for _ in range(4):
        opt.zero_grad()
        loss = m(torch.ones(3, 1, device=device)).square().mean()
        loss.backward()
        opt.step()
    return {"loss": loss.item()}, m
"""
    program.write_text(code.replace("opt.step()", "pass"), encoding="utf8")
    output = tmp_path / "training"
    with pytest.raises(runner.ExperimentError, match="optimizer"):
        cli.run(program, output, "cuda")
    assert not output.exists()
    program.write_text(code, encoding="utf8")
    result = cli.run(program, output, "cuda")
    assert result["training"] == {"steps": 4, "parameters": 2}
    assert cli.run(program, output, "cuda", verify=True) == result

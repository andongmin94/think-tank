"""CUDA budget, device participation, checkpoint and cold replay checks."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _scholar_python as runner
import _scholar_sandbox as sandbox
import _scholar_training as training
import python_experiment as cli


BUDGET = {"hours": 24, "gpu_memory_percent": 85, "gpu_ids": [0]}
MULTI = {**BUDGET, "gpu_ids": [3, 1]}
GPU_TEST = os.environ.get("THINK_TANK_TEST_DEVICE") == "cuda"


def parse(*flags, device="cuda"):
    parser = argparse.ArgumentParser()
    runner.add_training_args(parser)
    return runner.training_budget(parser.parse_args(flags), device)


def test_defaults_upper_bounds_and_ordered_visible_ordinals(tmp_path, monkeypatch):
    assert parse() is None and sandbox.max_seconds("cuda", None) == 600
    assert parse("--training-hours", "24") == BUDGET
    upper = parse("--training-hours", "168", "--gpu-memory-percent", "100", "--gpu-ids", "3,1")
    assert upper == {**MULTI, "hours": 168, "gpu_memory_percent": 100}
    assert sandbox.max_seconds("cuda", upper) == 604800
    monkeypatch.setenv("SystemRoot", "test")
    block = sandbox._environment(tmp_path / "python.exe", tmp_path, "cuda", upper)
    assert "CUDA_VISIBLE_DEVICES=3,1" in "".join(block).split("\0")
    guide = runner.guide("cuda", upper)
    assert "604800 s" in guide and "2 local CUDA" in guide and "32 GiB" in guide
    assert "512 MiB" in runner.guide("cuda") and "TRAINING" not in runner.guide("cpu")


@pytest.mark.parametrize("option,value", [
    ("--training-hours", "0"), ("--training-hours", "169"),
    ("--gpu-memory-percent", "0"), ("--gpu-memory-percent", "101"),
    ("--gpu-ids", "2,2"), ("--gpu-ids", "2,02"), ("--gpu-ids", "32"),
    ("--gpu-ids", ""), ("--gpu-ids", "0,"), ("--gpu-ids", "0,,1"), ("--gpu-ids", "all"),
])
def test_reject_invalid_limits(option, value):
    with pytest.raises(ValueError):
        parse("--training-hours", "1", option, value)


def test_reject_unconfirmed_or_untyped_limits():
    with pytest.raises(ValueError):
        parse("--gpu-ids", "0")
    with pytest.raises(ValueError):
        parse("--training-hours", "1", device="cpu")
    for bad in ({"gpu_ids": [False]}, {"hours": True}, {"gpu_memory_percent": 99.9}, {"extra": "value"}):
        with pytest.raises(ValueError):
            sandbox.max_seconds("cuda", {**BUDGET, **bad})


def test_multi_gpu_backward_is_required_even_with_all_devices_visible(monkeypatch, tmp_path):
    """Simulate replica hooks without pretending these allocations used physical CUDA devices."""
    class Module:
        def to(self, device):
            assert device == "cuda:0"
            return self

        def register_forward_hook(self, callback):
            self.observe = callback

    class Tensor:
        requires_grad = True

        def register_hook(self, hook):
            self.backward = hook

    torch = SimpleNamespace(Tensor=Tensor, nn=SimpleNamespace(DataParallel=lambda m, device_ids: (m, device_ids)))
    monkeypatch.setitem(sys.modules, "torch", torch)
    api = training.Training(2, tmp_path, None, ValueError)
    model = api.parallelize(Module())
    assert model[1] == [0, 1]
    tensors = [Tensor(), Tensor()]
    model[0].observe(None, None, {"logits": tensors})
    tensors[0].backward(SimpleNamespace(device=SimpleNamespace(index=0)))
    with pytest.raises(ValueError, match="parallel"):
        api.check_devices(model, {0})
    tensors[1].backward(SimpleNamespace(device=SimpleNamespace(index=1)))
    api.check_devices(model, {0})
    split = training.Training(2, tmp_path, None, ValueError)
    with pytest.raises(ValueError, match="parallel"):
        split.check_devices(Module(), {0})
    split.check_devices(Module(), {0, 1})


def test_program_timeout_leaves_only_matching_checkpoint_and_verify_never_reads_it(tmp_path, monkeypatch):
    runtime = {"device": "cuda", "training_budget": BUDGET, "python": "3.15.2"}
    root = tmp_path / ".training"
    names = ("experiment", "replicate")

    def interrupted(folder, device, *, timeout, budget, slot, python_version):
        assert python_version == "3.15.2"
        assert slot == root / "experiment" and budget == BUDGET and timeout is None
        assert sandbox.max_seconds(device, budget) == 86400
        (slot / training.CHECKPOINT).write_bytes(b"completed checkpoint")
        raise TimeoutError

    monkeypatch.setattr(sandbox, "run", interrupted)
    with pytest.raises(ValueError, match="재개"), runner.workspaces(root, runtime, [1], names, False) as slots:
        runner._run(tmp_path / "job", runtime, "pass", slot=slots["experiment"])
    with pytest.raises(ValueError, match="체크포인트"), runner.workspaces(root, runtime, [2], names, False):
        pytest.fail("changed job was allowed to resume")
    with runner.workspaces(root, runtime, [1], names, True) as slots:
        assert slots == {}
    with runner.workspaces(root, runtime, [1], names, False) as slots:
        assert (slots["experiment"] / training.CHECKPOINT).read_bytes() == b"completed checkpoint"
        assert not list(slots["replicate"].iterdir())
    assert not root.exists()


def test_unknown_files_and_invalid_pause_are_preserved(tmp_path):
    ticket = tmp_path / "pause.request"
    ticket.write_text("not a pause", encoding="ascii")
    with pytest.raises(ValueError):
        sandbox.consume_pause(tmp_path)
    assert ticket.read_text(encoding="ascii") == "not a pause"
    root = tmp_path / ".training"
    with pytest.raises(ValueError), training.workspaces(root, {}, ["experiment"]) as slots:
        marker = slots["experiment"] / "unrelated"
        marker.write_bytes(b"preserve")
    assert marker.read_bytes() == b"preserve"


def test_model_size_limit_can_be_larger_only_with_training_budget(tmp_path, monkeypatch):
    model = tmp_path / runner.MODEL
    header = json.dumps({"x": {"shape": [2], "dtype": "F32", "data_offsets": [0, 8]}}).encode()
    model.write_bytes(len(header).to_bytes(8, "little") + header + bytes(8))
    monkeypatch.setattr(runner, "MAX_MODEL", 4)
    with pytest.raises(ValueError):
        runner._weights(model)
    assert runner._weights(model, BUDGET) == runner.digest_file(model)
    monkeypatch.setattr(training, "MODEL_LIMIT", 4)
    with pytest.raises(ValueError):
        runner._weights(model, BUDGET)


@pytest.mark.skipif(not GPU_TEST, reason="Set THINK_TANK_TEST_DEVICE=cuda for real pause, resume and cold replay")
def test_interrupted_adamw_dropout_and_rng_replay(tmp_path):
    code = (ROOT / "examples/cuda_training.py").read_text(encoding="utf8")
    code = code.replace("    training = ", "    import time, random, numpy as np\n    training = ")
    code = code.replace("        y = ", "        x += random.random() + np.random.random()\n        y = ")
    code = code.replace("scheduler=schedule)\n    model.eval()",
                        "scheduler=schedule)\n            if step == 40:\n                time.sleep(2)\n    model.eval()")
    program = tmp_path / "학습.py"
    program.write_text(code, encoding="utf8")
    output, root = tmp_path / "결과", tmp_path / ".결과.training"
    checkpoint = root / "experiment" / training.CHECKPOINT
    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(cli.run, program, output, "cuda", budget=BUDGET)
        end = time.monotonic() + 90
        while not checkpoint.is_file() and not job.done() and time.monotonic() < end:
            time.sleep(0.05)
        if job.done():
            pytest.fail(f"worker finished without pausing: {job.result()}")
        assert checkpoint.exists()
        (root / "pause.request").touch(exist_ok=False)
        with pytest.raises(ValueError, match="일시정지"):
            job.result(timeout=10)
    assert not output.exists()
    with checkpoint.open("rb") as stream:
        info = json.loads(stream.read(int.from_bytes(stream.read(8), "little")))["__metadata__"]
    assert json.loads(info["state"])["step"] == 40
    with pytest.raises(ValueError, match="체크포인트"):
        cli.run(program, output, "cuda", budget={**BUDGET, "hours": 23})
    resumed = cli.run(program, output, "cuda", budget=BUDGET)
    assert resumed["training"]["steps"] == 120 and not root.exists()
    assert cli.run(program, output, "cuda", budget=BUDGET, verify=True) == resumed


@pytest.mark.parametrize("example", ["cuda_training.py", "cuda_model_parallel.py"])
@pytest.mark.skipif(not os.environ.get("THINK_TANK_TEST_GPU_IDS"), reason="Explicit physical GPU IDs required")
def test_real_multiple_gpus_and_cold_replay(tmp_path, example):
    budget = parse("--training-hours", "1", "--gpu-ids", os.environ["THINK_TANK_TEST_GPU_IDS"])
    assert len(budget["gpu_ids"]) > 1
    program, output = ROOT / "examples" / example, tmp_path / "result"
    report = cli.run(program, output, "cuda", budget=budget)
    assert len(report["runtime"]["gpus"]) == len(budget["gpu_ids"])
    assert report == cli.run(program, output, "cuda", budget=budget, verify=True)

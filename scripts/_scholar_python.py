"""Explicit CPU or CUDA experiments. No generated code is imported by this process."""

from contextlib import nullcontext
import ctypes
from hashlib import sha256
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
import tokenize

from _publication_files import digest_file, ensure_unlinked
import _scholar_sandbox as sandbox


MAX_CODE = 128 * 1024
MAX_MODEL = 512 * 1024**2
MODEL = "model.safetensors"
SEED = 42
METRIC = re.compile(r"[a-z][a-z0-9_]{0,39}")


def _python_request(value):
    if value == "3.12" or re.fullmatch(r"3\.15(?:\.(?:0|[1-9]\d{0,2}))?", value):
        return value
    raise ValueError("Expected 3.15, 3.15.x or 3.12")


def add_training_args(parser):
    parser.add_argument("--python-version", type=_python_request, metavar="{3.15.x,3.15,3.12}",
                        help=f"Pin a project worker for compatibility or replay. Default: prefer {sandbox.PREFERRED}.")
    parser.add_argument("--training-hours", type=int, metavar="N",
                        help="Opt into 1-168 hours per CUDA implementation, 64 GiB RAM and up to 32 GiB weights")
    parser.add_argument("--gpu-memory-percent", type=int, metavar="P",
                        help="PyTorch allocation ceiling per GPU with --training-hours (1-100, default 85)")
    parser.add_argument("--gpu-ids", metavar="0,1",
                        help="Ordered CUDA device IDs with --training-hours (default 0)")


def training_budget(args, device):
    hours = getattr(args, "training_hours", None)
    raw = getattr(args, "gpu_ids", None)
    percent = getattr(args, "gpu_memory_percent", None)
    if hours is None:
        if raw is not None or percent is not None:
            raise ValueError("GPU 목록과 메모리 설정에는 --training-hours N이 필요합니다.")
        return None
    raw = "0" if raw is None else raw
    if not isinstance(raw, str) or len(raw) > 95 or not re.fullmatch(r"[0-9]{1,2}(?:,[0-9]{1,2})*", raw):
        raise ValueError("--gpu-ids는 0 또는 0,1처럼 지정하세요.")
    budget = {"hours": hours, "gpu_ids": [int(i) for i in raw.split(",")],
              "gpu_memory_percent": 85 if percent is None else percent}
    sandbox.max_seconds(device, budget)
    return budget


def guide(device, budget=None, *, python_version=None):
    seconds = sandbox.max_seconds(device, budget)
    ram = 64 if budget else 12
    both = f"""Write ordinary Python {python_version or sandbox.PREFERRED}, defining experiment(data_path, device). It is called once.
data_path is a read-only CSV filename when a dataset is supplied, otherwise None. Actually load
that file when supplied. Use the planned missing-value rules. PAPERS is a list of public metadata
dicts if needed. Installed packages: numpy, scipy, pandas, sklearn and torch. No network, subprocesses,
external files or package installs. Do not access the environment or write any output files. There
is one process, one CPU thread per numerical library, at most {ram} GiB committed RAM and {seconds} s per
implementation. Use no data-loader workers. Python, NumPy and torch start at seed 42 with deterministic
torch algorithms. Preserve model initialization, input order, split and training exactly as planned.
Use only the registered metric keys. Return finite built-in numeric values, not strings or arrays.
Compute metrics at full precision. No hardcoded results. No top-level invocation of experiment."""
    if device == "cpu":
        return both + "\nThe device string is 'cpu'. Return a dict of metric names to Python numbers."
    if device != "cuda":
        raise ValueError("장치는 cpu 또는 cuda로 지정하세요.")
    limit = "32 GiB" if budget else "512 MiB"
    both += f"""
The device string is 'cuda'. Train an actual PyTorch nn.Module on that GPU. Use a torch.optim
optimizer, loss.backward() and optimizer.step() with nonzero updates. Do not use torch.compile.
Return (metrics_dict, trained_model), with the model still on CUDA. Its state_dict must be dense
finite tensors totaling at most {limit}. The runner saves weights. Use float32 or float64 as
registered. Use eval() and no_grad() on the held-out set, independent of training. Use identical
training in both programs. Check the same metrics with distinct evaluation calculations."""
    if not budget:
        return both
    count = len(budget["gpu_ids"])
    return both + f"""
The injected TRAINING object manages {count} local CUDA device(s), each with a PyTorch allocator limit
of {budget['gpu_memory_percent']}%. Use model = TRAINING.parallelize(model) BEFORE creating the optimizer.
Use a batch large enough to give every device work, preferably a multiple of {count}. For a model too
large for one GPU, instead place different trainable layers on each entry of TRAINING.devices and move
intermediate tensors to the next layer's device. Each device must contribute a backward gradient.
Use a single optimizer. After setup, start = TRAINING.restore(model, optimizer), then iterate from
start to the same planned number of update steps. Periodically call TRAINING.save(completed_steps,
model, optimizer) after optimizer.step(), before the last update only. Save at least once before
the final step for multi-step runs. If using a scheduler or GradScaler pass scheduler= or scaler=
to both calls. Default Python, NumPy and Torch RNGs are restored. Use reproducible batch indices
derived from the absolute step. No custom generators. Recompute metrics from the final model."""


def _packages(version, device, ddp, llm):
    python = sandbox.interpreter(version)
    packages = sandbox.environment(python) / "Lib" / "site-packages"
    wheels = list(packages.glob("torch-*.dist-info"))
    required = ["numpy", "torch", "safetensors"]
    if not ddp:
        required.extend(("pandas", "scipy", "sklearn"))
    if llm:
        required.extend(("transformers", "peft", "tokenizers"))
    missing = [name for name in required if not (packages / name).is_dir()]
    if len(wheels) != 1 or missing:
        raise sandbox.Unavailable(f"Python {version} 패키지를 확인하세요. {', '.join(missing) or 'PyTorch'}")
    torch = wheels[0].name.removeprefix("torch-").removesuffix(".dist-info")
    # Windows CPython 3.15 can crash on shutdown after backward() with this build.
    if sandbox.series(version) == "3.15" and torch.partition("+")[0] == "2.14.1":
        raise sandbox.Unavailable("Windows Python 3.15에서 PyTorch 2.14.1은 종료 오류가 있어 제외합니다. "
                                  "setup_experiments.py로 2.16.0을 설치하세요.")
    if device == "cuda" and "+cu" not in torch:
        raise sandbox.Unavailable(f"Python {version}에 CUDA용 PyTorch가 없습니다.")
    return torch


def preflight(device, budget=None, *, python_version=None, ddp=False, llm=False):
    """Choose a worker before running any code. Hardware and training failures never switch versions."""
    sandbox.max_seconds(device, budget)
    if device not in ("cpu", "cuda"):
        raise ValueError("장치는 cpu 또는 cuda로 지정하세요.")
    errors = []
    for version in sandbox.windows_versions(python_version):
        try:
            torch = _packages(version, device, ddp, llm)
            break
        except sandbox.Unavailable as exc:
            errors.append(str(exc))
    else:
        detail = " ".join(errors)
        target = python_version or sandbox.VERSION
        requested = target if sandbox.series(target) == sandbox.VERSION else sandbox.series(target)
        setup = f"python scripts/setup_experiments.py --device {device} --python-version {requested}"
        extra = " requirements-llm.txt도 확인하세요." if llm else ""
        raise sandbox.Unavailable(f"사용할 수 있는 Python {target} 실험 환경이 없습니다. {detail} {setup}{extra}")
    runtime = {"device": device, "python": version, "torch": torch, "gpu": "", "seed": SEED}
    if device == "cuda":
        try:
            driver = ctypes.WinDLL(str(Path(os.environ["SystemRoot"]) / "System32" / "nvcuda.dll"))
            count = ctypes.c_int()
            name = ctypes.create_string_buffer(160)
            if driver.cuInit(0) or driver.cuDeviceGetCount(ctypes.byref(count)) or count.value < 1:
                raise ValueError("사용 가능한 NVIDIA CUDA 장치를 찾지 못했습니다.")
            names = []
            for index in budget["gpu_ids"] if budget else [0]:
                if index >= count.value or driver.cuDeviceGetName(name, len(name), index):
                    raise ValueError(f"CUDA GPU {index}번을 사용할 수 없습니다. 확인된 장치는 {count.value}개입니다.")
                names.append(name.value.decode("utf8", errors="replace"))
            runtime["gpu"] = names[0]
            if budget:
                runtime.update(training_budget=budget, gpus=names)
        except (OSError, AttributeError) as exc:
            raise ValueError("NVIDIA CUDA 드라이버와 GPU가 필요합니다.") from exc
    return runtime


# The complete worker runs in the container. It has no import path into Think Tank or the project.
_WORKER = r'''
import json
import math
import numbers
import os
from pathlib import Path
import platform
import random
import runpy
import sys
import traceback

out = Path.cwd()
root = Path(__file__).parent
device = sys.argv[1]
venv = Path(sys.argv[2])
sys.prefix = sys.exec_prefix = os.environ["VIRTUAL_ENV"] = str(venv)
sys.path.insert(0, str(venv / "Lib" / "site-packages"))
source = root / "experiment.py"
data = root / "dataset.csv"
read_data = False


class ContractError(Exception):
    pass


def observe(event, args):
    global read_data
    if event == "open" and isinstance(args[0], (str, bytes)):
        if os.path.normcase(os.path.abspath(os.fsdecode(args[0]))) == os.path.normcase(str(data)):
            read_data = True


def main():
    import numpy as np
    import torch
    from safetensors.torch import save_file

    cuda = device == "cuda"
    if cuda and not torch.cuda.is_available():
        raise ContractError("cuda")
    config = root / "training.json"
    options = json.loads(config.read_text(encoding="utf8")) if config.exists() else {}
    budget = options.get("budget")
    count = len(budget["gpu_ids"]) if budget else 1
    names = []
    if cuda:
        if torch.cuda.device_count() != count:
            raise ContractError("cuda")
        for index in range(count):
            torch.cuda.set_per_process_memory_fraction(budget["gpu_memory_percent"] / 100 if budget else 0.4, index)
            names.append(torch.cuda.get_device_name(index))
            torch.ones(1, device=f"cuda:{index}").item()
    info = {"device": device, "python": platform.python_version(), "torch": str(torch.__version__),
            "gpu": names[0] if cuda else "", "seed": 42}
    if budget:
        info.update(training_budget=budget, gpus=names)
    if not source.exists():
        import pandas, scipy, sklearn
        return {"runtime": info}

    random.seed(42)
    np.random.seed(42)
    torch.manual_seed(42)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark = False
    originals = {}
    completed = {}

    def steps(model):
        params = set(model.parameters())
        return sum(n for group, n in completed.items() if not group.isdisjoint(params))

    if budget:
        helper = runpy.run_path(str(root / "training.py"))
        fingerprint = helper["fingerprint"]
        trainer = helper["Training"](count, options.get("slot", out), steps, ContractError)
    if cuda:
        from torch.optim.optimizer import register_optimizer_step_pre_hook, register_optimizer_step_post_hook

        def before(optimizer, args, kwargs):
            for group in optimizer.param_groups:
                for param in group["params"]:
                    if param.is_cuda and param.grad is not None and param not in originals:
                        originals[param] = fingerprint(param) if budget else param.detach().to("cpu", copy=True)

        def after(optimizer, args, kwargs):
            group = frozenset(p for g in optimizer.param_groups for p in g["params"]
                              if p in originals and p.grad is not None)
            if group:
                completed[group] = completed.get(group, 0) + 1

        register_optimizer_step_pre_hook(before)
        register_optimizer_step_post_hook(after)

    papers = json.loads((root / "papers.json").read_text(encoding="utf8"))
    csv_path = str(data) if data.is_file() else None
    sys.addaudithook(observe)
    initial = {"PAPERS": papers}
    if budget:
        initial["TRAINING"] = trainer
    scope = runpy.run_path(str(source), init_globals=initial)
    fn = scope.get("experiment")
    if not callable(fn):
        raise ContractError("entry")
    value = fn(csv_path, device)
    if csv_path and not read_data:
        raise ContractError("input")
    training = {}
    if cuda:
        if not isinstance(value, tuple) or len(value) != 2 or not isinstance(value[1], torch.nn.Module):
            raise ContractError("model")
        value, model = value
        params = list(model.parameters())
        if not params or not all(p.is_cuda for p in params):
            raise ContractError("model")
        for index in range(count):
            torch.cuda.synchronize(index)
        trained = set(params) & set().union(*completed)
        if budget:
            updated = {p.device.index for p in trained if originals[p] != fingerprint(p)}
            if not updated:
                raise ContractError("update")
            trainer.check_devices(model, updated)
        elif not any(not torch.equal(originals[p], p.detach().cpu()) for p in trained):
            raise ContractError("update")
        state = model.state_dict()
        limit = helper["MODEL_LIMIT"] if budget else 512 * 1024**2
        if (not state or not all(isinstance(v, torch.Tensor) and v.layout == torch.strided for v in state.values())
                or sum(v.numel() * v.element_size() for v in state.values()) > limit):
            raise ContractError("large_weights" if budget else "weights")
        weights = {}
        for k, v in sorted(state.items()):
            cpu = v.detach().to("cpu", copy=True, memory_format=torch.contiguous_format)
            if any(not torch.isfinite(part).all().item() for part in cpu.reshape(-1).split(4194304)):
                raise ContractError("large_weights" if budget else "weights")
            weights[k] = cpu
        save_file(weights, str(out / "model.safetensors"))
        training = {"steps": steps(model) + (trainer.restored if budget else 0),
                    "parameters": sum(p.numel() for p in params)}
    if not isinstance(value, dict) or not value:
        raise ContractError("metrics")
    values = {}
    for k, v in value.items():
        if isinstance(v, torch.Tensor) and v.numel() == 1:
            v = v.item()
        if not isinstance(k, str) or type(v) is bool or not isinstance(v, numbers.Real) or not math.isfinite(v):
            raise ContractError("metrics")
        values[k] = int(v) if isinstance(v, numbers.Integral) else float(v)
    return {"runtime": info, "values": values, "training": training}


try:
    result = main()
except BaseException as err:
    lines = [f.lineno for f in traceback.extract_tb(err.__traceback__) if f.filename == str(source)]
    result = {"error": str(err) if isinstance(err, ContractError) else type(err).__name__,
              "line": lines[-1] if lines else getattr(err, "lineno", 0)}
(out / "result.json").write_text(json.dumps(result, allow_nan=False), encoding="utf8")
'''

_ERRORS = {
    "cuda": "선택한 모든 CUDA 장치를 사용할 수 있어야 합니다.",
    "parallel": "TRAINING.parallelize와 충분한 배치 크기를 사용하거나 모든 선택 장치에서 가중치를 갱신하세요.",
    "restore": "학습 체크포인트 또는 TRAINING.restore 호출을 확인하세요.",
    "step": "TRAINING.restore 이후 실제 완료한 누적 optimizer.step 횟수로 저장하세요.",
    "checkpoint_size": "모델과 옵티마이저를 포함한 체크포인트는 최대 48 GiB입니다.",
    "large_weights": "확장 학습에서는 유한한 밀집 텐서 가중치만 최대 32 GiB까지 저장할 수 있습니다.",
    "entry": "experiment(data_path, device) 함수가 필요합니다.",
    "input": "제공한 CSV를 실험에서 열지 않았습니다.",
    "metrics": "유한한 수치 지표 딕셔너리를 반환하세요.",
    "model": "CUDA에서는 (지표 딕셔너리, GPU에 있는 학습된 nn.Module)을 반환하세요.",
    "update": "GPU에서 역전파 후 optimizer.step()으로 바뀐 모델 파라미터가 없습니다.",
    "weights": "모델에는 유한한 밀집 텐서 가중치만 허용하며 최대 크기는 512 MiB입니다.",
}


class ExperimentError(ValueError):
    """A local, bounded diagnostic, without a traceback, file contents or a host path."""


def _checked(path, limit):
    ensure_unlinked(path)
    if not path.is_file() or path.stat().st_nlink != 1 or not 0 < path.stat().st_size <= limit:
        raise ExperimentError("실험 출력 파일의 형식 또는 크기가 올바르지 않습니다.")


def _weights(path, budget=None):
    """Bound the safetensors header and validate dense offsets. Never unpickle experiment output."""
    limit = MAX_MODEL
    if budget:
        from _scholar_training import MODEL_LIMIT
        limit = MODEL_LIMIT
    header_limit = 16 * 1024**2 if budget else 1024**2
    _checked(path, limit + header_limit + 8)
    sizes = {"BOOL": 1, "U8": 1, "I8": 1, "F16": 2, "BF16": 2, "I16": 2, "U16": 2,
             "F32": 4, "I32": 4, "U32": 4, "F64": 8, "I64": 8, "U64": 8}
    try:
        with path.open("rb") as stream:
            size = int.from_bytes(stream.read(8), "little")
            if not 0 < size <= header_limit:
                raise ValueError
            header = json.loads(stream.read(size).decode("utf8"))
        if not isinstance(header, dict) or not header:
            raise ValueError
        offsets = []
        for item in header.values():
            shape = item["shape"]
            start, stop = item["data_offsets"]
            if (not isinstance(shape, list) or len(shape) > 32
                    or any(type(n) is not int or not 0 <= n <= limit for n in shape)
                    or type(start) is not int or type(stop) is not int
                    or stop - start != math.prod(shape) * sizes[item["dtype"]]):
                raise ValueError
            offsets.append((start, stop))
        cursor = 0
        for start, stop in sorted(offsets):
            if start != cursor:
                raise ValueError
            cursor = stop
        if not 0 < cursor <= limit or cursor + size + 8 != path.stat().st_size:
            raise ValueError
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        raise ExperimentError("가중치 파일이 허용된 safetensors 구조와 다릅니다.") from exc
    return digest_file(path)


def _result(output, expected, *, probe=False):
    path = output / "result.json"
    _checked(path, 16_384)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, RecursionError) as exc:
        raise ExperimentError("실험의 JSON 출력을 해석하지 못했습니다.") from exc
    if not isinstance(value, dict):
        raise ExperimentError("실험의 JSON 출력이 올바르지 않습니다.")
    if "error" in value:
        kind = str(value["error"])
        line = value.get("line")
        where = f" (experiment.py {line}행)" if type(line) is int and 0 < line <= MAX_CODE else ""
        generic = kind if re.fullmatch(r"[A-Za-z]{1,36}Error", kind) else "Python 실행 오류"
        raise ExperimentError(_ERRORS.get(kind, generic) + where)
    if value.get("runtime") != expected:
        raise ExperimentError("실험 장치, 시드 또는 라이브러리 버전이 선택한 환경과 다릅니다.")
    if probe:
        return expected
    metrics, stats = value.get("values"), value.get("training")
    if (not isinstance(metrics, dict) or not 1 <= len(metrics) <= 64
            or any(not METRIC.fullmatch(k) or type(v) not in (int, float)
                   or (isinstance(v, int) and v.bit_length() > 1023) or not math.isfinite(v)
                   for k, v in metrics.items())):
        raise ExperimentError(_ERRORS["metrics"])
    if expected["device"] == "cuda":
        if (not isinstance(stats, dict) or set(stats) != {"steps", "parameters"}
                or any(type(n) is not int or not 0 < n <= 2**63 - 1 for n in stats.values())):
            raise ExperimentError(_ERRORS["update"])
    elif stats != {}:
        raise ExperimentError("CPU 실행에 알 수 없는 학습 기록이 포함되어 있습니다.")
    return {"values": metrics, "training": stats}


def _run(folder, runtime, code=None, dataset=None, records=(), *, timeout=None, slot=None):
    budget = runtime.get("training_budget")
    folder.mkdir()
    if budget:
        config = {"budget": budget}
        if slot is not None:
            config["slot"] = str(slot.absolute())
        (folder / "training.json").write_text(json.dumps(config), encoding="utf8")
        shutil.copyfile(Path(__file__).with_name("_scholar_training.py"), folder / "training.py")
    (folder / "worker.py").write_text(_WORKER, encoding="utf8")
    if code is not None:
        if not isinstance(code, str) or not 0 < len(code.encode("utf8")) <= MAX_CODE:
            raise ExperimentError("최대 128 KiB 이내의 Python 코드가 필요합니다.")
        (folder / "experiment.py").write_text(code, encoding="utf8", newline="\n")
        papers = [{k: p.get(k) for k in ("id", "title", "abstract", "year", "doi")} for p in records]
        (folder / "papers.json").write_text(json.dumps(papers, ensure_ascii=False), encoding="utf8")
    if dataset is not None:
        src, checksum = dataset
        ensure_unlinked(src)
        if not src.is_file() or not 0 < src.stat().st_size <= 2 * 1024**3:
            raise ValueError("실험용 CSV는 최대 2 GiB입니다.")
        target = folder / "dataset.csv"
        shutil.copyfile(src, target)
        if digest_file(target) != checksum:
            raise ValueError("전달할 원본 CSV 해시가 변경되었습니다.")
    try:
        rc = sandbox.run(folder, runtime["device"], timeout=timeout, budget=budget, slot=slot,
                         python_version=runtime["python"])
    except TimeoutError as exc:
        if budget:
            if slot is None:
                raise ValueError("확장 학습 검산 시간이 초과되었습니다. 검산은 처음부터 실행합니다.") from exc
            raise ValueError("학습 시간이 초과되었습니다. 같은 명령으로 재개하면 마지막 체크포인트를 사용합니다.") from exc
        raise ExperimentError("격리 실험 실행 시간이 초과되었습니다.") from exc
    except OSError as exc:
        raise ValueError(f"Windows 격리 실행 환경을 시작하지 못했습니다 (오류 {exc.winerror}).") from exc
    if rc:
        raise ExperimentError(f"격리된 Python 프로세스가 실패했습니다 (종료 코드 {rc:#x}).")
    result = _result(folder / "out", runtime, probe=code is None)
    if code is not None and runtime["device"] == "cuda":
        result["model_sha256"] = _weights(folder / "out" / MODEL, budget)
    return result


def probe(device, budget=None, *, python_version=None):
    runtime = preflight(device, budget, python_version=python_version)
    with tempfile.TemporaryDirectory(prefix="tt-probe-") as temp:
        return _run(Path(temp) / "probe", runtime)


def workspaces(root, runtime, inputs, names, verify):
    if verify or "training_budget" not in runtime:
        return nullcontext({})
    from _scholar_training import workspaces as training_workspaces
    return training_workspaces(root, [runtime, inputs], names)


def _keep_weights(run, destination, digest, verify, budget=None):
    ensure_unlinked(destination)
    if verify:
        if not destination.is_file() or _weights(destination, budget) != digest:
            raise ValueError("저장한 모델과 이번에 다시 학습한 가중치 해시가 다릅니다.")
    else:
        destination.parent.mkdir(exist_ok=True)
        with (run / "out" / MODEL).open("rb") as src, destination.open("xb") as dest:
            shutil.copyfileobj(src, dest, 1024**2)


def _tokens(code):
    skipped = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT}
    try:
        return [tok.string for tok in tokenize.generate_tokens(io.StringIO(code).readline) if tok.type not in skipped]
    except (SyntaxError, tokenize.TokenError):
        return [code]


def compare(plan, records, primary, replica, dataset, project, device, *, verify=False, budget=None,
            python_version=None):
    """Run two independent implementations and require agreement on all registered metrics."""
    from _scholar_evidence import TOLERANCE

    runtime = preflight(device, budget, python_version=python_version)
    if (plan["kind"] == "dataset") != (dataset is not None):
        raise ValueError("선택한 Python 실험에 필요한 데이터가 일치하지 않습니다.")
    source = None
    if dataset is not None:
        import _scholar_large as large
        large.validate(dataset, project, verify=True)
        source = (project / "scholar" / "dataset.csv", dataset["download_sha256"])
    model = project / "scholar" / MODEL
    if device == "cuda" and not verify:
        ensure_unlinked(model)
        if model.exists():
            raise ValueError("기존 가중치 파일을 덮어쓰지 않습니다.")
    keys = [m["key"] for m in plan["metrics"]]
    programs = {"experiment": primary["code"], "replicate": replica["code"]}
    values, errors, training = {}, {}, {}
    hashes = {name: sha256(code.encode()).hexdigest() for name, code in programs.items()}
    outcome = {"passed": False, "runtime": runtime, "training": training,
               "code_sha256": hashes, "values": values, "errors": errors}
    if _tokens(primary["code"]) == _tokens(replica["code"]):
        errors["replicate"] = "동일한 코드입니다. 다른 계산으로 평가 지표를 검산하세요."
        return outcome
    inputs = [hashes, source[1] if source else None, records]
    pending = workspaces(model.parent / ".training", runtime, inputs, programs, verify)
    with pending as slots, tempfile.TemporaryDirectory(prefix="tt-python-") as work:
        for name, code in programs.items():
            try:
                options = {"slot": slots[name]} if slots else {}
                run = _run(Path(work) / name, runtime, code, source, records, **options)
                if set(run["values"]) != set(keys):
                    raise ExperimentError("등록한 지표 이름과 반환값이 다릅니다.")
                values[name] = run["values"]
                if device == "cuda":
                    training[name] = run["training"]
                    if name == "experiment":
                        model_hash = run["model_sha256"]
            except ExperimentError as exc:
                errors[name] = str(exc)
        if not errors:
            for k in keys:
                a, b = values["experiment"][k], values["replicate"][k]
                if not (a == b if type(a) is type(b) is int else math.isclose(a, b, **TOLERANCE)):
                    errors["experiment"] = errors["replicate"] = f"{k} 지표가 다릅니다. 두 계산의 설계와 입력을 확인하세요."
                    break
        if device == "cuda" and not errors:
            if training["experiment"] != training["replicate"]:
                errors["experiment"] = errors["replicate"] = "학습 횟수 또는 모델 파라미터 수가 다릅니다."
            else:
                _keep_weights(Path(work) / "experiment", model, model_hash, verify, budget)
                outcome["model_sha256"] = model_hash
        outcome["passed"] = not errors
        return outcome

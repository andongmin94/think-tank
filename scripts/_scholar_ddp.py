"""DDP host: validate the declarative plan and supervise one trusted process per local rank."""

from contextlib import nullcontext
from hashlib import sha256
from ipaddress import IPv4Address, IPv4Network
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from _publication_files import digest_file, ensure_unlinked
import _scholar_python as pyexp
import _scholar_sandbox as sandbox
import _scholar_training as training
import _scholar_workload as workload


WORKER = Path(__file__).resolve().with_name("ddp_train.py")
JOIN_SECONDS = 300
PRIVATE = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
EXAMPLE = {"task": "classification", "features": [], "target": "", "hidden": [64, 32],
           "activation": "relu", "optimizer": "adamw", "learning_rate": 0.01, "batch_size": 32,
           "steps": 100, "checkpoint_every": 25, "evaluation": "direct"}


class PlanError(ValueError):
    """Only a bad plan or incompatible data can be sent back for a study correction."""


def add_args(parser):
    workload.add_args(parser)
    parser.add_argument("--ddp-device", choices=("cpu", "cuda"))
    parser.add_argument("--ddp-backend", choices=("gloo", "nccl"))
    parser.add_argument("--ddp-nodes", type=int, metavar="N", help="Number of hosts, 1-32")
    parser.add_argument("--ddp-workers", type=int, metavar="W", help="Processes per host, 1-32")
    parser.add_argument("--master-addr", help="Private IPv4 of node 0 or 127.0.0.1 for local simulation")
    parser.add_argument("--master-port", type=int, help="TCP rendezvous port on node 0 (1024-65535)")
    parser.add_argument("--allow-ddp-network", action="store_true",
                        help="Trust all participants on an isolated private network for this invocation")


def _integer(n, low, high):
    return type(n) is int and low <= n <= high


def validate(config):
    required = {"nodes", "workers", "hours", "device", "backend", "gpu_ids", "gpu_memory_percent"}
    if isinstance(config, dict) and "workload" in config:
        workload.validate(config["workload"])
        required.add("workload")
    if not isinstance(config, dict) or set(config) != required:
        raise ValueError("DDP 설정의 필드가 잘못되었습니다.")
    n, w = config["nodes"], config["workers"]
    if not (_integer(n, 1, 32) and _integer(w, 1, 32) and 2 <= n * w <= 256):
        raise ValueError("--ddp-nodes 및 --ddp-workers는 각각 1~32, 전체 프로세스 수는 2~256이어야 합니다.")
    if not _integer(config["hours"], 1, 168):
        raise ValueError("DDP에는 --training-hours 1~168이 필요합니다.")
    if config["backend"] not in ("gloo", "nccl") or config["device"] not in ("cpu", "cuda"):
        raise ValueError("--ddp-device와 --ddp-backend를 지정하세요.")
    if config["device"] == "cpu":
        if config["backend"] != "gloo" or config["gpu_ids"] != [] or not _integer(config["gpu_memory_percent"], 0, 0):
            raise ValueError("CPU DDP에는 Gloo만 사용하고 GPU 옵션은 생략하세요.")
    else:
        sandbox.max_seconds("cuda", {k: config[k] for k in ("hours", "gpu_ids", "gpu_memory_percent")})
        if len(config["gpu_ids"]) != w:
            raise ValueError("서버별 GPU 수와 --ddp-workers가 일치해야 합니다.")


def _endpoint(config, endpoint):
    if config["nodes"] == 1:
        if endpoint is not None:
            raise ValueError("한 서버에서 실행할 때는 DDP 네트워크 옵션을 생략하세요.")
        return
    if not isinstance(endpoint, tuple) or len(endpoint) != 2:
        raise ValueError("여러 서버에는 --allow-ddp-network, --master-addr와 --master-port가 모두 필요합니다.")
    host, port = endpoint
    if not isinstance(host, str) or not _integer(port, 1024, 65535):
        raise ValueError("DDP 사설 IPv4와 포트(1024~65535)를 확인하세요.")
    try:
        ip = IPv4Address(host)
    except ValueError:
        raise ValueError("숫자로 된 사설 IPv4 주소만 허용합니다.") from None
    if host != "127.0.0.1" and not any(ip in net for net in PRIVATE):
        raise ValueError("신뢰하는 사설 IPv4 또는 로컬 모의 실행용 127.0.0.1만 사용할 수 있습니다.")


def configure(args, device):
    work = workload.configure(args, device)
    options = ("ddp_device", "ddp_backend", "ddp_nodes", "ddp_workers", "master_addr", "master_port")
    allow = getattr(args, "allow_ddp_network", False)
    if device != "ddp":
        if allow or any(getattr(args, key, None) is not None for key in options):
            raise ValueError("DDP 전용 옵션에는 --python-experiment ddp가 필요합니다.")
        return None, None
    config = dict(device=args.ddp_device, backend=args.ddp_backend, nodes=args.ddp_nodes,
                  workers=args.ddp_workers, hours=args.training_hours, gpu_ids=[], gpu_memory_percent=0)
    if args.ddp_device == "cuda":
        budget = pyexp.training_budget(args, "cuda")
        if budget and args.gpu_ids is None and _integer(args.ddp_workers, 1, 32):
            budget["gpu_ids"] = list(range(args.ddp_workers))
        config.update(budget or {})
    elif args.gpu_ids is not None or args.gpu_memory_percent is not None:
        raise ValueError("CPU DDP에는 GPU 옵션을 사용할 수 없습니다.")
    if work:
        config["workload"] = work
    validate(config)
    if (args.master_addr is not None or args.master_port is not None) and not allow:
        raise ValueError("서버 간 통신에는 --allow-ddp-network 동의가 필요합니다.")
    endpoint = (args.master_addr, args.master_port) if allow else None
    _endpoint(config, endpoint)
    return config, endpoint


def _linux_runtime(config, requested, llm):
    """Probe the project environments in preference order, before any rank is launched."""
    probe = ("import json,platform,torch,numpy,safetensors,importlib.metadata as m; "
             "import torch.distributed as d; "
             "info=dict(python=platform.python_version(),torch=torch.__version__,cuda=torch.version.cuda,"
             "gpus=torch.cuda.device_count(),gloo=d.is_gloo_available(),nccl=d.is_nccl_available()); ")
    if llm:
        probe += "info['libraries']={k:m.version(k) for k in ('transformers','peft','tokenizers')}; "
    failures = []
    selected = None
    for name in (f".venv-{sandbox.PREFERRED}", ".venv-3.15", ".venv", ".venv-3.12"):
        env = sandbox.ROOT / name
        settings = sandbox.venv_settings(env)
        executable = env / "bin" / "python"
        if settings.get("include-system-site-packages") != "false" or not executable.is_file():
            continue
        configured = settings.get("version_info") or settings.get("version")
        if requested and configured and sandbox.series(configured) != sandbox.series(requested):
            continue
        # After finding a usable 3.15, only the preferred patch could improve it.
        if selected and configured and sandbox.series(configured) != sandbox.VERSION:
            continue
        command = [str(executable), "-I", "-B", "-X", "utf8", "-c", ""]
        try:
            raw = subprocess.check_output(command[:-1] + [probe + "print(json.dumps(info))"],
                                          stderr=subprocess.DEVNULL, timeout=90)
            info = json.loads(raw)
        except (subprocess.CalledProcessError, OSError) as exc:
            failures.append(f"{name} ({type(exc).__name__})")
            continue
        except (subprocess.TimeoutExpired, ValueError) as exc:
            raise ValueError(f"DDP 가상환경 검사 실패. {name}") from exc
        version = info["python"]
        if requested not in (None, version, sandbox.series(version)):
            continue
        if name not in (".venv", ".venv-" + version, ".venv-" + sandbox.series(version)):
            continue
        if not info[config["backend"]] or (config["device"] == "cuda" and not info["cuda"]):
            failures.append(f"{name} (PyTorch {config['device']}/{config['backend']})")
            continue
        if selected is None or version == sandbox.PREFERRED:
            selected = info, command
        if version in (sandbox.PREFERRED, requested) or name == ".venv":
            break
    if selected:
        info, command = selected
        if any(i >= info["gpus"] for i in config["gpu_ids"]):
            raise ValueError("이 서버에서 사용할 수 있는 GPU 수를 확인하세요.")
        return info, command
    extra = ", requirements-llm.txt" if llm else ""
    raise ValueError(f"프로젝트 가상환경과 Python {requested or sandbox.VERSION}의 PyTorch, NumPy, safetensors"
                     f"{extra} 설치를 확인하세요. {', '.join(failures)}")


def _runtime(config, python_version=None):
    validate(config)
    if config["backend"] == "nccl" and not sys.platform.startswith("linux"):
        raise ValueError("NCCL은 Linux CUDA 환경에서만 사용하세요.")
    llm = config.get("workload", {}).get("kind") == "causal_lm"
    if os.name == "nt":
        budget = {k: config[k] for k in ("hours", "gpu_ids", "gpu_memory_percent")}
        env = pyexp.preflight(config["device"], budget if config["device"] == "cuda" else None,
                               python_version=python_version, ddp=True, llm=llm)
        # Keep the exact base interpreter and only its project packages for every local rank.
        python = sandbox.interpreter(env["python"])
        venv = sandbox.environment(python)
        packages = venv / "Lib" / "site-packages"
        # CUDA wheels use site.getsitepackages() to locate their DLLs even with -S.
        command = [str(python), "-I", "-B", "-S", "-X", "utf8", "-c",
                   f"import sys; sys.prefix = sys.exec_prefix = {str(venv)!r}; sys.path.append({str(packages)!r}); "]
        if llm:
            probe = command[-1] + ("import json,importlib.metadata as m; "
                                    "print(json.dumps({k:m.version(k) for k in ('transformers','peft','tokenizers')}))")
            try:
                env["libraries"] = json.loads(subprocess.check_output(command[:-1] + [probe],
                                                                      stderr=subprocess.DEVNULL, timeout=30))
            except (subprocess.SubprocessError, OSError, ValueError) as exc:
                raise ValueError("프로젝트 가상환경에 requirements-llm.txt를 먼저 설치하세요.") from exc
    else:
        env, command = _linux_runtime(config, python_version, llm)
    runtime = {"device": "ddp", "ddp_config": config, "world_size": config["nodes"] * config["workers"],
               "python": env["python"], "torch": env["torch"], "gpu": "", "gpus": [], "seed": pyexp.SEED}
    if llm:
        runtime["libraries"] = env["libraries"]
    return runtime, command


def preflight(config, *, python_version=None):
    runtime, _ = _runtime(config, python_version)
    return runtime


def guide(config):
    if config.get("workload"):
        return workload.guide(config["workload"])
    return (
        "Return approach and code. code must be a JSON string encoding exactly this object shape, no Python: "
        + json.dumps(EXAMPLE, separators=(",", ":"))
        + ". Choose classification (only metric key accuracy, fraction) or regression (only key mse). "
        "Synthetic has features=[] and target='', 4096 rows of 16 seeded normal features, "
        "y=x0+x1*x2 for regression or y>0 for classification. For a CSV select exact numeric feature names "
        "and a different target column (numeric for regression). Drop incomplete selected rows. "
        "Hold out zero-based rows divisible by 5, standardize features using training statistics. "
        "hidden: 1-32 widths from 1 to 65536, activation relu/gelu/tanh, optimizer adamw/sgd, "
        "learning_rate in (0,1], batch_size 1-65536 per rank, steps 1-10000000, checkpoint_every 1..steps. "
        f"There are {config['nodes'] * config['workers']} ranks. Each rank takes a disjoint training shard. "
        "Use evaluation=direct in experiment and evaluation=aggregate in replicate. All other fields must match. "
        "Retrain from the same seed; compare correct counts vs complement of error counts, or squared sum vs dot."
    )


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise PlanError("DDP 설계에 중복 키가 있습니다.")
    return dict(pairs)


def parse(code, csv, work=None):
    if not isinstance(code, str) or len(code.encode("utf8")) > pyexp.MAX_CODE:
        raise PlanError("DDP 설계는 128 KiB 이내의 JSON이어야 합니다.")
    try:
        spec = json.loads(code, object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise PlanError("DDP code에는 중복 키가 없는 JSON 객체만 허용합니다.") from exc
    if work is None:
        _dense_fields(spec, csv)
    else:
        if csv:
            raise PlanError("로컬 학습과 공개 CSV를 함께 사용할 수 없습니다.")
        try:
            workload.parse(spec, work)
        except ValueError as exc:
            raise PlanError(str(exc)) from exc
    lr, steps = spec["learning_rate"], spec["steps"]
    if spec["evaluation"] not in ("direct", "aggregate") or spec["optimizer"] not in ("sgd", "adamw"):
        raise PlanError("evaluation, optimizer 선택을 확인하세요.")
    if (not _integer(spec["batch_size"], 1, 65536) or not _integer(steps, 1, 10_000_000)
            or not _integer(spec["checkpoint_every"], 1, steps) or type(lr) not in (int, float) or not 0 < lr <= 1):
        raise PlanError("학습률, 배치 크기, 단계 수 또는 저장 간격이 잘못되었습니다.")
    return spec


def _dense_fields(spec, csv):
    if not isinstance(spec, dict) or set(spec) != set(EXAMPLE):
        raise PlanError("DDP JSON 필드는 " + ", ".join(EXAMPLE) + "이어야 합니다.")
    cols, target, widths = spec["features"], spec["target"], spec["hidden"]
    if (not isinstance(cols, list) or len(cols) > 255 or not isinstance(target, str)
            or any(not isinstance(c, str) or not c or len(c) > 256 for c in cols)
            or len(set(cols)) != len(cols) or target in cols or len(target) > 256
            or bool(cols) != csv or bool(target) != csv):
        raise PlanError("CSV에는 중복 없는 입력 열과 별도 목표 열이 필요하고 합성 입력은 빈 배열과 빈 문자열입니다.")
    if (spec["task"] not in ("classification", "regression") or spec["activation"] not in ("relu", "tanh", "gelu")
            or not isinstance(widths, list) or not 1 <= len(widths) <= 32
            or any(not _integer(w, 1, 65536) for w in widths)):
        raise PlanError("task, activation, hidden 선택을 확인하세요.")


def metric(spec):
    return {"classification": "accuracy", "regression": "mse"}.get(spec["task"], "loss")


def _launch(root, config, endpoint, node_rank, job, pause, local_inputs=None, *, command=None):
    """Endpoints and per-node paths live only in the supervisor and local stdin pipes."""
    validate(config)
    _endpoint(config, endpoint)
    workload.check_inputs(config, local_inputs)
    if not _integer(node_rank, 0, config["nodes"] - 1) or (not node_rank) != bool(job):
        raise ValueError("join은 1부터 전체 서버 수 미만의 고유한 --node-rank가 필요합니다.")
    if command is None:
        _, command = _runtime(config)
    command[-1] += f"import sys; sys.path.insert(0, {str(WORKER.parent)!r}); import ddp_train; ddp_train.worker()"
    env = dict(os.environ, OMP_NUM_THREADS="1", MKL_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
               CUBLAS_WORKSPACE_CONFIG=":4096:8", CUDA_DEVICE_ORDER="PCI_BUS_ID")
    if config.get("workload", {}).get("kind") == "causal_lm":
        env.update(HF_HUB_OFFLINE="1", HF_DATASETS_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                   HF_HUB_DISABLE_TELEMETRY="1", HF_HOME=str(root / "hf"), TOKENIZERS_PARALLELISM="false")
    procs = []
    pause_deadline = None
    deadline = time.monotonic() + JOIN_SECONDS + config["hours"] * 3600 * (len(job["roles"]) if job else 2)
    try:
        for local in range(config["workers"]):
            rank = node_rank * config["workers"] + local
            env["CUDA_VISIBLE_DEVICES"] = str(config["gpu_ids"][local]) if config["gpu_ids"] else "-1"
            args = {"config": config, "endpoint": endpoint, "rank": rank, "parent": os.getpid(),
                    "job": job if not rank else None, "local_inputs": local_inputs}
            proc = subprocess.Popen(command, cwd=root, env=env, stdin=subprocess.PIPE,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            procs.append(proc)
            with proc.stdin:
                proc.stdin.write(json.dumps(args, allow_nan=False).encode("ascii"))
        while True:
            codes = [p.poll() for p in procs]
            if any(c not in (None, 0) for c in codes):
                failures = [json.loads(p.read_bytes()) for p in root.glob("failure-*.json")]
                for category in ("plan", "environment", "sync"):
                    for failure in failures:
                        if failure["category"] == category:
                            raise (PlanError if category == "plan" else ValueError)(failure["message"])
                raise ValueError("DDP 프로세스가 종료되었습니다. 메모리, 통신 환경과 각 서버의 설정을 확인하세요.")
            if all(c == 0 for c in codes):
                break
            if pause and pause_deadline is None and sandbox.consume_pause(pause):
                # Let rank zero signal the other hosts at a collective boundary before ending local processes.
                (root / "pause").touch()
                pause_deadline = time.monotonic() + 15
            if pause_deadline is not None and time.monotonic() >= pause_deadline:
                raise ValueError("DDP 학습을 일시정지했습니다. 각 서버에서 같은 설정으로 재개하세요.")
            if time.monotonic() >= deadline:
                raise ValueError("DDP 시간 한도에 도달했습니다. 같은 설정으로 재개하세요.")
            time.sleep(0.15)
    except OSError as exc:
        raise ValueError("DDP 작업 프로세스와 통신할 수 없습니다.") from exc
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.terminate()
        for proc in procs:
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def join(config, endpoint, node_rank, local_inputs=None, *, python_version=None):
    _, command = _runtime(config, python_version)
    with tempfile.TemporaryDirectory(prefix="tt-join-") as root:
        _launch(Path(root), config, endpoint, node_rank, None, None, local_inputs, command=command)


def execute(config, endpoint, programs, dataset, model, verify, *, keys=None, local_inputs=None, python_version=None):
    """The coordinator alone owns artifacts. Replays never read a cached checkpoint."""
    runtime, command = _runtime(config, python_version)
    _endpoint(config, endpoint)
    workload.check_inputs(config, local_inputs)
    hashes = {role: sha256(code.encode()).hexdigest() for role, code in programs.items()}
    outcome = dict(passed=False, runtime=runtime, code_sha256=hashes, training={}, values={}, errors={})
    ensure_unlinked(model)
    if not verify and model.exists():
        raise ValueError("기존 가중치 파일을 덮어쓰지 않습니다.")
    roles, specs = list(programs), {}
    for role, code in programs.items():
        try:
            specs[role] = parse(code, dataset is not None, config.get('workload'))
        except PlanError as exc:
            outcome["errors"][role] = str(exc)
    if outcome["errors"]:
        return outcome
    spec = specs["experiment"]
    if keys is not None and keys != [metric(spec)]:
        outcome["errors"]["experiment"] = "이 설계의 등록 지표는 " + metric(spec) + " 하나여야 합니다."
    if len(roles) == 2:
        if spec["evaluation"] != "direct":
            outcome["errors"]["experiment"] = "experiment는 direct 평가가 필요합니다."
        if specs["replicate"] != dict(spec, evaluation="aggregate"):
            outcome["errors"]["replicate"] = "replicate는 같은 학습 조건과 aggregate 평가가 필요합니다."
    if outcome["errors"]:
        return outcome
    identity = [runtime, hashes, dataset["sha256"] if dataset else None,
                digest_file(WORKER), digest_file(Path(__file__))]
    if local_inputs:
        identity.extend([digest_file(Path(workload.__file__)), digest_file(WORKER.with_name("_scholar_finetune.py"))])
    pending = nullcontext({}) if verify else training.workspaces(model.parent / ".training", identity, roles)
    with pending as slots, tempfile.TemporaryDirectory(prefix="tt-ddp-") as folder:
        root = Path(folder)
        job = {"roles": roles, "spec": spec, "dataset": dataset, "slots": {k: str(v) for k, v in slots.items()}}
        try:
            _launch(root, config, endpoint, 0, job, slots["experiment"].parent if slots else None,
                    local_inputs, command=command)
        except PlanError as exc:
            outcome["errors"] = dict.fromkeys(roles, str(exc))
            return outcome
        report = json.loads((root / "results.json").read_bytes())
        for key in ("torch", "python", "gpus"):
            runtime[key] = report[key]
        runtime["gpu"] = next(iter(runtime["gpus"]), "")
        outcome.update(training=report["training"], values=report["values"])
        if len(roles) == 2:
            from _scholar_evidence import TOLERANCE
            a, b = (report["values"][r][metric(spec)] for r in roles)
            if report["training"]["experiment"] != report["training"]["replicate"] or not math.isclose(a, b, **TOLERANCE):
                outcome["errors"]["replicate"] = "동일한 조건에서 두 학습의 지표 또는 학습 기록이 일치하지 않습니다."
                return outcome
        digest = pyexp._weights(root / "out" / pyexp.MODEL, config)
        pyexp._keep_weights(root, model, digest, verify, config)
        outcome.update(model_sha256=digest, passed=True)
    return outcome


def compare(plan, records, primary, replica, dataset, project, config, *, endpoint=None, verify=False, local_inputs=None,
            python_version=None):
    if (plan["kind"] == "local") != ("workload" in config):
        raise ValueError("DDP 로컬 연구 설계와 선택한 입력이 다릅니다.")
    if (plan["kind"] == "dataset") != (dataset is not None):
        raise ValueError("DDP 연구와 선택한 데이터가 일치하지 않습니다.")
    source = None
    if dataset is not None:
        import _scholar_large as large
        large.validate(dataset, project, verify=True)
        source = {"path": str((project / "scholar" / "dataset.csv").absolute()),
                  "sha256": dataset["download_sha256"], "missing": dataset["missing_symbol"]}
    programs = {"experiment": primary["code"], "replicate": replica["code"]}
    return execute(config, endpoint, programs, source, project.absolute() / "scholar" / pyexp.MODEL,
                   verify, keys=[m["key"] for m in plan["metrics"]], local_inputs=local_inputs,
                   python_version=python_version)

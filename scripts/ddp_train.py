"""Run DDP with a dense network, trusted local PyTorch module, or offline causal language model."""

import argparse
from array import array
from datetime import timedelta
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import platform
import random
import socket
import sys
import threading
import time

import _scholar_ddp as host
import _scholar_training as training
from _publication_files import digest_file, ensure_unlinked


CHUNK = 4 * 1024**2
MAX_DATA = 8 * 1024**3


class WorkerError(ValueError):
    """A local execution error that is safe to display without leaking connection details."""


def _connect(config, endpoint, rank):
    world = config["nodes"] * config["workers"]
    timeout = timedelta(seconds=host.JOIN_SECONDS)
    address = "127.0.0.1"
    if endpoint:
        master, port = endpoint
        kwargs = {}
        if not rank:
            # TCPStore's default listener uses all interfaces. Use just the opted-in address.
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            with listener:
                if os.name != "nt":
                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind((master, port))
                kwargs["master_listen_fd"] = listener.detach()
            address = master
        else:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
                route.connect((master, port))
                address = route.getsockname()[0]
        store = dist.TCPStore(master, port, world, not rank, timeout=timeout, use_libuv=False, **kwargs)
    else:
        # A fresh cwd shared by local workers. FileStore on Windows needs an ASCII name.
        store = dist.FileStore("rendezvous", world)
    options = dict(store=store, rank=rank, world_size=world, timeout=timeout)
    if config["backend"] == "nccl":
        if address == "127.0.0.1":
            os.environ.update(NCCL_SOCKET_IFNAME="=lo", NCCL_IB_DISABLE="1")
        dist.init_process_group("nccl", device_id=torch.device("cuda:0"), **options)
        return "cuda:0"

    def gloo(store, rank, size, timeout):
        opts = dist.ProcessGroupGloo._Options()
        opts._devices = [dist.ProcessGroupGloo.create_device(hostname=address)]
        opts._timeout = timeout
        return dist.ProcessGroupGloo(store, rank, size, opts)

    dist.Backend.register_backend("tt_gloo", gloo, devices=["cpu"])
    dist.init_process_group("tt_gloo", **options)
    return "cpu"


def _agree(value, transport):
    data = torch.tensor(list(value), dtype=torch.uint8, device=transport)
    copies = [torch.empty_like(data) for _ in range(dist.get_world_size())]
    dist.all_gather(copies, data)
    if any(not torch.equal(t, data) for t in copies):
        raise WorkerError("서버 간 학습기 버전, DDP 설정 또는 학습 가중치가 다릅니다.")


def _participants(config, transport):
    code = [digest_file(Path(p)) for p in (__file__, host.__file__, training.__file__)]
    identity = [config, code, torch.__version__, platform.python_version(), np.__version__]
    if work := config.get("workload"):
        code.extend([digest_file(Path(host.workload.__file__)), digest_file(Path(fine.__file__))])
        if work["kind"] == "causal_lm":
            from importlib.metadata import version
            identity.extend(version(k) for k in ("transformers", "peft", "tokenizers"))
    _agree(sha256(json.dumps(identity, sort_keys=True).encode()).digest(), transport)
    if config["device"] == "cpu":
        return []
    name = torch.cuda.get_device_name(0).encode("utf8")[:240].ljust(241, b"\0")
    data = torch.tensor(list(name), dtype=torch.uint8, device=transport)
    names = [torch.empty_like(data) for _ in range(dist.get_world_size())]
    dist.all_gather(names, data)
    return [bytes(t.cpu().tolist()).rstrip(b"\0").decode("utf8") for t in names]


def _header(info, transport):
    # No pickle or paths from a peer. Only a size-limited JSON header and flat numeric tensors.
    raw = json.dumps(info, ensure_ascii=False, allow_nan=False).encode() if info is not None else b""
    length = torch.tensor([len(raw)], dtype=torch.long, device=transport)
    dist.broadcast(length, 0)
    n = length.item()
    if not 0 < n <= 256 * 1024:
        raise WorkerError("DDP 설계 헤더가 너무 큽니다.")
    data = (torch.frombuffer(bytearray(raw), dtype=torch.uint8).to(transport) if raw
            else torch.empty(n, dtype=torch.uint8, device=transport))
    dist.broadcast(data, 0)
    return json.loads(data.cpu().numpy().tobytes())


def _csv(spec, source):
    from _scholar_large import _rows

    path = Path(source["path"])
    if digest_file(path) != source["sha256"]:
        raise WorkerError("CSV 파일이 변경되었습니다.")
    classes, values = {}, array("f")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = _rows(stream, source["missing"], sha256())
        names = next(rows)
        try:
            features = [names.index(name) for name in spec["features"]]
            target = names.index(spec["target"])
        except ValueError as exc:
            raise host.PlanError("지정한 입력 열 또는 목표 열이 CSV에 없습니다.") from exc
        for row in rows:
            label = row[target]
            if label is None or any(row[i] is None for i in features):
                continue
            try:
                values.extend(float(row[i]) for i in features)
                if spec["task"] == "classification":
                    values.append(classes.setdefault(label, len(classes)))
                    if len(classes) > 65536:
                        raise host.PlanError("분류 레이블이 65536개를 초과합니다.")
                else:
                    values.append(float(label))
            except (ValueError, OverflowError) as exc:
                raise host.PlanError("CSV의 입력 열과 회귀 목표는 유한한 수치여야 합니다.") from exc
            if len(values) * values.itemsize > MAX_DATA:
                raise host.PlanError("선택한 수치형 데이터가 8 GiB를 초과합니다.")
    if not values or (spec["task"] == "classification" and len(classes) < 2):
        raise host.PlanError("학습 가능한 행 또는 분류 레이블이 부족합니다.")
    table = torch.frombuffer(values, dtype=torch.float32).view(-1, len(features) + 1)
    return table, len(classes) or 1


def _prepare(spec, source):
    if source:
        table, outputs = _csv(spec, source)
    else:
        x = torch.randn(4096, 16, generator=torch.Generator().manual_seed(42))
        y = x[:, 0] + x[:, 1] * x[:, 2]
        outputs = 2 if spec["task"] == "classification" else 1
        table = torch.column_stack((x, y > 0 if outputs == 2 else y))
    if not torch.isfinite(table).all():
        raise host.PlanError("선택한 값은 모두 유한한 float32 범위여야 합니다.")
    valid = table[::5].contiguous()
    train = table[torch.arange(len(table)) % 5 != 0]
    if len(train) < dist.get_world_size():
        raise host.PlanError("훈련 데이터의 행 수가 전체 DDP 프로세스 수보다 적습니다.")
    if outputs > 1 and train[:, -1].unique().numel() != outputs:
        raise host.PlanError("훈련 분할에 모든 분류 레이블이 들어 있어야 합니다.")
    std, mean = torch.std_mean(train[:, :-1], dim=0, correction=0)
    std[std == 0] = 1
    for part in (train, valid):
        part[:, :-1].sub_(mean).div_(std)
        if not torch.isfinite(part).all():
            raise host.PlanError("표준화 뒤 유한하지 않은 값이 발생했습니다.")
    return train, valid, outputs


def _shard(table, rows, cols, transport):
    """Send each worker only its own disjoint rows. Keep rank zero's copy on CPU."""
    rank, world = dist.get_rank(), dist.get_world_size()
    if not host._integer(rows, 1, MAX_DATA // (4 * cols)):
        raise WorkerError("DDP 데이터의 행 수가 잘못되었습니다.")
    if not rank:
        for peer in range(1, world):
            for part in table[peer::world].split(CHUNK // (cols * 4)):
                if part.numel():
                    dist.send(part.contiguous().to(transport), peer)
        return table[::world].contiguous()
    local = torch.empty(((rows + world - rank - 1) // world, cols))
    for part in local.split(CHUNK // (cols * 4)):
        if part.numel():
            packet = part.to(transport)
            dist.recv(packet, 0)
            if transport != "cpu":
                part.copy_(packet)
    return local


def _checkpoint(slot, size, transport):
    if not host._integer(size, 0, training.CHECKPOINT_LIMIT + 16 * 1024**2):
        raise WorkerError("DDP 체크포인트 크기가 잘못되었습니다.")
    if not size:
        return
    rank = dist.get_rank()
    path = slot / training.CHECKPOINT
    with path.open("xb" if rank else "rb") as stream:
        for offset in range(0, size, CHUNK):
            n = min(CHUNK, size - offset)
            if rank:
                buf = torch.empty(n, dtype=torch.uint8, device=transport)
            else:
                buf = torch.frombuffer(bytearray(stream.read(n)), dtype=torch.uint8).to(transport)
            dist.broadcast(buf, 0)
            if rank:
                stream.write(buf.cpu().numpy().tobytes())


def _network(spec, outputs):
    sizes = [len(spec["features"]) or 16, *spec["hidden"], outputs]
    weights = sum((a + 1) * b for a, b in zip(sizes[:-1], sizes[1:], strict=True)) * 4
    if weights > training.MODEL_LIMIT or (spec["optimizer"] == "adamw" and weights * 3 > training.CHECKPOINT_LIMIT):
        raise host.PlanError("설계가 모델 32 GiB 또는 체크포인트 48 GiB를 초과합니다.")
    activation = {"relu": torch.nn.ReLU, "gelu": torch.nn.GELU, "tanh": torch.nn.Tanh}[spec["activation"]]
    layers = []
    for i, (a, b) in enumerate(zip(sizes[:-1], sizes[1:], strict=True)):
        if i:
            layers.append(activation())
        layers.append(torch.nn.Linear(a, b))
    return torch.nn.Sequential(*layers)


def _parallel(model, device, transport, *, dynamic=False):
    ddp = torch.nn.parallel.DistributedDataParallel
    if device == transport:
        return ddp(model, device_ids=[0] if device != "cpu" else None, find_unused_parameters=dynamic)

    # Gloo in some CUDA builds (notably Windows) supports CPU collectives only.
    # DDP rebuilds buckets with a broadcast even when a gradient hook is installed.
    class StagedGroup(dist.ProcessGroup):
        def getBackendName(self):
            return "staged_gloo"

        def broadcast(self, tensors, opts):
            for t in tensors:
                value = t.cpu()
                work = dist.broadcast(value, src=opts.rootRank, async_op=True)
                work.wait()
                t.copy_(value)
            return work

        def allreduce(self, tensors, opts):
            # DDP's unused-parameter map is also a CUDA tensor for a conditional model.
            for t in tensors:
                value = t.cpu()
                work = dist.all_reduce(value, op=opts.reduceOp, async_op=True)
                work.wait()
                t.copy_(value)
            return work

    def average(state, bucket):
        values = bucket.buffer().cpu()
        dist.all_reduce(values)
        result = torch.futures.Future()
        result.set_result(values.div_(dist.get_world_size()).to(device))
        return result

    # Stage initial model state and later bucket broadcasts on CPU.
    with torch.no_grad():
        for tensor in (*model.parameters(), *model.buffers()):
            if not tensor.numel():
                continue
            cpu = tensor.cpu()
            dist.broadcast(cpu, 0)
            tensor.copy_(cpu)
    group = StagedGroup(dist.get_rank(), dist.get_world_size())
    wrapper = ddp(model, device_ids=[0], process_group=group, init_sync=False, find_unused_parameters=dynamic)
    wrapper.register_comm_hook(None, average)
    return wrapper


def _batches(rows, batch, start, stop):
    """Derive any batch directly from the saved step, even across a shuffled epoch boundary."""
    rank = dist.get_rank()
    epoch, order = -1, None
    for step in range(start, stop):
        current, offset = divmod(step * batch, rows)
        if current != epoch:
            epoch = current
            order = torch.randperm(rows, generator=torch.Generator().manual_seed(42 + epoch * 256 + rank))
        idx = order[offset:offset + batch]
        if len(idx) < batch:
            epoch += 1
            order = torch.randperm(rows, generator=torch.Generator().manual_seed(42 + epoch * 256 + rank))
            idx = torch.cat((idx, order[:batch - len(idx)]))
        yield step + 1, idx


def _fingerprint(model):
    result = sha256()
    for tensor in model.parameters():
        if tensor.requires_grad:
            result.update(training.fingerprint(tensor))
    return result.digest()


def _evaluate(model, valid, spec, device, transport, aggregate):
    classification = spec["task"] == "classification"
    score = torch.zeros((), dtype=torch.float64, device=device)
    with torch.inference_mode():
        model.eval()
        for batch in valid.split(spec["batch_size"]):
            if not len(batch):
                continue
            output = model(batch[:, :-1].to(device))
            target = batch[:, -1].to(device)
            if not torch.isfinite(output).all():
                raise host.PlanError("학습 결과가 유한하지 않습니다. 학습률 또는 입력을 확인하세요.")
            if classification:
                pred = output.argmax(1)
                score += (pred != target if aggregate else pred == target).sum()
            else:
                delta = output[:, 0].double() - target.double()
                score += torch.dot(delta, delta) if aggregate else delta.square().sum()
    pair = torch.tensor([score.item(), len(valid)], dtype=torch.float64, device=transport)
    dist.all_reduce(pair)
    total, count = pair.tolist()
    value = (count - total if classification and aggregate else total) / count
    if not math.isfinite(value):
        raise host.PlanError("유한한 평가 지표를 얻지 못했습니다.")
    return value


def _stop_check(transport, deadline):
    # Check each host's time budget and the coordinator's pause together. A killed Gloo
    # rank can otherwise leave remote all-reduces blocked until the connection timeout.
    code = 2 if not dist.get_rank() and Path("pause").exists() else int(time.monotonic() >= deadline)
    signal = torch.tensor([code], dtype=torch.int32, device=transport)
    dist.all_reduce(signal, op=dist.ReduceOp.MAX)
    status = signal.item()
    if status == 2:
        raise WorkerError("DDP 학습을 일시정지했습니다. 모든 서버에서 같은 설정으로 재개하세요.")
    if status:
        raise WorkerError("DDP 학습 시간이 만료되었습니다. 같은 설정으로 재개하세요.")


def _fit(spec, outputs, train, valid, batch, device, transport, slot, save, aggregate, hours, local=None):
    deadline = time.monotonic() + hours * 3600
    torch.manual_seed(42)
    random.seed(42)
    np.random.seed(42)
    if local:
        task = fine.LocalTask(*local, spec, device, transport, _agree)
        model, checkpoint = task.model, task.state
        train, batch = task.train, task.batch
    else:
        task = None
        checkpoint = model = _network(spec, outputs).to(device)
    initial = _fingerprint(model)
    opt = (torch.optim.AdamW if spec["optimizer"] == "adamw" else torch.optim.SGD)(
        (p for p in model.parameters() if p.requires_grad), lr=spec["learning_rate"])
    updates = 0
    state = training.Training(int(device != "cpu"), slot, lambda m: updates, ValueError)
    try:
        restored = state.restore(checkpoint, opt)
    except ValueError as exc:
        raise WorkerError("체크포인트 복원에 실패했습니다. 설정과 파일을 확인하세요.") from exc
    if restored > spec["steps"]:
        raise WorkerError("체크포인트가 계획한 단계 수를 초과했습니다.")
    wrapper = _parallel(model, device, transport, dynamic=spec["task"] == "module")
    loss_fn = torch.nn.CrossEntropyLoss() if outputs > 1 else torch.nn.MSELoss()
    for step, idx in _batches(len(train), batch, restored, spec["steps"]):
        if (step - 1) % 16 == 0:
            _stop_check(transport, deadline)
        opt.zero_grad(set_to_none=True)
        if task:
            loss = task.train_loss(wrapper, idx, step)
        else:
            rows = train[idx].to(device)
            out = wrapper(rows[:, :-1])
            target = rows[:, -1]
            loss = loss_fn(out, target.long()) if outputs > 1 else loss_fn(out[:, 0], target)
        if not torch.isfinite(loss):
            raise host.PlanError("손실이 유한하지 않습니다. 학습률과 입력 범위를 확인하세요.")
        loss.backward()
        opt.step()
        updates += 1
        if save and (step % spec["checkpoint_every"] == 0 or step == spec["steps"]):
            state.save(step, checkpoint, opt)
    _stop_check(transport, deadline)
    fingerprint = _fingerprint(model)
    _agree(fingerprint, transport)
    if initial == fingerprint or restored + updates != spec["steps"]:
        raise host.PlanError("모델 파라미터가 변경되지 않았거나 학습 단계 수가 일치하지 않습니다.")
    stats = {"parameters": sum(p.numel() for p in model.parameters()), "steps": restored + updates}
    if task:
        stats["trainable_parameters"] = task.trainable
        value = task.evaluate(aggregate)
    else:
        value = _evaluate(model, valid, spec, device, transport, aggregate)
    return checkpoint, fingerprint, stats, value


def _study(config, job, device, transport, local_inputs=None):
    from safetensors.torch import save_file

    rank = dist.get_rank()
    gpus = _participants(config, transport)
    header, train, valid = None, None, None
    local = (config["workload"], local_inputs) if local_inputs else None
    outputs, batch = 0, 0
    if not rank:
        if not local:
            train, valid, outputs = _prepare(job["spec"], job["dataset"])
        resume = {}
        for role in job["roles"]:
            path = Path(job["slots"][role]) / training.CHECKPOINT if job["slots"] else None
            resume[role] = path.stat().st_size if path and path.is_file() else 0
        header = dict(spec=job["spec"], csv=bool(job["dataset"]), roles=job["roles"], outputs=outputs,
                      train=0 if local else len(train), valid=0 if local else len(valid), resume=resume)
    info = _header(header, transport)
    spec = host.parse(json.dumps(info["spec"], ensure_ascii=False), info["csv"], config.get("workload"))
    roles, outputs = info["roles"], info["outputs"]
    if roles not in (["experiment"], ["experiment", "replicate"]):
        raise WorkerError("DDP 세션의 역할이 잘못되었습니다.")
    if not local:
        if not host._integer(outputs, 1, 65536) or (outputs == 1) != (spec["task"] == "regression"):
            raise WorkerError("DDP 세션의 출력 개수가 잘못되었습니다.")
        cols = (len(spec["features"]) or 16) + 1
        train = _shard(train, info["train"], cols, transport)
        valid = _shard(valid, info["valid"], cols, transport)
        batch = min(spec["batch_size"], info["train"] // dist.get_world_size())
        if not batch:
            raise WorkerError("분산 학습에 필요한 행 수가 부족합니다.")
    results = dict(torch=torch.__version__, python=platform.python_version(), gpus=gpus, training={}, values={})
    expected = None
    for role in roles:
        save = bool(not rank and job["slots"])
        slot = Path(job["slots"][role]) if save else Path(f"rank-{rank}-{role}")
        if not save:
            slot.mkdir()
        _checkpoint(slot, info["resume"][role], transport)
        aggregate = role == "replicate" or spec["evaluation"] == "aggregate"
        model, fingerprint, stats, value = _fit(spec, outputs, train, valid, batch, device, transport,
                                                slot, save, aggregate, config["hours"], local)
        if expected is not None and fingerprint != expected:
            raise WorkerError("초기화부터 다시 학습한 모델의 가중치가 일치하지 않습니다.")
        expected = fingerprint
        if not rank:
            results["training"][role] = stats
            results["values"][role] = {host.metric(spec): value}
            if role == "experiment":
                Path("out").mkdir()
                weights = (fine.portable(model) if local else
                           {k: t.detach().cpu().contiguous() for k, t in model.state_dict().items()})
                save_file(weights, str(Path("out") / host.pyexp.MODEL))
                del weights
        del model
    dist.barrier()
    if not rank:
        Path("results.json").write_text(json.dumps(results, allow_nan=False), encoding="utf8")


def worker():
    """Run only the trusted trainer in the repository's private Python environment."""
    global torch, dist, np, fine
    args = json.load(sys.stdin.buffer)
    parent = args["parent"]

    def parent_watch():
        # A launcher can disappear while a native collective is blocked. A blocking read
        # on stdin would lock Windows library initialization, so wait on the process.
        if os.name == "nt":
            import _winapi
            try:
                handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, parent)
                _winapi.WaitForSingleObject(handle, _winapi.INFINITE)
            except OSError:
                pass
        else:
            while os.getppid() == parent:
                time.sleep(1)
        os._exit(1)

    threading.Thread(target=parent_watch, daemon=True).start()
    config, rank = args["config"], args["rank"]
    failure = Path(f"failure-{rank}.json")
    phase = "환경 초기화"
    try:
        import numpy as np
        import torch
        import torch.distributed as dist

        if "workload" in config:
            import _scholar_finetune as fine
        torch.set_num_threads(1)
        torch.use_deterministic_algorithms(True)
        device = "cpu"
        if config["device"] == "cuda":
            device = "cuda:0"
            if not torch.cuda.is_available() or torch.cuda.device_count() != 1:
                raise WorkerError("각 CUDA 프로세스에 고유한 GPU 한 장이 필요합니다.")
            torch.cuda.set_device(0)
            torch.cuda.set_per_process_memory_fraction(config["gpu_memory_percent"] / 100, 0)
        phase = "분산 연결"
        transport = _connect(config, args["endpoint"], rank)
        phase = "데이터 전송 및 학습"
        _study(config, args["job"], device, transport, args["local_inputs"])
    except Exception as exc:
        if isinstance(exc, host.PlanError):
            category, message = "plan", str(exc)
        elif isinstance(exc, WorkerError) or ("fine" in globals() and isinstance(exc, fine.InputError)):
            category, message = "environment", str(exc)
        else:
            category = "sync"
            message = f"DDP rank {rank} {phase} 실패 ({type(exc).__name__}). 연결, 자원과 설정을 확인하세요."
        failure.write_text(json.dumps(dict(category=category, message=message)), encoding="ascii")
        raise SystemExit(1) from None
    finally:
        if "dist" in globals() and dist.is_initialized():
            dist.destroy_process_group()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Train, replay, or join a trusted PyTorch DDP study.")
    subs = parser.add_subparsers(dest="action", required=True)
    export = subs.add_parser("export", allow_abbrev=False, help="Export verified offline LM weights for Transformers or PEFT")
    export.add_argument("result", type=Path, help="Standalone result or a study's scholar directory")
    export.add_argument("destination", type=Path, help="New directory")
    export.add_argument("--ddp-model", type=Path, required=True, help="Original local base model")
    for command in ("run", "verify", "join"):
        sub = subs.add_parser(command, allow_abbrev=False)
        if command == "join":
            sub.add_argument("--node-rank", type=int, required=True, help="Unique secondary host index (1..nodes-1)")
        else:
            sub.add_argument("plan", type=Path, help="Declarative training JSON")
            sub.add_argument("output", type=Path, help="New result directory or its interrupted training directory")
            sub.add_argument("--csv", type=Path, help="Local numeric UTF-8 CSV on the coordinator")
        host.add_args(sub)
        host.pyexp.add_training_args(sub)
    args = parser.parse_args(argv)
    try:
        if args.action == "export":
            host.workload.export(args.result.absolute(), args.destination.absolute(), args.ddp_model.absolute())
            print("LLM 가중치 내보내기 완료")
            return 0
        config, endpoint = host.configure(args, "ddp")
        if args.action == "join":
            host.join(config, endpoint, args.node_rank, args.ddp_inputs, python_version=args.python_version)
            print("DDP 참여 완료")
            return 0
        output = args.output.absolute()
        ensure_unlinked(output)
        verify = args.action == "verify"
        result = output / "results.json"
        ensure_unlinked(result)
        if verify and (not result.is_file() or result.stat().st_size > 1024**2):
            raise ValueError("재검산할 DDP 결과가 없습니다.")
        if not verify and output.exists() and (not output.is_dir() or
                                               any(p.name != ".training" for p in output.iterdir())):
            raise ValueError("기존 결과를 덮어쓰지 않습니다. 새 폴더를 지정하세요.")
        if args.plan.stat().st_size > host.pyexp.MAX_CODE:
            raise ValueError("DDP JSON은 128 KiB 이내여야 합니다.")
        code = args.plan.read_text(encoding="utf-8-sig")
        dataset = None
        if args.csv is not None:
            if not args.csv.is_file() or args.csv.stat().st_size > 2 * 1024**3:
                raise ValueError("CSV는 2 GiB 이내의 일반 파일이어야 합니다.")
            dataset = {"path": str(args.csv.absolute()), "sha256": digest_file(args.csv), "missing": ""}
        if verify:
            previous = json.loads(result.read_bytes())
            if not isinstance(previous, dict) or not isinstance(previous.get("runtime"), dict):
                raise ValueError("재검산할 DDP 실행 환경이 없습니다.")
            if (previous["runtime"].get("ddp_config") != config
                    or previous.get("code_sha256", {}).get("experiment") != sha256(code.encode()).hexdigest()):
                raise ValueError("최초 학습의 입력, 계획과 DDP 설정을 다시 지정하세요.")
            args.python_version = host.sandbox.replay_version(args.python_version, previous["runtime"].get("python"))
        record = host.execute(config, endpoint, {"experiment": code}, dataset, output / host.pyexp.MODEL, verify,
                              local_inputs=args.ddp_inputs, python_version=args.python_version)
        if not record["passed"]:
            raise ValueError(next(iter(record["errors"].values())))
        record["dataset_sha256"] = dataset["sha256"] if dataset else None
        if verify:
            if record != previous:
                raise ValueError("저장한 실험과 재검산 결과가 다릅니다.")
        else:
            with result.open("x", encoding="utf8") as stream:
                json.dump(record, stream, indent=2, allow_nan=False)
        print(json.dumps(record, allow_nan=False))
        return 0
    except (ValueError, OSError, host.pyexp.ExperimentError) as exc:
        print(f"DDP 오류: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Checkpoint lifecycle on the host and tensor-only training helpers in the isolated worker."""

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import random


MODEL_LIMIT = 32 * 1024**3
CHECKPOINT_LIMIT = 48 * 1024**3
CHECKPOINT = "progress.safetensors"
PART = "progress.tmp"


def _contents(slot):
    from _publication_files import ensure_unlinked

    ensure_unlinked(slot)
    for path in slot.iterdir():
        ensure_unlinked(path)
        if (path.name not in (CHECKPOINT, PART) or not path.is_file()
                or path.stat().st_nlink != 1 or path.stat().st_size > CHECKPOINT_LIMIT + 16 * 1024**2):
            raise ValueError("학습 체크포인트 전용 폴더에 잘못된 파일이 있습니다.")
        yield path


@contextmanager
def workspaces(root, inputs, names):
    """Only the selected role's scratch subdirectory is writable by its worker."""
    from _publication_files import digest_file, ensure_unlinked
    from autoresearch import digest, lock_project
    from _scholar_sandbox import consume_pause

    signature = digest({"inputs": inputs, "helper": digest_file(Path(__file__)),
                        "runner": digest_file(Path(__file__).with_name("_scholar_python.py")),
                        "sandbox": digest_file(Path(__file__).with_name("_scholar_sandbox.py"))})
    marker = root / "identity"
    ensure_unlinked(marker)
    if not root.exists():
        root.mkdir(parents=True)
        with marker.open("x", encoding="ascii") as stream:
            stream.write(signature)
    if not marker.is_file() or marker.stat().st_nlink != 1 or marker.stat().st_size != 64:
        raise ValueError("기존 학습 경로를 덮어쓰지 않습니다. 새 결과 경로를 지정하세요.")
    with marker.open("rb") as stream:
        lock_project(stream)
        stream.seek(0)
        if stream.read(65) != signature.encode("ascii"):
            raise ValueError("이전 체크포인트의 코드, 데이터 또는 실행 설정이 다릅니다. 같은 설정으로 재개하세요.")
        slots = {}
        for name in names:
            slot = root / name
            ensure_unlinked(slot)
            slot.mkdir(exist_ok=True)
            list(_contents(slot))
            slots[name] = slot
        # Interrupts, timeout and host termination leave the last atomic checkpoint in place.
        yield slots
        for slot in slots.values():
            for path in list(_contents(slot)):
                path.unlink()
            slot.rmdir()
    marker.unlink()
    consume_pause(root)
    if not any(root.iterdir()):
        root.rmdir()


def fingerprint(tensor):
    """Compare parameter updates without keeping a CPU duplicate of the model in memory."""
    import torch

    return sha256(tensor.detach().cpu().contiguous().reshape(-1).view(torch.uint8).numpy()).digest()


def _checksum(metadata, tensors):
    code = sha256(metadata.encode("utf8"))
    for key in sorted(tensors):
        v = tensors[key]
        code.update(json.dumps([key, str(v.dtype), list(v.shape)]).encode("ascii"))
        code.update(fingerprint(v))
    return code.hexdigest()


class Training:
    """One CUDA process. Methods are exposed to the experiment as the TRAINING global."""

    def __init__(self, count, slot, steps, error):
        self.devices = tuple(f"cuda:{i}" for i in range(count))
        self.path = Path(slot) / CHECKPOINT
        self._steps = steps
        self._error = error
        self._parallel = None
        self._last_save = 0
        self._gradients = set()
        self.restored = 0
        self._initialized = False

    def parallelize(self, model):
        import torch

        model = model.to(self.devices[0])
        if len(self.devices) == 1:
            return model
        if self._parallel is not None:
            raise self._error("parallel")
        # Hooks are copied to the replicas. Require real backward work, not just device visibility.
        def observe(module, args, output):
            def track(value):
                if isinstance(value, torch.Tensor) and value.requires_grad:
                    value.register_hook(lambda grad: self._gradients.add(grad.device.index))
                elif isinstance(value, (tuple, list, dict)):
                    for part in (value.values() if isinstance(value, dict) else value):
                        track(part)
            track(output)

        model.register_forward_hook(observe)
        self._parallel = torch.nn.DataParallel(model, device_ids=list(range(len(self.devices))))
        return self._parallel

    def check_devices(self, model, updated):
        expected = set(range(len(self.devices)))
        if self._parallel is not None and model is self._parallel:
            if not updated or self._gradients != expected:
                raise self._error("parallel")
        elif updated != expected:
            raise self._error("parallel")
        if self.path.is_file() and not self._initialized:
            raise self._error("restore")

    def save(self, step, model, optimizer, *, scheduler=None, scaler=None):
        """Atomic safetensors, including optimizer buffers and the default RNG streams."""
        import numpy as np
        import torch
        from safetensors.torch import save_file

        if (not self._initialized or type(step) is not int or step <= max(self.restored, self._last_save)
                or step != self.restored + self._steps(model)):
            raise self._error("step")
        tensors = {"model." + key: value for key, value in model.state_dict().items()}
        if sum(t.numel() * t.element_size() for t in tensors.values()) > MODEL_LIMIT:
            raise self._error("weights")
        opt = optimizer.state_dict()
        state = {}
        for index, fields in opt["state"].items():
            state[index] = {}
            for key, value in fields.items():
                if isinstance(value, torch.Tensor):
                    tensors[f"optimizer.{index}.{key}"] = value
                else:
                    state[index][key] = value
        tensors["rng.cpu"] = torch.get_rng_state()
        for index, value in enumerate(torch.cuda.get_rng_state_all()):
            tensors[f"rng.gpu.{index}"] = value
        if sum(t.numel() * t.element_size() for t in tensors.values()) > CHECKPOINT_LIMIT:
            raise self._error("checkpoint_size")
        algorithm, keys, pos, have, cached = np.random.get_state()
        metadata = json.dumps({
            "step": step, "optimizer": type(optimizer).__name__, "state": state, "groups": opt["param_groups"],
            "python": random.getstate(), "numpy": [algorithm, keys.tolist(), pos, have, cached],
            "scheduler": scheduler.state_dict() if scheduler is not None else None,
            "scaler": scaler.state_dict() if scaler is not None else None,
        }, allow_nan=False, separators=(",", ":"))
        # One independent host allocation per tensor, including tied weights.
        tensors = {key: t.detach().to("cpu", copy=True, memory_format=torch.contiguous_format)
                   for key, t in tensors.items()}
        part = self.path.with_name(PART)
        save_file(tensors, str(part), metadata={"state": metadata, "sha256": _checksum(metadata, tensors)})
        part.replace(self.path)
        self._last_save = step

    def restore(self, model, optimizer, *, scheduler=None, scaler=None):
        """Call once after constructing the training objects, before taking any steps."""
        import numpy as np
        import torch
        from safetensors import safe_open

        if self._initialized or self._steps(model):
            raise self._error("restore")
        self._initialized = True
        if not self.path.is_file():
            return 0
        try:
            with safe_open(str(self.path), framework="pt", device="cpu") as saved:
                info = saved.metadata()
                tensors = {k: saved.get_tensor(k) for k in saved.keys()}
                if _checksum(info["state"], tensors) != info["sha256"]:
                    raise ValueError
                meta = json.loads(info["state"])
                step = meta["step"]
                if type(step) is not int or step < 1 or meta["optimizer"] != type(optimizer).__name__:
                    raise ValueError
                model.load_state_dict({k[6:]: t for k, t in tensors.items() if k.startswith("model.")})
                states = {int(k): v for k, v in meta["state"].items()}
                for key, t in tensors.items():
                    if key.startswith("optimizer."):
                        _, index, field = key.split(".", 2)
                        # Some optimizers keep 'step' on the host. Drop mappings before the next replace.
                        states[int(index)][field] = t.clone() if field == "step" else t
                for name, obj in (("scheduler", scheduler), ("scaler", scaler)):
                    if (obj is None) != (meta[name] is None):
                        raise ValueError
                    if obj is not None:
                        obj.load_state_dict(meta[name])
                optimizer.load_state_dict({"state": states, "param_groups": meta["groups"]})
                version, keys, cached = meta["python"]
                random.setstate((version, tuple(keys), cached))
                np.random.set_state(tuple(meta["numpy"]))
                torch.set_rng_state(tensors["rng.cpu"])
                torch.cuda.set_rng_state_all([tensors[f"rng.gpu.{i}"] for i in range(len(self.devices))])
                self.restored = step
        except Exception as exc:
            raise self._error("restore") from exc
        return self.restored

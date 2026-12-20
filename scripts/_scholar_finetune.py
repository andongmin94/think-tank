"""Local, operator-selected DDP workloads. Imported only by a project PyTorch worker."""

from array import array
from hashlib import sha256
import json
import math
from pathlib import Path
import random
import sys
from types import ModuleType

import numpy as np
import torch
import torch.distributed as dist
from torch.nn import functional as F
from torch.utils.data import Subset, default_collate

from _publication_files import digest_file
import _scholar_training as training
import _scholar_workload as workload


class InputError(ValueError):
    """Fixed diagnostic only. Never relay module exceptions, token text or local paths."""


def _load_module(path, digest):
    source = path.read_bytes()
    if sha256(source).hexdigest() != digest:
        raise InputError("선택한 Python 모듈이 변경되었습니다.")
    # Execute the bytes we checked, not a possibly stale .pyc or another import of the path.
    module = ModuleType("_local_ddp_model")
    module.__file__ = str(path)
    sys.modules[module.__name__] = module
    exec(compile(source, str(path), "exec"), module.__dict__)
    for name in ("build_model", "build_datasets", "loss"):
        if not callable(getattr(module, name, None)):
            raise InputError("모듈에는 build_model(), build_datasets(data_path), loss(model, batch)가 필요합니다.")
    return module


def _move(value, device):
    if isinstance(value, torch.Tensor):
        return value.to(device)
    if isinstance(value, dict):
        return {k: _move(v, device) for k, v in value.items()}
    if isinstance(value, tuple) and hasattr(value, "_fields"):
        return type(value)(*(_move(v, device) for v in value))
    if isinstance(value, (tuple, list)):
        return type(value)(_move(v, device) for v in value)
    return value


def _seed(value):
    torch.manual_seed(value)
    random.seed(value)
    np.random.seed(value % (2**32))


class Corpus:
    """Index nonempty UTF-8 records once. Tokenize only the rows this rank consumes."""

    def __init__(self, path, folder, config, length):
        from tokenizers import Tokenizer

        context = getattr(config, "max_position_embeddings", None)
        if isinstance(context, int) and length > context:
            raise InputError("max_length가 기본 모델의 컨텍스트 길이를 초과합니다.")
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.no_padding()
        self.tokenizer.no_truncation()
        self.length = length
        self.bos = getattr(config, "bos_token_id", None)
        eos = getattr(config, "eos_token_id", None)
        self.eos = next(iter(eos), None) if isinstance(eos, list) else eos
        self.pad = getattr(config, "pad_token_id", None)
        if self.pad is None:
            self.pad = self.eos
        if self.pad is None:
            self.pad = 0
        self.offsets = array("Q")
        self.path = path
        self.jsonl = path.suffix.lower() == ".jsonl"
        with path.open("rb") as src:
            while True:
                offset = src.tell()
                line = src.readline(4 * 1024**2 + 1)
                if not line:
                    break
                if len(line) > 4 * 1024**2:
                    raise InputError("LLM 학습 자료의 한 행은 4 MiB 이내여야 합니다.")
                if line.strip():
                    self.offsets.append(offset)
        if len(self.offsets) < 2:
            raise InputError("훈련 및 평가에 쓸 LLM 레코드가 부족합니다.")

    def __len__(self):
        return len(self.offsets)

    def _tokens(self, text):
        return self.tokenizer.encode(text, add_special_tokens=False).ids

    def __getitem__(self, index):
        with self.path.open("rb") as stream:
            stream.seek(self.offsets[index])
            line = stream.readline(4 * 1024**2 + 1).decode("utf-8-sig").rstrip("\r\n")
        try:
            row = json.loads(line) if self.jsonl else {"text": line}
        except ValueError as exc:
            raise InputError("LLM 입력의 JSONL 행 형식을 확인하세요.") from exc
        if (not isinstance(row, dict) or set(row) not in ({"text"}, {"prompt", "completion"})
                or any(not isinstance(v, str) or not v.strip() for v in row.values())):
            raise InputError("JSONL 한 줄에는 text 또는 prompt와 completion 문자열이 필요합니다.")
        prefix = [self.bos] if self.bos is not None else []
        if "prompt" in row:
            # Keep the end of long prompts and always reserve space for a response.
            context = prefix + self._tokens(row["prompt"])
            answer = self._tokens(row["completion"])
            if not context or not answer:
                raise InputError("LLM 지시문과 응답에 각각 토큰이 필요합니다.")
            room = max(1, self.length - len(answer) - int(self.eos is not None))
            context = context[-room:]
            ids = context + answer
            masked = len(context)
        else:
            ids = prefix + self._tokens(row["text"])
            masked = 1
        if self.eos is not None and ids and ids[-1] != self.eos:
            ids.append(self.eos)
        ids = ids[:self.length]
        if len(ids) <= masked:
            raise InputError("예측할 토큰이 없는 LLM 레코드입니다.")
        return ids, [-100] * masked + ids[masked:]

    def collate(self, items):
        width = max(len(ids) for ids, _ in items)
        tokens = torch.full((len(items), width), self.pad, dtype=torch.long)
        labels = torch.full_like(tokens, -100)
        mask = torch.zeros_like(tokens)
        for i, (ids, targets) in enumerate(items):
            tokens[i, :len(ids)] = torch.tensor(ids)
            labels[i, :len(ids)] = torch.tensor(targets)
            mask[i, :len(ids)] = 1
        return tokens, mask, labels


class _TrainingRows:
    def __init__(self, corpus):
        self.corpus = corpus

    def __len__(self):
        return len(self.corpus) - (len(self.corpus) + 4) // 5

    def __getitem__(self, index):
        return self.corpus[index + 1 + index // 4]


def _next_token(model, batch):
    tokens, mask, labels = batch
    logits = model(input_ids=tokens, attention_mask=mask, use_cache=False).logits[:, :-1]
    targets = labels[:, 1:]
    total = F.cross_entropy(logits.float().reshape(-1, logits.size(-1)), targets.reshape(-1),
                            ignore_index=-100, reduction="sum")
    return total, int((targets != -100).sum().item())


def _language_model(folder, path, work, spec):
    from transformers import AutoModelForCausalLM

    if workload.model_digest(folder) != work["model_sha256"]:
        raise InputError("기본 모델이나 토크나이저가 변경되었습니다.")
    model = AutoModelForCausalLM.from_pretrained(
        str(folder), local_files_only=True, trust_remote_code=False, use_safetensors=True,
        dtype=torch.float32, attn_implementation="eager", use_kernels=False,
    )
    model.config.use_cache = False
    corpus = Corpus(path, folder, model.config, spec["max_length"])
    if corpus.jsonl != (work["data_format"] == "jsonl"):
        raise InputError("학습 자료의 JSONL 또는 일반 텍스트 형식이 변경되었습니다.")
    if work["finetune"] == "lora":
        from peft import LoraConfig, get_peft_model

        model = get_peft_model(model, LoraConfig(**workload.LORA))
    return model, corpus


class AdapterState:
    """Only trainable LoRA tensors enter checkpoints and exported PEFT weights."""

    def __init__(self, model):
        self.model = model

    def state_dict(self):
        from peft import get_peft_model_state_dict

        return get_peft_model_state_dict(self.model, save_embedding_layers=False)

    def load_state_dict(self, state):
        from peft import set_peft_model_state_dict

        expected = self.state_dict()
        if expected.keys() != state.keys() or any(expected[k].shape != v.shape for k, v in state.items()):
            raise InputError("LoRA 체크포인트의 파라미터가 일치하지 않습니다.")
        set_peft_model_state_dict(self.model, state)


def portable(state):
    """Write plain tensors, giving tied embeddings independent storage for safetensors."""
    weights, storage = {}, set()
    for name, t in state.state_dict().items():
        if not isinstance(t, torch.Tensor):
            raise InputError("DDP 모델 상태는 safetensors로 저장할 수 있는 텐서여야 합니다.")
        value = t.detach().cpu().contiguous()
        address = value.untyped_storage().data_ptr()
        if address in storage:
            value = value.clone()
        weights[name] = value
        storage.add(address)
    return weights


def sync_buffers(model, transport):
    # In particular, BatchNorm updates local running statistics during a forward.
    with torch.no_grad():
        for buffer in model.buffers():
            if buffer.numel():
                value = buffer.contiguous().to(transport)
                dist.broadcast(value, 0)
                if value.data_ptr() != buffer.data_ptr():
                    buffer.copy_(value)


class LocalTask:
    def __init__(self, work, paths, spec, device, transport, agree):
        rank, world = dist.get_rank(), dist.get_world_size()
        path = Path(paths["data"]) if "data" in paths else None
        if path is not None and digest_file(path) != work["data_sha256"]:
            raise InputError("선택한 로컬 학습 데이터가 변경되었습니다.")
        self.language = work["kind"] == "causal_lm"
        if self.language:
            model, corpus = _language_model(Path(paths["model"]), path, work, spec)
            train = _TrainingRows(corpus)
            valid = Subset(corpus, range(0, len(corpus), 5))
            self.collate = corpus.collate
            self.loss = _next_token
        else:
            module = _load_module(Path(paths["module"]), work["module_sha256"])
            model = module.build_model()
            train, valid = module.build_datasets(path)
            self.collate = getattr(module, "collate_fn", default_collate)
            self.loss = module.loss
        if not isinstance(model, torch.nn.Module) or len(train) < world or len(valid) < 1:
            raise InputError("DDP 모델과 각 작업자에 배정할 훈련·평가 자료를 확인하세요.")
        self.state = AdapterState(model) if work.get("finetune") == "lora" else model
        trainable = [p for p in model.parameters() if p.requires_grad]
        if not trainable:
            raise InputError("학습할 파라미터가 하나 이상 필요합니다.")
        state_bytes = sum(t.numel() * t.element_size() for t in self.state.state_dict().values())
        opt_bytes = 2 * sum(p.numel() * p.element_size() for p in trainable) if spec["optimizer"] == "adamw" else 0
        if state_bytes > training.MODEL_LIMIT or state_bytes + opt_bytes > training.CHECKPOINT_LIMIT:
            raise InputError("학습 모델 또는 체크포인트의 크기 한도를 초과합니다.")
        layout = [(k, list(v.shape), str(v.dtype), v.requires_grad) for k, v in model.named_parameters()]
        signature = [len(train), len(valid), layout]
        agree(sha256(json.dumps(signature).encode()).digest(), transport)
        self.model = model.to(device)
        self.model.train()
        self.device, self.transport = device, transport
        self.train = Subset(train, range(rank, len(train), world))
        self.valid = Subset(valid, range(rank, len(valid), world))
        self.batch = min(spec["batch_size"], len(train) // world)
        self.trainable = sum(p.numel() for p in self.model.parameters() if p.requires_grad)

    def _sum(self, model, dataset, indices):
        items = [dataset[int(i)] for i in indices]
        result = self.loss(model, _move(self.collate(items), self.device))
        if isinstance(result, tuple) and len(result) == 2:
            total, count = result
        else:
            count = len(items)
            total = result * count if isinstance(result, torch.Tensor) else None
        if (not isinstance(total, torch.Tensor) or total.ndim != 0 or not total.is_floating_point()
                or not torch.isfinite(total) or type(count) is not int or count < 1):
            raise InputError("loss는 유한한 스칼라 평균 텐서 또는 (손실 합계 텐서, 양의 정수 개수)여야 합니다.")
        return total, count

    def train_loss(self, wrapper, indices, step):
        # Step-derived, rank-local randomness makes dropout and augmentations resumable.
        _seed(42 + step * dist.get_world_size() + dist.get_rank())
        total, count = self._sum(wrapper, self.train, indices)
        if not total.requires_grad:
            raise InputError("학습 손실은 DDP 모델의 출력에 연결되어야 합니다.")
        # DDP averages gradients across ranks. Weight by actual target count, not padded length.
        n = torch.tensor([count], dtype=torch.int64, device=self.transport)
        dist.all_reduce(n)
        return total * (dist.get_world_size() / n.item())

    def evaluate(self, aggregate):
        _seed(42 + dist.get_rank())
        self.model.eval()
        sync_buffers(self.model, self.transport)
        total, count = 0.0, 0
        with torch.inference_mode():
            for start in range(0, len(self.valid), self.batch):
                ids = range(start, min(start + self.batch, len(self.valid)))
                loss, n = self._sum(self.model, self.valid, ids)
                total += loss.item()
                count += n
        pair = torch.tensor([total, count], dtype=torch.float64, device=self.transport)
        if aggregate:
            parts = [torch.empty_like(pair) for _ in range(dist.get_world_size())]
            dist.all_gather(parts, pair)
            rows = [p.tolist() for p in parts]
            value = math.fsum(s for s, _ in rows) / sum(n for _, n in rows)
        else:
            dist.all_reduce(pair)
            value = (pair[0] / pair[1]).item()
        if not math.isfinite(value):
            raise InputError("검증 손실이 유한하지 않습니다.")
        return value

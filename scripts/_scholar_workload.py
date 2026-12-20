"""Local input contracts for DDP. Do not put paths or model source in a study or rendezvous."""

from hashlib import sha256
import json
from pathlib import Path
import re
import shutil

from _publication_files import digest_file, ensure_unlinked


TRAIN = {"task": "module", "optimizer": "adamw", "learning_rate": 0.002, "batch_size": 16,
         "steps": 40, "checkpoint_every": 10, "evaluation": "direct"}
LM = {**TRAIN, "task": "causal_lm", "learning_rate": 0.0002, "batch_size": 1, "steps": 8,
      "checkpoint_every": 4, "max_length": 64}
LORA = dict(r=8, lora_alpha=16, lora_dropout=0.0, target_modules="all-linear", task_type="CAUSAL_LM", bias="none")
HASH = re.compile(r"[0-9a-f]{64}")
TOKEN_FILES = ("config.json", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json",
               "generation_config.json", "added_tokens.json", "tokenizer.model", "vocab.json", "merges.txt",
               "chat_template.jinja")
INDEX = "model.safetensors.index.json"
WEIGHTS = "model.safetensors"


def add_args(parser):
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--ddp-module", type=Path, help="Local Python file implementing the DDP model interface")
    source.add_argument("--ddp-model", type=Path, help="Local Transformers causal LM directory with safetensors")
    parser.add_argument("--trust-ddp-module", action="store_true",
                        help="Run this local Python module with host permissions on this server")
    parser.add_argument("--ddp-data", type=Path, help="Local file, required for a causal LM (UTF-8 text or JSONL)")
    parser.add_argument("--ddp-finetune", choices=("lora", "full"), help="Causal LM update method (default lora)")


def validate(work):
    if not isinstance(work, dict):
        raise ValueError("DDP 로컬 실행 설정이 잘못되었습니다.")
    kind = work.get("kind")
    if kind == "module":
        keys = {"kind", "module_sha256", "data_sha256"}
    elif (kind == "causal_lm" and work.get("finetune") in ("lora", "full")
          and work.get("data_format") in ("jsonl", "text")):
        keys = {"kind", "model_sha256", "data_sha256", "finetune", "data_format"}
    else:
        raise ValueError("DDP 로컬 실행 모드를 확인하세요.")
    if set(work) != keys:
        raise ValueError("DDP 로컬 입력에는 파일 해시와 실행 방식만 저장할 수 있습니다.")
    for k, v in work.items():
        if k.endswith("_sha256") and not (kind == "module" and k == "data_sha256" and v is None):
            if not isinstance(v, str) or not HASH.fullmatch(v):
                raise ValueError("DDP 로컬 입력 해시가 올바르지 않습니다.")


def _file(path):
    ensure_unlinked(path)
    if not path.is_file() or not path.stat().st_size:
        raise ValueError("비어 있지 않은 DDP 로컬 입력 파일이 필요합니다.")
    return path


def _object(path, limit=16 * 1024**2):
    if _file(path).stat().st_size > limit:
        raise ValueError("로컬 모델 메타데이터가 너무 큽니다.")
    try:
        data = json.loads(path.read_bytes())
    except (ValueError, RecursionError) as exc:
        raise ValueError("로컬 모델 메타데이터 형식을 확인하세요.") from exc
    if not isinstance(data, dict):
        raise ValueError("로컬 모델 메타데이터가 객체가 아닙니다.")
    return data


def model_digest(folder):
    """Bind the exact model, shard map and tokenizer. Reject redirection through model metadata."""
    ensure_unlinked(folder)
    if not folder.is_dir() or (folder / "adapter_config.json").exists():
        raise ValueError("어댑터가 없는 로컬 기본 모델 폴더를 지정하세요.")
    config = _object(folder / "config.json")
    _file(folder / "tokenizer.json")
    if (not isinstance(config.get("model_type"), str) or config.get("auto_map")
            or config.get("quantization_config") or config.get("configuration_files")):
        raise ValueError("Transformers 내장 아키텍처를 사용하는 비양자화 기본 모델이 필요합니다.")
    files = [f for f in TOKEN_FILES if (folder / f).exists()]
    if (folder / INDEX).exists():
        mapping = _object(folder / INDEX).get("weight_map")
        if ((folder / WEIGHTS).exists() or not isinstance(mapping, dict) or not mapping
                or any(not isinstance(v, str) or not re.fullmatch(r"model-\d{5}-of-\d{5}\.safetensors", v)
                       for v in mapping.values())):
            raise ValueError("폴더 안의 표준 safetensors 분할 파일만 허용합니다.")
        files.extend([INDEX, *sorted(set(mapping.values()))])
    else:
        files.append(WEIGHTS)
    fingerprint = sha256()
    for name in files:
        fingerprint.update(name.encode("ascii") + b"\0" + bytes.fromhex(digest_file(_file(folder / name))))
    return fingerprint.hexdigest()


def configure(args, device):
    args.ddp_inputs = None
    module, model, data = (getattr(args, "ddp_" + name, None) for name in ("module", "model", "data"))
    trust = getattr(args, "trust_ddp_module", False)
    method = getattr(args, "ddp_finetune", None)
    if not any((module, model, data, trust, method)):
        return None
    if device != "ddp" or getattr(args, "allow_data", False) or getattr(args, "csv", None):
        raise ValueError("DDP 로컬 입력은 DDP 모드에서 공개 CSV 검색이나 --csv 없이 사용하세요.")
    if bool(module) != trust or not (module or model) or (module and (model or method)):
        raise ValueError("직접 검토한 --ddp-module에만 --trust-ddp-module을 함께 지정하세요.")
    if model and not data:
        raise ValueError("--ddp-model에는 로컬 --ddp-data 파일이 필요합니다.")
    inputs = {}
    try:
        if data:
            inputs["data"] = str(_file(data.absolute()))
        data_hash = digest_file(data) if data else None
        if module:
            if module.suffix.lower() != ".py":
                raise ValueError("로컬 모듈로는 .py 파일을 지정하세요.")
            inputs["module"] = str(_file(module.absolute()))
            work = dict(kind="module", module_sha256=digest_file(module), data_sha256=data_hash)
        else:
            inputs["model"] = str(model.absolute())
            work = dict(kind="causal_lm", model_sha256=model_digest(model.absolute()), data_sha256=data_hash,
                        finetune=method or "lora", data_format="jsonl" if data.suffix.lower() == ".jsonl" else "text")
    except OSError:
        raise ValueError("선택한 DDP 입력 파일과 사용 권한을 확인하세요.") from None
    validate(work)
    args.ddp_inputs = inputs
    return work


def check_inputs(config, inputs):
    """Only the local CLI can supply paths. A peer or a saved plan cannot select executable code."""
    work = config.get("workload")
    if work is None and inputs is None:
        return
    if not work or not isinstance(inputs, dict):
        raise ValueError("DDP를 시작한 서버에서 로컬 입력을 다시 지정하세요.")
    validate(work)
    names = {"module" if work["kind"] == "module" else "model"}
    if work["data_sha256"]:
        names.add("data")
    if set(inputs) != names or not all(isinstance(p, str) and Path(p).is_absolute() for p in inputs.values()):
        raise ValueError("선택한 DDP 입력과 실행 방식이 다릅니다.")


def guide(work):
    lm = work["kind"] == "causal_lm"
    task = ("Fine-tune the operator's local pretrained causal LM with " + work["finetune"] +
            ". Hold out every fifth nonempty record starting with the first. Evaluate mean next-token "
            "negative log-likelihood over unmasked targets. For instruction data mask the prompt. "
            "Use max_length 8..32768 within the model context length."
            if lm else "Use the operator's trusted PyTorch model, datasets and loss. Do not invent their contents. "
                       "Evaluate the weighted mean validation loss returned by the module.")
    return ("Select kind local and exactly one metric key loss. " + task +
            " Return approach and code. code is a JSON string with these exact fields: " +
            json.dumps(LM if lm else TRAIN, separators=(",", ":")) +
            ". Choose optimizer adamw or sgd, 0 < learning_rate <= 1, batch_size 1..65536 per rank, "
            "steps 1..10000000 and checkpoint_every 1..steps. Evaluation is direct for experiment and "
            "aggregate for replicate. All other training settings must match. No paths, source or example data.")


def parse(spec, work):
    expected = LM if work["kind"] == "causal_lm" else TRAIN
    if not isinstance(spec, dict) or set(spec) != set(expected) or spec["task"] != expected["task"]:
        raise ValueError("로컬 DDP JSON 필드는 " + ", ".join(expected) + "이어야 합니다.")
    if expected is LM and (type(spec["max_length"]) is not int or not 8 <= spec["max_length"] <= 32768):
        raise ValueError("max_length는 8~32768 사이의 정수여야 합니다.")


def export(result, destination, base):
    """Make a portable PEFT adapter or full Transformers directory. No model import or pickle."""
    for path in (result, destination, base):
        ensure_unlinked(path)
    if destination.exists():
        raise ValueError("내보낼 새 폴더를 지정하세요.")
    report = _object(result / "results.json")
    if "attempts" in report:
        if not report.get("verified") or not report["attempts"]:
            raise ValueError("학습과 대조를 마친 연구만 내보낼 수 있습니다.")
        report = report["attempts"][-1]
    work = report.get("runtime", {}).get("ddp_config", {}).get("workload")
    validate(work)
    if not report.get("passed") or work["kind"] != "causal_lm" or work["model_sha256"] != model_digest(base):
        raise ValueError("완료된 LLM 학습과 동일한 기본 모델이 필요합니다.")
    weights = _file(result / WEIGHTS)
    if digest_file(weights) != report.get("model_sha256"):
        raise ValueError("학습한 가중치 해시가 다릅니다.")
    destination.mkdir(parents=True)
    if work["finetune"] == "lora":
        cfg = dict(LORA, inference_mode=True, peft_type="LORA", base_model_name_or_path="")
        (destination / "adapter_config.json").write_text(json.dumps(cfg, indent=2), encoding="utf8")
        shutil.copyfile(weights, destination / "adapter_model.safetensors")
    else:
        # The original precision may differ. Preserve the trained weights on an automatic reload.
        config = _object(base / "config.json")
        config.pop("torch_dtype", None)
        config["dtype"] = "float32"
        (destination / "config.json").write_text(json.dumps(config, indent=2), encoding="utf8")
        for name in TOKEN_FILES:
            if name != "config.json" and (base / name).is_file():
                shutil.copyfile(base / name, destination / name)
        shutil.copyfile(weights, destination / WEIGHTS)

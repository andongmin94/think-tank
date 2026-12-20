"""Opt-in local model inputs, real DDP training and portable Hugging Face outputs."""

import argparse
import importlib
import json
import os
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
ddp = importlib.import_module("_scholar_ddp")
local = ddp.workload
CPU = ["--ddp-device", "cpu", "--ddp-backend", "gloo", "--ddp-nodes", "1", "--ddp-workers", "2", "--training-hours", "1"]
CNN = ROOT / "examples" / "ddp_cnn.py"
SFT = ROOT / "examples" / "ddp_sft.jsonl"
REAL = pytest.mark.skipif(os.getenv("THINK_TANK_TEST_DDP") != "1", reason="requires project PyTorch")
LM = pytest.mark.skipif(os.getenv("THINK_TANK_TEST_LM") != "1", reason="requires requirements-llm.txt")


def options(*flags, device="ddp"):
    parser = argparse.ArgumentParser(allow_abbrev=False)
    ddp.add_args(parser)
    ddp.pyexp.add_training_args(parser)
    parser.add_argument("--allow-data", action="store_true")
    parser.add_argument("--csv")
    args = parser.parse_args([*CPU, *map(str, flags)])
    config, _ = ddp.configure(args, device)
    return config, args.ddp_inputs


def test_trust_is_local_never_inferred_or_inherited(tmp_path):
    source = tmp_path / "사적인 코드.py"
    source.write_text("raise RuntimeError('not imported while validating')", encoding="utf8")
    for args in (["--ddp-module", source], ["--trust-ddp-module"], ["--ddp-data", SFT],
                 ["--ddp-finetune", "full"], ["--ddp-model", tmp_path],
                 ["--ddp-module", source, "--trust-ddp-module", "--ddp-finetune", "full"],
                 ["--ddp-module", source, "--trust-ddp-module", "--allow-data"],
                 ["--ddp-module", source, "--trust-ddp-module", "--csv", str(SFT)]):
        with pytest.raises(ValueError):
            options(*args)
    with pytest.raises(ValueError):
        options("--ddp-module", source, "--trust-ddp-module", device="cpu")
    config, paths = options("--ddp-module", source, "--trust-ddp-module", "--ddp-data", SFT)
    work = config["workload"]
    assert work == {"kind": "module", "module_sha256": ddp.digest_file(source), "data_sha256": ddp.digest_file(SFT)}
    assert paths == {"module": str(source), "data": str(SFT)}
    assert source.name not in json.dumps(config, ensure_ascii=False) and str(source) not in ddp.guide(config)
    assert work["module_sha256"] not in ddp.guide(config)
    for inputs in (None, {"module": str(source)}, dict(paths, extra="x")):
        with pytest.raises(ValueError):
            local.check_inputs(config, inputs)
    with pytest.raises(ValueError):
        ddp.validate(dict(config, workload=dict(work, module=str(source))))
    with pytest.raises(ValueError):
        ddp.validate(dict(config, workload=dict(work, data_sha256="bad")))


def test_model_and_data_are_bound_and_external_shards_rejected(tmp_path):
    (tmp_path / "config.json").write_bytes(b'{"model_type":"gpt2"}')
    (tmp_path / "tokenizer.json").write_bytes(b'{"tokenizer":"test"}')
    (tmp_path / "model.safetensors").write_bytes(b'weights')
    args = ["--ddp-model", tmp_path, "--ddp-data", SFT]
    config, paths = options(*args)
    work = config["workload"]
    assert work["kind"] == "causal_lm" and work["finetune"] == "lora" and set(paths) == {"model", "data"}
    assert work["data_sha256"] == ddp.digest_file(SFT) and work["data_format"] == "jsonl"
    text = tmp_path / "same.txt"
    text.write_bytes(SFT.read_bytes())
    other = options(*args[:-1], text)[0]["workload"]
    assert other == dict(work, data_format="text")
    with pytest.raises(ValueError):
        local.validate(dict(work, data_format="pickle"))
    (tmp_path / "tokenizer.json").write_bytes(b'{"tokenizer":"different"}')
    assert options(*args)[0]["workload"]["model_sha256"] != work["model_sha256"]
    with pytest.raises(ValueError):
        options(*args, "--trust-ddp-module")
    (tmp_path / "model.safetensors").rename(tmp_path / "model-00001-of-00001.safetensors")
    index = tmp_path / local.INDEX
    index.write_bytes(b'{"weight_map":{"k":"model-00001-of-00001.safetensors"}}')
    assert options(*args, "--ddp-finetune", "full")[0]["workload"]["finetune"] == "full"
    for bad in ("../model-00001-of-00001.safetensors", "pytorch_model.bin", "/outside", "http://example.org"):
        index.write_text(json.dumps({"weight_map": {"k": bad}}), encoding="utf8")
        with pytest.raises(ValueError):
            options(*args)
    (tmp_path / "config.json").write_bytes(b'{"model_type":"gpt2","auto_map":{"a":"b"}}')
    with pytest.raises(ValueError):
        options(*args)


@pytest.mark.parametrize("name,plan", [("module", local.TRAIN), ("lm", local.LM)])
def test_model_plans_have_no_executable_fields(name, plan):
    work = {"kind": plan["task"]}
    raw = (ROOT / "examples" / f"ddp_{name}.json").read_text(encoding="utf8")
    assert ddp.parse(raw, False, work) == plan and ddp.metric(plan) == "loss"
    for bad in (dict(plan, path="test"), dict(plan, task="classification"), dict(plan, steps=True),
                dict(plan, max_length=2), dict(plan, learning_rate=float("nan")), dict(plan, optimizer="exec")):
        with pytest.raises(ddp.PlanError):
            ddp.parse(json.dumps(bad), False, work)
    with pytest.raises(ddp.PlanError):
        ddp.parse(raw, True, work)
    with pytest.raises(ddp.PlanError):
        ddp.parse(raw, False)


def _execute(root, config, paths, spec, *, verify=False, pair=True):
    programs = {"experiment": json.dumps(spec)}
    if pair:
        programs["replicate"] = json.dumps(dict(spec, evaluation="aggregate"))
    return ddp.execute(config, None, programs, None, root / local.WEIGHTS, verify, keys=["loss"], local_inputs=paths)


@REAL
def test_custom_model_with_buffers_dropout_and_cold_verify(tmp_path):
    config, paths = options("--ddp-module", CNN, "--trust-ddp-module")
    spec = dict(local.TRAIN, steps=12, checkpoint_every=4)
    report = _execute(tmp_path, config, paths, spec)
    assert report["passed"] and report["training"]["experiment"]["trainable_parameters"] > 0
    assert report["values"]["experiment"]["loss"] == pytest.approx(report["values"]["replicate"]["loss"])
    assert report == _execute(tmp_path, config, paths, spec, verify=True)
    assert not (tmp_path / ".training").exists() and str(CNN) not in str(report)


@REAL
def test_weighted_updates_with_different_active_branches_per_rank(tmp_path):
    from safetensors.torch import load_file

    path = tmp_path / "branches.py"
    path.write_text("""import torch
from torch import nn


class Branches(nn.Module):
    def __init__(self):
        super().__init__()
        self.short = nn.Parameter(torch.zeros(1))
        self.long = nn.Parameter(torch.zeros(1))

    def forward(self, x):
        bias = self.short if x.numel() == 1 else self.long
        return x - bias


def build_model():
    return Branches()


def build_datasets(data_path):
    return [torch.tensor([1.]), torch.tensor([3., 4., 5.])], [torch.zeros(1), torch.zeros(2)]


def collate_fn(samples):
    return {"sequence": torch.cat(samples)}


def loss(model, batch):
    errors = model(batch["sequence"])
    return errors.square().sum(), errors.numel()
""", encoding="utf8")
    config, inputs = options("--ddp-module", path, "--trust-ddp-module")
    spec = dict(local.TRAIN, steps=1, batch_size=1, checkpoint_every=1, optimizer="sgd", learning_rate=0.1)
    result = _execute(tmp_path, config, inputs, spec)
    assert result["passed"]
    weights = load_file(tmp_path / local.WEIGHTS)
    # One global batch with four items. Each rank uses only one parameter.
    assert weights["short"].item() == pytest.approx(0.1 * 2 * 1 / 4)
    assert weights["long"].item() == pytest.approx(0.1 * 2 * (3 + 4 + 5) / 4)
    for values in result["values"].values():
        assert values["loss"] == pytest.approx((0.05**2 + 2 * 0.6**2) / 3)


@pytest.fixture
def tiny_lm(tmp_path, monkeypatch):
    # Generated locally so CI never needs an account, model download or training corpus.
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("HF_HOME", str(tmp_path / "hf"))
    monkeypatch.setenv("USE_HUB_KERNELS", "0")
    from tokenizers import Tokenizer, models, pre_tokenizers
    from transformers import LlamaConfig, LlamaForCausalLM, PreTrainedTokenizerFast
    import torch

    torch.manual_seed(9)
    vocab = ["<pad>", "<unk>", "<s>", "</s>", "Return", "the", "second", "color", "Colors", "Answer",
             ":", ",", ".", "green", "white", "blue", "black", "red", "silver", "purple", "orange",
             "brown", "pink", "gold", "rose"]
    tok = Tokenizer(models.WordLevel({name: i for i, name in enumerate(vocab)}, unk_token="<unk>"))
    tok.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer = PreTrainedTokenizerFast(tokenizer_object=tok, unk_token="<unk>", pad_token="<pad>",
                                       bos_token="<s>", eos_token="</s>")
    folder = tmp_path / "base"
    tokenizer.save_pretrained(folder)
    config = LlamaConfig(vocab_size=len(vocab), hidden_size=24, intermediate_size=48, num_attention_heads=4,
                         num_hidden_layers=2, num_key_value_heads=2, max_position_embeddings=96, pad_token_id=0,
                         bos_token_id=2, eos_token_id=3, tie_word_embeddings=True)
    LlamaForCausalLM(config).bfloat16().save_pretrained(folder, max_shard_size="16KB")
    return folder


@LM
def test_corpus_masking_padding_and_split(tiny_lm, tmp_path):
    from _scholar_finetune import Corpus, _TrainingRows
    from transformers import AutoConfig

    data = tmp_path / "test.jsonl"
    data.write_text('{"prompt":"Return the second color","completion":"red"}\n'
                    '{"text":"green"}\n' + '{"text":"white blue"}\n' * 5, encoding="utf8")
    corpus = Corpus(data, tiny_lm, AutoConfig.from_pretrained(tiny_lm, local_files_only=True), 16)
    ids, mask, labels = corpus.collate([corpus[0], corpus[1]])
    assert ids[0, -2:].tolist() == [17, 3] and labels[0, -2:].tolist() == [17, 3]
    assert (labels[0, :-2] == -100).all() and (labels[1, 3:] == -100).all() and (mask[1, 3:] == 0).all()
    rows = list(range(13))
    train = _TrainingRows(rows)
    assert [train[i] for i in range(len(train))] == [i for i in rows if i % 5]


@LM
@pytest.mark.parametrize("mode", ["lora", "full"])
def test_offline_sharded_lm_and_standard_reload(tmp_path, tiny_lm, mode):
    from transformers import AutoModelForCausalLM
    from safetensors.torch import load_file
    from peft import PeftModel, get_peft_model_state_dict
    import torch

    assert (tiny_lm / local.INDEX).is_file()
    flags = ["--ddp-model", tiny_lm, "--ddp-data", SFT, "--ddp-finetune", mode]
    config, paths = options(*flags)
    output = tmp_path / "trained"
    report = _execute(output, config, paths, dict(local.LM, steps=3, checkpoint_every=2, batch_size=2))
    assert report["passed"] and report["values"]["experiment"]["loss"] > 0
    stats = report["training"]["experiment"]
    assert (0 < stats["trainable_parameters"] < stats["parameters"]) == (mode == "lora")
    (output / "results.json").write_text(json.dumps(report), encoding="utf8")
    dest = tmp_path / "portable"
    local.export(output, dest, tiny_lm)
    with pytest.raises(ValueError):
        local.export(output, dest, tiny_lm)
    model = AutoModelForCausalLM.from_pretrained(tiny_lm if mode == "lora" else dest, local_files_only=True,
                                                dtype="auto" if mode == "full" else torch.float32,
                                                trust_remote_code=False, use_safetensors=True, use_kernels=False)
    assert model.dtype == torch.float32
    if mode == "lora":
        model = PeftModel.from_pretrained(model, dest, local_files_only=True)
        tensors = get_peft_model_state_dict(model, save_embedding_layers=False)
    else:
        tensors = model.state_dict()
    disk = load_file(output / "model.safetensors")
    assert tensors.keys() == disk.keys() and all(torch.equal(tensors[k], v) for k, v in disk.items())
    assert not (output / ".training").exists()

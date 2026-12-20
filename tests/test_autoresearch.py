"""Exercise unattended run, one-step IPC, interruption, and independent replay."""

import hashlib
import importlib
import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
auto = importlib.import_module("autoresearch")
MIXING = "두 준위 혼합각의 격자 오차와 적분 상한 편향을 구분할 수 있을까?"


def call(project, command, *args, manual=False, fail=False):
    script = SCRIPTS / ("research.py" if manual else "autoresearch.py")
    result = subprocess.run([sys.executable, "-E", "-s", "-S", "-B", "-X", "utf8", script, command, project, *args],
                            capture_output=True, cwd=SCRIPTS.parent, timeout=20)
    if fail:
        assert result.returncode != 0 and not result.stdout and b"Traceback" not in result.stderr
        return json.loads(result.stderr)["error"]
    assert result.returncode == 0 and not result.stderr, result.stderr
    return json.loads(result.stdout)


def initialize(root, question=MIXING):
    project = root / "연구 & 실험"
    call(project, "init", "--question", question, manual=True)
    return project


def state(project):
    return json.loads((project / "autonomy.json").read_text(encoding="utf-8"))


def assert_verified(project):
    before = {p.name: p.read_bytes() for p in project.iterdir() if p.is_file()}
    assert call(project, "verify")["verified"]
    assert before == {p.name: p.read_bytes() for p in project.iterdir() if p.is_file()}


def test_start_step_resume_and_independent_cutoff_reference(tmp_path):
    project = initialize(tmp_path)
    call(project, "run", "--demo", manual=True)
    original = (project / "research.json").read_bytes()
    (project / "mixing_angle.py").write_text("raise AssertionError('untrusted')", encoding="utf-8")
    call(project, "start")
    plan = state(project)
    assert plan["status"] == "running" and plan["steps"] == [] and plan["mode"] == "mixing"
    assert plan["question"] == MIXING and plan["max_steps"] == 16 and plan["atol"] == 1e-5
    assert all(plan[k] for k in ("hypothesis", "alternative", "plan", "stop_when", "limitations"))
    call(project, "start", fail=True)
    call(project, "run", "--atol", "1", fail=True)
    assert state(project) == plan
    call(project, "step")
    first = state(project)["steps"]
    assert len(first) == 1 and not (project / "research-report.md").exists()
    assert_verified(project)
    call(project, "run")
    final = state(project)
    steps = final["steps"]
    assert final["status"] == "completed" and steps[:1] == first
    assert [s["index"] for s in steps] == list(range(1, len(steps) + 1))
    assert steps[0]["cutoff"] == steps[1]["cutoff"] and steps[1]["grid_error"] < steps[0]["grid_error"]
    assert steps[1]["cutoff_bias"] > 1 and steps[2]["cutoff"] > steps[1]["cutoff"]
    assert steps[-2]["cutoff"] == steps[-1]["cutoff"] and steps[-2]["density"] < steps[-1]["density"]
    for step in steps:
        assert step["evaluations"] == step["density"] * step["cutoff"]
        assert step["error_sum"] >= step["absolute_error"] - 1e-15
        assert step["observation"] and step["reason"] and step["next_step"]
    reference = math.degrees(math.atan(0.2)) / 2
    for step in steps[-2:]:
        assert abs(step["points"][0]["value"] - reference) <= plan["atol"]
    report = (project / "research-report.md").read_bytes()
    assert hashlib.sha256(report).hexdigest() == final["report_sha256"]
    assert all(text in report.decode("utf-8") for text in (
        MIXING, final["conclusion"], final["limitations"], "autoresearch.py verify",
        f"{sum(s['evaluations'] for s in steps):,}", final["code_sha256"]["mixing_angle.py"]))
    assert (project / "research.json").read_bytes() == original
    for command in ("start", "step", "run"):
        call(project, command, fail=True)
    assert state(project) == final
    assert_verified(project)
    call(project, "verify", manual=True)


@pytest.mark.parametrize(("options", "status", "count"), [
    (["--max-steps", "1"], "budget_exhausted", 1),
    (["--atol", "1e-24"], "inconclusive", 1),
    (["--max-steps", "2", "--atol", "2"], "completed", 2),
])
def test_evidence_and_budget_have_different_endings(tmp_path, options, status, count):
    project = initialize(tmp_path)
    call(project, "run", *options)
    result = state(project)
    assert result["status"] == status and len(result["steps"]) == count
    assert result["conclusion"] and (project / "research-report.md").is_file()
    assert_verified(project)


@pytest.mark.parametrize(("question", "expected"), [
    ("integrate sin(x) from 0 to pi", 2),
    ("0부터 1까지 exp(-x*x) 적분", math.sqrt(math.pi) * math.erf(1) / 2),
])
def test_integral_uses_supplied_function_and_bounds(tmp_path, question, expected):
    project = initialize(tmp_path, question)
    call(project, "run")
    result = state(project)
    assert result["mode"] == "integral" and result["status"] == "completed"
    assert result["steps"][-1]["points"][-1]["value"] == pytest.approx(expected, abs=1e-5)
    assert "_quadrature.py" in result["code_sha256"]
    assert_verified(project)


def series(tmp_path, values):
    project = initialize(tmp_path, "크기에 따른 변화는 어떤 모형으로 예측할까?")
    data = tmp_path / "수치 자료.csv"
    rows = [f"{2**i},{v}" for i, v in enumerate(values)]
    data.write_text("size,value\n" + "\n".join(reversed(rows)) + "\n", encoding="utf-8")
    return project, data


def test_csv_holdout_is_blind_and_refit_cannot_erase_a_miss(tmp_path):
    train = [2, 1.25, 1.0625, 1.015625]
    clean, csv = series(tmp_path / "A", train + [1.00390625, 1.0009765625])
    call(clean, "run", "--mode", "csv", "--input", csv)
    first = state(clean)
    assert first["input"]["sha256"] == hashlib.sha256(csv.read_bytes()).hexdigest()
    assert first["status"] == "completed" and len(first["steps"]) == 3
    assert first["steps"][-1]["winners"] == ["L+a/n²"]
    assert first["steps"][0]["target_sizes"] == [16, 32]
    assert [p["value"] for p in first["steps"][0]["points"]] == train
    assert_verified(clean)
    different, changed = series(tmp_path / "B", train + [9, 12])
    call(different, "run", "--input", changed)
    second = state(different)
    assert second["steps"][0] == first["steps"][0]
    assert second["status"] == "inconclusive" and len(second["steps"]) == 4
    assert second["steps"][1]["refit"] and second["steps"][2]["target_sizes"] == [32]
    assert second["steps"][-1]["winners"] == []
    assert_verified(different)


@pytest.mark.parametrize(("values", "status"), [
    ([1, 2, 3], "inconclusive"), ([1, 1, 1, 1], "inconclusive"),
    ([1, 2, 4, 8, 16], "completed"), ([2, 0.5, 1.25, 0.875, 1.0625], "completed"),
])
def test_csv_little_evidence_ties_and_competing_models(tmp_path, values, status):
    project, csv = series(tmp_path, values)
    call(project, "run", "--input", csv)
    result = state(project)
    assert result["status"] == status
    if status == "completed":
        winner, = result["steps"][-1]["winners"]
        assert winner.startswith("선형" if values[0] == 1 else "교대")
    assert_verified(project)


def test_unsupported_or_invalid_plan_creates_nothing(tmp_path):
    project = initialize(tmp_path, "내년의 강수량은?")
    error = call(project, "run", fail=True)
    assert "--input" in error and "적분" in error
    for options in (["--max-steps", "0"], ["--max-steps", "65"], ["--atol", "nan"], ["--atol", "-1"],
                    ["--mode", "csv"], ["--input", "relative.csv"], ["--mode", "mixing", "--input", tmp_path]):
        call(project, "start", *options, fail=True)
    assert list(project.iterdir()) == [project / "research.json"]
    report = project / "research-report.md"
    report.write_bytes(b"preserve")
    call(project, "run", "--mode", "mixing", fail=True)
    assert report.read_bytes() == b"preserve" and not (project / "autonomy.json").exists()


def test_changed_source_design_and_history_block_resume(tmp_path):
    project, csv = series(tmp_path, [2, 1.5, 1.25, 1.125])
    call(project, "start", "--input", csv)
    checkpoint = project / "autonomy.json"
    original = checkpoint.read_bytes()
    source = csv.read_bytes()
    csv.write_bytes(source + b"\n")
    for verb in ("step", "verify"):
        call(project, verb, fail=True)
    csv.write_bytes(source)
    manual = project / "research.json"
    data = manual.read_bytes()
    manual.write_bytes(data.replace(b'"hypothesis": ""', b'"hypothesis": "different"'))
    call(project, "run", fail=True)
    assert checkpoint.read_bytes() == original
    manual.write_bytes(data)
    forged = state(project)
    forged["max_steps"] = 64
    checkpoint.write_text(json.dumps(forged), encoding="utf-8")
    call(project, "step", fail=True)
    assert state(project) == forged
    checkpoint.write_bytes(original)
    call(project, "run")
    assert_verified(project)


def test_replay_even_if_checksum_is_recomputed_and_report_is_replaced(tmp_path):
    project = initialize(tmp_path)
    call(project, "run")
    checkpoint, report = project / "autonomy.json", project / "research-report.md"
    before, output = checkpoint.read_bytes(), report.read_bytes()
    for field in ("conclusion", "observation", "code", "plan"):
        saved = state(project)
        if field == "observation":
            saved["steps"][0]["observation"] = "changed"
        elif field == "code":
            saved["code_sha256"]["autoresearch.py"] = "0" * 64
        else:
            saved[field] = "changed"
        del saved["state_sha256"]
        saved["state_sha256"] = auto.digest(saved)
        checkpoint.write_text(json.dumps(saved), encoding="utf-8")
        call(project, "verify", fail=True)
        checkpoint.write_bytes(before)
    report.write_bytes(b"changed")
    call(project, "verify", fail=True)
    call(project, "run", fail=True)
    assert report.read_bytes() == b"changed"
    report.unlink()
    call(project, "verify", fail=True)
    call(project, "run")
    assert report.read_bytes() == output and checkpoint.read_bytes() == before


@pytest.fixture
def codex_double(monkeypatch):
    """Never import or execute a provider. Record only calls without a replay payload."""
    from types import SimpleNamespace

    requests = []
    stub = SimpleNamespace(fail=False)

    def plan(question, atol, max_steps, *, recorded=None):
        if recorded is None:
            requests.append(("plan", question))
            recorded = {"plan_id": "fixed", "limit": max_steps}
        assert recorded["plan_id"] == "fixed"
        return dict(parameters=recorded, hypothesis="A", alternative="B", plan="compare",
                    stop_when="two checks", limitations="synthetic")

    def step(parameters, steps, atol, *, recorded=None):
        index = len(steps) + 1
        if recorded is None:
            requests.append(("review", index))
            if stub.fail:
                raise ValueError("review interrupted")
            review = {"stop": index == 2 and parameters["limit"] == 2}
        else:
            review = recorded["review"]
        return {"step": {"index": index, "action": "test", "observation": str(index * 0.5),
                         "reason": "reviewed", "next_step": "stop" if review["stop"] else "again",
                         "points": [{"size": index, "value": index * 0.5}], "review": review},
                "status": "completed" if review["stop"] else "running",
                "conclusion": "done" if review["stop"] else ""}

    stub.plan, stub.step = plan, step
    monkeypatch.setitem(sys.modules, "_codex_study", stub)
    original = auto.digest_file
    monkeypatch.setattr(auto, "digest_file", lambda path: "a" * 64 if path.name == "_codex_study.py" else original(path))
    return requests, stub


def test_codex_requires_opt_in_each_time_and_verifies_offline(tmp_path, codex_double):
    requests, _ = codex_double
    project = initialize(tmp_path, "0≤x≤1에서 x³+x가 1에 도달하는 지점을 구해 줘.")
    folder = str(project)
    for args in (["run", folder], ["start", folder, "--mode", "codex"], ["run", folder, "--mode", "codex"],
                 ["run", folder, "--mode", "codex", "--allow-codex", "--input", str(project / "private.csv")]):
        assert auto.main(args) != 0
    assert requests == [] and not (project / "autonomy.json").exists()
    assert auto.main(["start", folder, "--mode", "codex", "--allow-codex", "--max-steps", "2"]) == 0
    assert len(requests) == 1
    checkpoint = project / "autonomy.json"
    for verb in ("step", "run"):
        before = checkpoint.read_bytes()
        assert auto.main([verb, folder]) != 0
        assert auto.main(["verify", folder]) == 0
        assert checkpoint.read_bytes() == before
        assert auto.main([verb, folder, "--allow-codex"]) == 0
    done = state(project)
    assert done["status"] == "completed" and done["codex_requests"] == 3
    assert set(done["code_sha256"]) >= {"_quadrature.py", "_codex_study.py"}
    assert auto.main(["verify", folder]) == 0
    assert auto.main(["run", folder, "--allow-codex"]) != 0
    text = (project / "research-report.md").read_text(encoding="utf-8")
    assert "Codex" in text and "로컬 계산" in text and "--allow-codex" not in text
    for field in ("parameters", "review", "steps"):
        saved = json.loads(json.dumps(done))
        if field == "review":
            del saved["steps"][0]["review"]
        elif field == "steps":
            saved["steps"][0] = None
        else:
            saved["parameters"] = None
        del saved["state_sha256"]
        saved["state_sha256"] = auto.digest(saved)
        checkpoint.write_text(json.dumps(saved), encoding="utf-8")
        assert auto.main(["verify", folder]) != 0
    assert [r[0] for r in requests] == ["plan", "review", "review"]


@pytest.mark.parametrize("fail_first", [True, False])
def test_codex_three_review_cap_includes_interrupted_attempt(tmp_path, codex_double, fail_first):
    requests, stub = codex_double
    project = initialize(tmp_path, "함수의 근을 구하라")
    folder = str(project)
    stub.fail = fail_first
    result = auto.main(["run", folder, "--mode", "codex", "--allow-codex", "--max-steps", "64"])
    if fail_first:
        assert result != 0 and state(project)["steps"] == []
        stub.fail = False
        assert auto.main(["run", folder, "--allow-codex"]) == 0
    else:
        assert result == 0
    saved = state(project)
    assert len(saved["steps"]) == (2 if fail_first else 3)
    assert saved["status"] == "budget_exhausted" and saved["codex_requests"] == 4
    assert auto.main(["verify", folder]) == 0
    assert len(requests) == 4


def test_interruption_and_single_writer(tmp_path, monkeypatch):
    project = initialize(tmp_path)
    call(project, "start")
    with (project / "research.json").open("rb") as guard:
        auto.lock_project(guard)
        call(project, "step", fail=True)
    assert state(project)["steps"] == []
    advance = auto.advance

    def interrupt(study):
        advance(study)
        if len(study["steps"]) == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(auto, "advance", interrupt)
    with pytest.raises(KeyboardInterrupt):
        auto.main(["run", str(project)])
    saved = state(project)["steps"]
    assert len(saved) == 1
    call(project, "run")
    assert state(project)["steps"][:1] == saved
    assert_verified(project)

"""Offline Codex adapter and local numerical tool tests. Never call a service."""

import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _codex_study as cs
import autoresearch
import research


def action(tool="root", expr="x**3+x-1", a=0, b=1):
    return dict(tool=tool, expression=expr, lower=a, upper=b, purpose="측정 조건을 바꿔 비교한다.")


def initial(first):
    return dict(hypothesis="임계점은 0.68보다 크다.", alternative="임계점은 0.68 이하다.",
                plan="근을 찾은 뒤 경계의 부호를 비교한다.", stop_when="두 관측이 일치한다.",
                limitations="무차원 모형에만 해당한다.", next=first)


def review(nxt=None, decision="completed"):
    return dict(decision=decision, assessment="두 수치를 비교한다.", next=nxt)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("unexpected model call")
    monkeypatch.setattr(subprocess, "run", blocked)


def test_with_real_engine_replay_never_sends_or_mutates(tmp_path, monkeypatch):
    folder = tmp_path / "질문 한 건"
    question = "x**3+x가 1인 지점과 0.68을 비교한다."
    assert research.main(["init", str(folder), "--question", question, "--hypothesis", "private text"]) == 0
    replies = [initial(action()), review(action("value", "x**3+x-1", 0.68, 0.68), "continue"), review()]
    prompts = []

    def ask(task, context, schema):
        prompts.append(json.dumps(context))
        return replies[len(prompts) - 1]

    monkeypatch.setattr(cs, "_ask", ask)
    assert autoresearch.main(["run", str(folder), "--mode", "codex", "--allow-codex"]) == 0
    assert len(prompts) == 3
    assert all("private text" not in p and str(folder) not in p for p in prompts)
    assert "0.682" in prompts[1]
    files = {f: f.read_bytes() for f in folder.iterdir()}
    state = json.loads(files[folder / "autonomy.json"])
    assert state["status"] == "completed" and state["codex_requests"] == 3
    assert state["steps"][1]["points"][0]["value"] < 0
    assert "0.682" in files[folder / "research-report.md"].decode("utf-8")
    monkeypatch.setattr(cs, "_ask", lambda *a: pytest.fail("replay requested an AI call"))
    assert autoresearch.main(["verify", str(folder)]) == 0
    assert files == {f: f.read_bytes() for f in folder.iterdir()}


@pytest.mark.parametrize(("trial", "expected"), [
    (action(), 0.6823278038),
    (action("integral", "sin(x)", 0, math.pi), 2),
    (action("value", "sqrt(x)", 9, 9), 3),
    (action("minimum", "(x-0.5)**2"), 0),
    (action("maximum", "x*(1-x)"), 0.25),
    (action("sum", "x*x", 1, 10), 385),
])
def test_tool_values_are_calculated_locally(trial, expected):
    cs._validate_action(trial)
    actual = cs._measure(trial, 1e-8)
    assert actual["points"][0]["value"] == pytest.approx(expected, abs=1e-8)
    assert actual["evaluations"] > 0


@pytest.mark.parametrize("trial", [action("root", "x*x+1"), action("root", "1/(x-0.5)"),
                                    action("integral", "1/x"), action("value", "exp(x)", 800, 800)])
def test_absent_measurement_cannot_support_a_result(trial):
    assert cs._measure(trial, 1e-5)["points"] == []


@pytest.mark.parametrize("trial", [
    action("command"), action("sum", "x", 0, 4096), action("value", "x", 0, 1),
    action("value", "x", math.inf, math.inf), action("root", "input()"), action("integral", "x.real"),
    dict(action(), command="extra"), dict(action(), observed_value=12),
])
def test_invalid_model_request_is_not_executable(trial):
    with pytest.raises(ValueError):
        cs._validate_action(trial)


def test_no_unsupported_fallback_or_repeated_experiment(monkeypatch):
    design = initial(None)
    monkeypatch.setattr(cs, "_ask", lambda *args: design)
    params = cs.plan("외부 데이터가 필요하다", 1e-5, 4)["parameters"]
    assert cs.step(params, [], 1e-5)["status"] == "inconclusive"
    design = initial(action())
    params = cs.plan("목표 지점을 계산한다.", 1e-5, 4)["parameters"]
    with pytest.raises(ValueError):
        cs.step(params, [], 1e-5, recorded={"review": review()})
    with pytest.raises(ValueError):
        cs.step(params, [], 1e-5, recorded={"review": review(action(), "continue")})
    with pytest.raises(ValueError):
        cs.step(params, [], 1e-5, recorded={})


def test_7963787_resume_keeps_budget_on_missing_cli_and_replays_offline(tmp_path, monkeypatch):
    import _agent_cli as agents

    folder = tmp_path / "study"
    assert research.main(["init", str(folder), "--question", "numerical test"]) == 0
    with monkeypatch.context() as patches:
        patches.setattr(cs, "_ask", lambda *args: initial(action()))
        assert autoresearch.main(["start", str(folder), "--mode", "codex", "--allow-codex"]) == 0
    file = folder / "autonomy.json"
    state = json.loads(file.read_bytes())
    state.pop("state_sha256")
    hashes = state["code_sha256"]
    assert hashes.pop("_agent_cli.py") == autoresearch.digest_file(Path(agents.__file__))
    hashes.update(autoresearch.PRE_AGENT_FILES)
    autoresearch.save(folder, state)
    before = file.read_bytes()
    monkeypatch.setattr(agents, "_candidates", lambda name: [])
    monkeypatch.setattr(agents, "CACHE", tmp_path / "absent")
    monkeypatch.setenv("UV_OFFLINE", "1")
    assert autoresearch.main(["step", str(folder), "--allow-codex"]) == 2
    assert file.read_bytes() == before
    monkeypatch.setattr(agents, "_candidates", lambda name: pytest.fail("offline CLI probe"))
    assert autoresearch.main(["verify", str(folder)]) == 0
    monkeypatch.setattr(cs, "_ask", lambda *args: review(decision="inconclusive"))
    assert autoresearch.main(["run", str(folder), "--allow-codex"]) == 0
    result = json.loads(file.read_bytes())
    assert result["codex_requests"] == 2 and result["code_sha256"] == hashes
    assert autoresearch.main(["verify", str(folder)]) == 0


def test_cli_cannot_fall_back_to_an_api_key(monkeypatch):
    monkeypatch.setattr(cs, "_executable", lambda: Path("codex"))
    monkeypatch.setenv("OPENAI_API_KEY", "secret")
    monkeypatch.setenv("CODEX_API_KEY", "secret")

    def no_login(cmd, **kwargs):
        assert cmd[1:] == ["login", "status"]
        assert "OPENAI_API_KEY" not in kwargs["env"] and "CODEX_API_KEY" not in kwargs["env"]
        return subprocess.CompletedProcess(cmd, 0, b"Logged in using an API key")

    monkeypatch.setattr(subprocess, "run", no_login)
    with pytest.raises(ValueError, match="ChatGPT"):
        cs._ask("design", {"question": "test"}, cs._DESIGN)


def test_ephemeral_prompt_and_output_boundaries(monkeypatch, tmp_path):
    monkeypatch.setattr(cs, "_executable", lambda: Path("codex"))
    payload = "합성 질문 문자열"

    def invoke(cmd, **options):
        assert not options.get("shell")
        if cmd[1] == "login":
            return subprocess.CompletedProcess(cmd, 0, b"Logged in using ChatGPT")
        assert payload in options["input"].decode() and payload not in cmd
        assert "--ephemeral" in cmd and "read-only" in cmd and "shell_tool" in cmd
        assert "web_search=\"disabled\"" in cmd and "--no-subagents" in cmd
        assert Path(options["cwd"]) != tmp_path
        data = json.loads(Path(cmd[cmd.index("--output-schema") + 1]).read_text(encoding="utf-8"))
        assert not data["additionalProperties"]
        Path(cmd[cmd.index("--output-last-message") + 1]).write_text(json.dumps(initial(action())), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", invoke)
    assert cs._ask("design", {"question": payload}, cs._DESIGN) == initial(action())

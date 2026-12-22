"""Claude Code studies through a fake CLI process. No model, account or network is used."""

import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _agent_cli as agents
import _codex_study as cs
import autoresearch as auto
import research
from test_codex_study import action, initial, review
from test_scholar import offline  # noqa: F401
import scholar as study

CLAUDE = ["--allow-claude", "--allow-search", "--allow-full-text"]
CODEX = ["--allow-codex", *CLAUDE[1:]]
SUBSCRIPTION = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty"}
# Captured before any fixture blocks external calls.
REAL_RUN, REAL_ASK = subprocess.run, study.model.ask
FAKE = r'''
import json, os, sys
from pathlib import Path
home = Path(__file__).parent
plan = json.loads((home / "plan.json").read_text("utf-8"))
if sys.argv[1:] == ["auth", "status"]:
    print(json.dumps(plan["login"]) if isinstance(plan["login"], dict) else plan["login"])
    sys.exit(0 if isinstance(plan["login"], dict) and plan["login"].get("loggedIn") else 1)
prompt = sys.stdin.buffer.read().decode("utf-8")
with (home / "requests.jsonl").open("a", encoding="utf-8") as log:
    log.write(json.dumps({"argv": sys.argv[1:], "env": dict(os.environ), "files": os.listdir(), "cwd": os.getcwd(),
                          "prompt": prompt}) + "\n")
count = len((home / "requests.jsonl").read_text("utf-8").splitlines())
reply = plan["replies"][min(count, len(plan["replies"])) - 1]
if "raw" in reply:
    sys.stdout.write(reply["raw"])
else:
    envelope = {"type": "result", "subtype": "success", "is_error": False, "result": json.dumps(reply.get("answer")),
                "modelUsage": {"claude-test": {}}, **reply.get("envelope", {})}
    if "answer" in reply:
        envelope["structured_output"] = reply["answer"]
    sys.stdout.buffer.write(json.dumps(envelope, ensure_ascii=False).encode("utf-8"))
sys.stderr.write(reply.get("stderr", ""))
sys.exit(reply.get("code", 0))
'''


class Raw(dict):
    """The CLI envelope, exit code and stderr instead of a plain structured answer."""


class Fake:
    def __init__(self, folder):
        self.folder, self.path = folder, folder / ("claude" + agents.SUFFIX)
        folder.mkdir()
        self.path.touch(mode=0o755)
        (folder / "fake.py").write_text(FAKE, encoding="utf-8")
        self.login = SUBSCRIPTION
        self.replies()

    def replies(self, *replies):
        self.queue = [r if isinstance(r, Raw) else {"answer": r} for r in replies]
        (self.folder / "requests.jsonl").unlink(missing_ok=True)

    @property
    def requests(self):
        log = self.folder / "requests.jsonl"
        return [json.loads(line) for line in log.read_text("utf-8").splitlines()] if log.exists() else []


@pytest.fixture
def claude(tmp_path, monkeypatch):
    fake = Fake(tmp_path / "가짜 claude")

    def run(cmd, **options):
        assert cmd[0] == fake.path.resolve() and not options.get("shell")
        (fake.folder / "plan.json").write_text(json.dumps({"login": fake.login, "replies": fake.queue}), encoding="utf-8")
        options["env"] = {**options["env"], "PYTHONUTF8": "1"}
        return REAL_RUN([sys.executable, "-B", str(fake.folder / "fake.py"), *cmd[1:]], **options)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(agents, "_candidates", lambda name: [fake.path] if name == "claude" else pytest.fail("Codex"))
    monkeypatch.setattr(agents, "_version", lambda path, name: "2.1.354")
    monkeypatch.setattr(agents, "_install", lambda *args: pytest.fail("install"))
    return fake


def snapshot(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def project_folder(tmp_path):
    folder = tmp_path / "근 찾기"
    assert research.main(["init", str(folder), "--question", "x**3+x가 1인 지점과 0.68을 비교한다."]) == 0
    return folder


def numeric_replies():
    return [initial(action()), review(action("value", "x**3+x-1", 0.68, 0.68), "continue"), review()]


def test_request_is_isolated_and_uses_stdin(claude, monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_OAUTH_TOKEN",
                 "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_SESSION_ID", "CLAUDECODE"):
        monkeypatch.setenv(name, "private")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "login-location")
    claude.replies(initial(None))
    schema = cs._DESIGN
    assert agents.ask_claude("비공개가 아닌 질문", schema, limit=32768) == initial(None)
    request, = claude.requests
    argv, env = request["argv"], request["env"]
    assert request["prompt"] == "비공개가 아닌 질문" and request["prompt"] not in argv
    assert request["files"] == [] and not Path(request["cwd"]).exists()

    def value(option):
        return argv[argv.index(option) + 1]

    assert argv[0] == "-p" and value("--output-format") == "json" and json.loads(value("--json-schema")) == schema
    assert value("--tools") == "" and value("--setting-sources") == "" and value("--max-turns") == "1"
    assert {"--strict-mcp-config", "--safe-mode", "--disable-slash-commands", "--no-session-persistence"} <= set(argv)
    assert "--bare" not in argv and "--model" not in argv
    assert "private" not in env.values() and env["CLAUDE_CONFIG_DIR"] == "login-location"
    assert env["CLAUDE_CODE_MAX_RETRIES"] == "0" and env["MAX_STRUCTURED_OUTPUT_RETRIES"] == "1"
    assert env["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"


@pytest.mark.parametrize("login", [
    {"loggedIn": False, "authMethod": "none", "apiProvider": "firstParty"},
    {**SUBSCRIPTION, "authMethod": "api_key"}, {**SUBSCRIPTION, "authMethod": "oauth_token"},
    {**SUBSCRIPTION, "authMethod": "api_key_helper"}, {**SUBSCRIPTION, "apiProvider": "bedrock"},
    {"loggedIn": True}, "private words",
])
def test_only_subscription_login_is_accepted_before_a_request(claude, login):
    claude.login = login
    with pytest.raises(agents.AgentUnavailable, match="claude.ai 구독") as error:
        agents.ask_claude("question", cs._DESIGN, limit=32768)
    assert str(claude.path) in str(error.value) and "auth login --claudeai" in str(error.value)
    assert "private words" not in str(error.value) and not claude.requests


@pytest.mark.parametrize(("reply", "message"), [
    (Raw(code=1, envelope=dict(is_error=True, api_error_status=429, result="API Error: private")), "사용 한도"),
    (Raw(code=1, envelope=dict(is_error=True, result="You've hit your session limit · resets 3:45pm")), "사용 한도"),
    (Raw(code=1, envelope=dict(is_error=True, api_error="no_credential", result="Not logged in · Please run /login")),
     "로그인"),
    (Raw(code=1, envelope=dict(is_error=True, api_error_status=401, result="Failed to authenticate.")), "로그인"),
    (Raw(code=1, envelope=dict(is_error=True, subtype="error_max_structured_output_retries", errors=["private"])),
     "JSON 형식"),
    (Raw(code=1, envelope=dict(is_error=True, subtype="error_max_turns")), "JSON 형식"),
    (Raw(envelope=dict(result="plain words")), "JSON 형식"),
    (Raw(answer=["not an object"]), "JSON 형식"),
    (Raw(raw="private words"), "올바른 JSON"),
    (Raw(raw="[]"), "응답을 받지 못했습니다"),
    (Raw(answer={}, envelope=dict(is_error=True, api_error_status=500, result="private")), "연결"),
    (Raw(raw="", stderr="error: unknown option '--safe-mode'", code=1), "옵션을 지원하지"),
    (Raw(raw="", stderr="private", code=3), "종료 코드 3"),
    (Raw(code=1, envelope=dict(is_error=True, result="Opus's safeguards flagged this message")), "안전 정책"),
    (Raw(answer={"text": "가" * 11000}), "크기 한도"),
    (Raw(raw="x" * 200000), "크기 한도"),
])
def test_failures_are_distinguished_without_a_retry(claude, reply, message):
    claude.replies(reply)
    with pytest.raises(ValueError, match=message) as error:
        agents.ask_claude("question", cs._DESIGN, limit=32768)
    assert not isinstance(error.value, agents.AgentUnavailable) and "private" not in str(error.value)
    assert len(claude.requests) == 1


def test_timeout_and_program_inside_the_study(claude, monkeypatch, tmp_path):
    run = subprocess.run

    def slow(cmd, **options):
        if cmd[1] == "auth":
            return run(cmd, **options)
        assert options["timeout"] == 240
        raise subprocess.TimeoutExpired(cmd, 240)

    monkeypatch.setattr(subprocess, "run", slow)
    with pytest.raises(ValueError, match="시간이 초과"):
        agents.ask_claude("question", cs._DESIGN, limit=32768)
    monkeypatch.setattr(agents, "prepare_agent", lambda name, project: {"path": str(claude.path)})
    with pytest.raises(ValueError, match="연구 폴더"):
        agents.ask_claude("question", cs._DESIGN, limit=32768, project=tmp_path)


def test_numerical_study_names_claude_and_replays_offline(claude, tmp_path, monkeypatch, capsys):
    folder = project_folder(tmp_path)
    claude.replies(*numeric_replies())
    assert auto.main(["start", str(folder), "--mode", "codex", "--allow-claude"]) == 0
    before = snapshot(folder)
    for flags in (["--allow-codex"], [], ["--allow-codex", "--allow-claude"]):
        capsys.readouterr()
        assert auto.main(["run", str(folder), *flags]) == 2
        assert "--allow-claude" in json.loads(capsys.readouterr().err)["error"]
    assert snapshot(folder) == before and len(claude.requests) == 1
    assert auto.main(["step", str(folder), "--allow-claude"]) == 0
    assert auto.main(["run", str(folder), "--allow-claude"]) == 0
    state = json.loads((folder / auto.STATE).read_bytes())
    assert state["agent"] == "claude" and state["mode"] == "codex" and state["codex_requests"] == 3
    report = (folder / auto.REPORT).read_text(encoding="utf-8")
    assert "**Claude Code 자율 연구 · completed**" in report and "**codex" not in report
    assert "Claude Code가 제안한" in report and "Claude Code의 해석" in report
    # The recorded mode and file names keep their identifiers.
    assert "Codex" not in report and "Codex" not in json.dumps(state, ensure_ascii=False)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("replay started a program"))
    done = snapshot(folder)
    assert auto.main(["verify", str(folder)]) == 0 and snapshot(folder) == done
    del state["agent"], state["state_sha256"]
    (folder / auto.STATE).write_text(research.serialize({**state, "state_sha256": auto.digest(state)}), encoding="utf-8")
    assert auto.main(["verify", str(folder)]) == 2


def test_3afe23a_claude_study_keeps_its_report(claude, tmp_path):
    folder = project_folder(tmp_path)
    claude.replies(*numeric_replies())
    assert auto.main(["start", str(folder), "--mode", "codex", "--allow-claude"]) == 0
    state = json.loads((folder / auto.STATE).read_bytes())
    del state["state_sha256"]
    state["code_sha256"].update(auto.PRE_LABEL_FILES)
    auto.save(folder, state)
    assert auto.main(["run", str(folder), "--allow-claude"]) == 0
    assert "**codex · completed**" in (folder / auto.REPORT).read_text(encoding="utf-8")
    assert auto.main(["verify", str(folder)]) == 0


def test_numerical_budget_and_login_failure(claude, tmp_path, capsys):
    folder = project_folder(tmp_path)
    claude.replies(initial(action()), Raw(raw="broken"))
    assert auto.main(["start", str(folder), "--mode", "codex", "--allow-claude"]) == 0
    claude.login = {"loggedIn": False}
    assert auto.main(["step", str(folder), "--allow-claude"]) == 2
    assert json.loads((folder / auto.STATE).read_bytes())["codex_requests"] == 1
    claude.login = SUBSCRIPTION
    for _ in range(3):
        assert auto.main(["step", str(folder), "--allow-claude"]) == 2
    assert auto.main(["run", str(folder), "--allow-claude"]) == 0
    state = json.loads((folder / auto.STATE).read_bytes())
    assert state["status"] == "budget_exhausted" and "Claude Code 요청 예산" in state["conclusion"]
    assert len(claude.requests) == 4 and auto.main(["verify", str(folder)]) == 0


def test_codex_study_rejects_the_other_agent(claude, tmp_path, monkeypatch, capsys):
    folder = project_folder(tmp_path)
    with monkeypatch.context() as patches:
        patches.setattr(cs, "_ask", lambda *args: initial(action()))
        assert auto.main(["start", str(folder), "--mode", "codex", "--allow-codex"]) == 0
    before = snapshot(folder)
    assert "agent" not in json.loads(before[Path(auto.STATE)])
    capsys.readouterr()
    assert auto.main(["run", str(folder), "--allow-claude"]) == 2
    assert "--allow-codex를" in json.loads(capsys.readouterr().err)["error"]
    assert snapshot(folder) == before and not claude.requests


def test_both_agents_are_refused_before_a_file_is_written(claude, tmp_path):
    folder = project_folder(tmp_path)
    before = snapshot(folder)
    both = ["--allow-codex", "--allow-claude"]
    assert auto.main(["run", str(folder), "--mode", "codex", *both]) == 2
    assert study.main(["run", str(folder), *both, *CLAUDE[1:]]) == 2
    assert snapshot(folder) == before and not claude.requests


@pytest.mark.parametrize("mode", ["mixing", "integral", "csv", "codex"])
def test_362bbc3_numerical_studies_still_verify(tmp_path, monkeypatch, mode):
    folder, options = project_folder(tmp_path), []
    if mode == "integral":
        folder = tmp_path / "적분"
        assert research.main(["init", str(folder), "--question", "integrate sin(x) from 0 to pi"]) == 0
    if mode == "csv":
        source = tmp_path / "data.csv"
        source.write_text("size,value\n" + "".join(f"{n},{2 + 3 / n}\n" for n in (2, 4, 8, 16, 32, 64)), encoding="utf-8")
        options = ["--input", str(source)]
    if mode == "codex":
        replies = iter(numeric_replies())
        monkeypatch.setattr(cs, "_ask", lambda *args: next(replies))
        options = ["--allow-codex"]
    assert auto.main(["start", str(folder), "--mode", mode, *options]) == 0
    state = json.loads((folder / auto.STATE).read_bytes())
    del state["state_sha256"]
    old = {k: v for k, v in auto.PRE_CLAUDE_FILES.items() if k in state["code_sha256"]}
    assert len(old) == (3 if mode == "codex" else 1)
    state["code_sha256"].update(old)
    auto.save(folder, state)
    assert auto.main(["run", str(folder), *(options if mode == "codex" else [])]) == 0
    assert json.loads((folder / auto.STATE).read_bytes())["code_sha256"] == state["code_sha256"]
    assert auto.main(["verify", str(folder)]) == 0
    assert f"**{mode} · " in (folder / auto.REPORT).read_text(encoding="utf-8")
    state["code_sha256"]["research.py"] = "0" * 64
    (folder / auto.REPORT).unlink()
    auto.save(folder, state)
    assert auto.main(["verify", str(folder)]) == 2


@pytest.fixture
def scholar_run(offline, claude, monkeypatch):  # noqa: F811
    """The offline literature double with the real request function and the fake CLI."""
    project, answers, _, cli = offline
    monkeypatch.setattr(study.model, "ask", REAL_ASK)
    claude.replies(*(answers[k] for k in ("query", "design", "experiment", "replicate", "draft", "review", "revise")))
    return project, answers, cli


def test_paper_names_claude_and_replays_offline(scholar_run, claude, monkeypatch):
    project, _, cli = scholar_run
    started = cli("start", *CLAUDE)
    assert started["agent"] == "claude" and started["codex_requests"] == 0
    cli("step", *CLAUDE)
    before = snapshot(project)
    error = cli("run", *CODEX, fail=True)
    assert "Claude Code로 시작한" in error and "--allow-claude를" in error
    assert "하나만" in cli("run", "--allow-codex", *CLAUDE, fail=True)
    cli("run", *CLAUDE[1:], fail=True)
    assert snapshot(project) == before and len(claude.requests) == 1
    state = cli("run", *CLAUDE)
    assert state["status"] == "completed" and state["codex_requests"] == len(claude.requests) == 7
    assert all("private-" not in r["prompt"] and str(project) not in r["prompt"] for r in claude.requests)
    paper = (project / "scholar/paper.md").read_text(encoding="utf-8")
    assert "Claude Code proposed the design" in paper and "Codex" not in paper
    done = snapshot(project)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("replay started a program"))
    assert cli("verify")["agent"] == "claude" and snapshot(project) == done
    for change in ({"agent": "codex"}, {"agent": None}, {}):
        altered = {k: v for k, v in state.items() if k not in ("agent", "state_sha256")}
        study.checkpoint(project, {**altered, **change})
        cli("verify", fail=True)


def test_scholar_failures_keep_the_attempt_count(scholar_run, claude):
    project, answers, cli = scholar_run
    cli("start", *CLAUDE)
    claude.login = {"loggedIn": False}
    assert "claude.ai 구독" in cli("step", *CLAUDE, fail=True)
    assert json.loads((project / study.STATE).read_bytes())["codex_requests"] == 0
    claude.login = SUBSCRIPTION
    claude.replies({"queries": [1]})
    cli("step", *CLAUDE, fail=True)
    claude.replies(Raw(code=1, envelope=dict(is_error=True, api_error_status=429, result="limit")))
    assert "사용 한도" in cli("run", *CLAUDE, fail=True)
    state = json.loads((project / study.STATE).read_bytes())
    assert state["codex_requests"] == 2 and not state["steps"] and len(claude.requests) == 1


def test_codex_paper_rejects_claude_without_a_change(offline):  # noqa: F811
    project, _, calls, cli = offline
    assert "agent" not in cli("start", *CODEX)
    cli("step", *CODEX)
    before = snapshot(project)
    error = cli("run", *CLAUDE, fail=True)
    assert "Codex로 시작한" in error and "--allow-codex를" in error
    assert snapshot(project) == before and calls == ["query"]
    cli("run", *CODEX)
    assert "Codex proposed the design" in (project / "scholar/paper.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("answer", [
    {"text": "Contact Owner@Example.co.kr."}, {"rows": [{"quote": "owner@example.museum"}]},
    {"code": "# owner@example.com\nprint(1)"}, {"code": '{"note": "owner@example.kr"}'},
])
def test_account_email_never_enters_a_study(claude, answer):
    claude.replies(answer)
    with pytest.raises(ValueError, match="이메일") as error:
        agents.ask_claude("question", {}, limit=32768)
    assert "example" not in str(error.value).lower() and len(claude.requests) == 1
    rules = claude.requests[0]["argv"]
    assert "account details" in rules[rules.index("--system-prompt") + 1]


def test_published_email_and_matrix_products_are_kept(claude):
    answer = {"quote": "Write to author@example.org.", "code": "@torch.no_grad()\ny = A@x.sum() + A@x.values + (A@x).T"}
    claude.replies(answer)
    assert agents.ask_claude("PAPER Author@example.org", {}, limit=32768) == answer


def test_every_command_fits_the_windows_limit(claude, monkeypatch):
    lengths, run = [], subprocess.run

    def measure(cmd, **options):
        lengths.append(len(subprocess.list2cmdline([str(c) for c in cmd])))
        return run(cmd, **options)

    monkeypatch.setattr(subprocess, "run", measure)
    claude.replies({})
    schemas = [study.model._schema(stage, deep, local) for stage in study.model.SCHEMAS
               for deep, local in ((False, False), (True, False), (True, True))]
    monkeypatch.setattr(cs, "_ask", lambda task, context, schema: schemas.append(schema) or review())
    cs._review({}, 1e-5, [], ["inconclusive", "continue", "completed"], "codex")
    for schema in [*schemas, cs._DESIGN]:
        agents.ask_claude("question", schema, limit=131072)
    # The remaining allowance covers a long installation path.
    assert max(lengths) < 16384 < 32767

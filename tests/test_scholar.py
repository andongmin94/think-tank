"""End-to-end scholarship with offline model/index doubles and the real restricted interpreter."""

import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
study = importlib.import_module("scholar")
ALLOW = ["--allow-codex", "--allow-search"]


def blocked(*args, **kwargs):
    pytest.fail("Unexpected external call")


def records():
    rows = []
    for i, year in enumerate((2018, 2021, 2023), 1):
        record = dict(id=f"S{i}", title="Sum of integer squares" if i == 3 else f"Test record {i}",
                      year=year, authors=["Example"],
                      venue="Offline fixture", provider="OpenAlex", doi="", url=f"https://openalex.org/W{1000000000+i}",
                      abstract="This study examines temporal coverage in a sample." if i == 2 else "",
                      retrieved_at="2026-01-01T00:00:00+00:00")
        rows.append({**record, "sha256": study.digest(record)})
    return rows


def responses():
    design = dict(kind="literature", hypothesis="Most records meet the cutoff.", alternative="At most half qualify.",
                  method="Count years since 2021 inclusive.", decision_rule="Compare count with half the sample.",
                  limitations="Small search sample.", metrics=[dict(key="count", label="Recent", unit="records")],
                  evidence=[dict(source_id="S2", field="abstract", quote="temporal coverage in a sample",
                                 relevance="The abstract addresses the coverage question.")])
    article = dict(title="Coverage of a search sample", abstract="We tested a temporal threshold.",
                   introduction="The composition of a retrieved sample affects interpretation.",
                   related_work=[dict(source_id="S2", discussion="Coverage is an explicit concern of earlier work.")],
                   methods="We compared the recorded years with the requested threshold.",
                   results="The subset contained {{count}} qualifying records.", discussion="Selection affects coverage.",
                   limitations="Search ranking constrains this observation.", conclusion="The sample majority qualified.")
    return {
        "query": {"queries": ["temporal coverage literature indexing"]},
        "design": design,
        "experiment": {"approach": "Direct count", "code": 'def experiment(papers):\n    return {"count": sum(1 for p in papers if p["year"] >= 2021)}\n'},
        "replicate": {"approach": "Complement", "code": 'def experiment(papers):\n    old = 0\n    for record in papers:\n        if record["year"] < 2021:\n            old += 1\n    return {"count": len(papers) - old}\n'},
        "draft": article,
        "review": {"verdict": "revise", "critique": "Narrow the conclusion.", "changes": "Specify scope."},
        "revise": {**article, "conclusion": "Only in this retrieved sample did a majority qualify."},
    }


@pytest.fixture
def offline(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(subprocess, "run", blocked)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", blocked)
    project = tmp_path / "관측 연구 & 기존 원고"
    assert study.research.main(["init", str(project), "--question", "How many records date from 2021 or later?",
                                "--hypothesis", "private-hypothesis"]) == 0
    (project / "paper.md").write_text("private-manuscript", encoding="utf-8")
    (project / "autonomy.json").write_text("private-history", encoding="utf-8")
    (project / "json.py").write_text("raise AssertionError('never execute')", encoding="utf-8")
    answers = responses()
    calls = []

    def ask(key, context, folder):
        assert folder == project
        prompt = json.dumps(context, ensure_ascii=False)
        assert "private-" not in prompt and str(project) not in prompt
        if key == "replicate":
            assert "experiment" not in context and "comparison" not in context
            assert json.dumps(answers["experiment"]["code"]) not in prompt
        calls.append(key)
        answer = answers[key]
        return answer(context) if callable(answer) else answer

    def search(queries):
        assert queries == answers["query"]["queries"]
        calls.append("search")
        return records()

    monkeypatch.setattr(study.model, "ask", ask)
    monkeypatch.setattr(study.sources, "search", search)
    capsys.readouterr()

    def cli(command, *args, fail=False):
        flags = list(args) if args or command == "verify" or fail else ALLOW
        code = study.main([command, str(project), *flags])
        out, err = capsys.readouterr()
        if fail:
            assert code and not out and json.loads(err)["error"]
            return json.loads(err)["error"]
        assert code == 0 and not err, err
        summary = json.loads(out)
        state = json.loads((project / "scholar.json").read_text(encoding="utf-8"))
        assert summary["status"] == state["status"] and len(state["steps"]) == summary["step_count"]
        assert summary.get("verified") == (True if command == "verify" else None)
        return state

    return project, answers, calls, cli


def test_complete_track_on_existing_project_and_offline_replay(offline, monkeypatch):
    project, answers, calls, cli = offline
    before = {p: p.read_bytes() for p in project.iterdir()}
    start = cli("start")
    assert start["steps"] == start["sources"] == [] and calls == [] and start["status"] == "running"
    cli("start", *ALLOW, fail=True)
    for count in range(1, 9):
        stage = cli("step")
        assert len(stage["steps"]) == count and stage["steps"][-1]["index"] == count
        assert not (project / "scholar/paper.md").exists()
    final = cli("run")
    assert calls == ["query", "search", "design", "experiment", "replicate", "draft", "review", "revise"]
    assert final["status"] == "completed" and final["codex_requests"] == 7
    assert [s["index"] for s in final["steps"]] == list(range(1, 10))
    assert all(p.read_bytes() == data for p, data in before.items())
    folder = project / "scholar"
    assert set(p.name for p in folder.iterdir()) == set(study.ARTIFACTS)
    paper = (folder / "paper.md").read_text(encoding="utf-8")
    assert answers["revise"]["conclusion"] in paper and "contained 2 qualifying" in paper
    assert "[S2]" in paper and "[S1]" not in paper and "{{" not in paper
    assert "@misc{S2," in (folder / "references.bib").read_text(encoding="utf-8")
    assert (folder / "experiment.py").read_bytes() == answers["experiment"]["code"].encode()
    result = json.loads((folder / "results.json").read_bytes())
    assert result["verified"] and result["attempts"][0]["values"]["replicate"] == {"count": 2}
    monkeypatch.setattr(study.model, "ask", blocked)
    monkeypatch.setattr(study.sources, "search", blocked)
    saved = {p: p.read_bytes() for p in [project / "scholar.json", *folder.iterdir()]}
    cli("verify")
    cli("run", *ALLOW, fail=True)
    assert all(p.read_bytes() == data for p, data in saved.items())
    for path, data in saved.items():
        path.write_bytes(data + b"changed")
        cli("verify", fail=True)
        assert path.read_bytes() == data + b"changed"
        path.write_bytes(data)
    source = project / "research.json"
    source.write_bytes(before[source].replace(b"How many", b"Which"))
    cli("verify", fail=True)


def test_mathematical_study_and_blind_correction(offline):
    project, answers, calls, cli = offline
    data = project / "research.json"
    obj = json.loads(data.read_bytes())
    obj["question"] = "What is the sum of squares of integers one through ten?"
    data.write_text(json.dumps(obj), encoding="utf-8")
    answers["query"]["queries"] = ["sum of squares identities"]
    answers["design"].update(kind="mathematical", hypothesis="The exact sum exceeds the sum of integers.",
                             alternative="The sum is smaller.", method="Direct sum and sums of odd integers.",
                             decision_rule="Compare the direct sum to an independent identity.",
                             evidence=[dict(source_id="S3", field="title", quote="Sum of integer squares",
                                            relevance="The title identifies the topic.")],
                             metrics=[dict(key="count", label="Sum of squares", unit="dimensionless")])
    for stage in ("draft", "revise"):
        answers[stage].update(title="Summing integer squares", abstract="We compare finite sums.",
                              introduction="Odd integers yield squares by summation.",
                              related_work=[dict(source_id="S3", discussion="The title covers sums of squares.")],
                              methods="We sum directly and expand each square as a sum of odd integers.",
                              results="Both sums equal {{count}}.", discussion="The identity agrees in this range.",
                              limitations="This is a finite check.", conclusion="The two calculations agree.")
    answers["experiment"]["code"] = 'def experiment(papers):\n    return {"count": sum(i*i for i in range(1, 11))}'
    original = answers["replicate"]

    def replica(context):
        if "error" in context:
            assert "385" not in json.dumps(context) and "previous_implementation" in context
            return {"approach": "Sum of odd terms", "code": 'def experiment(papers):\n    total = 0\n    for n in range(1,11):\n        total += sum(range(1, 2*n, 2))\n    return {"count":total}'}
        return {**original, "code": 'def experiment(papers):\n    return {"count": 999}'}

    answers["replicate"] = replica
    final = cli("run")
    assert final["status"] == "completed" and calls.count("replicate") == 2 and calls.count("experiment") == 1
    checks = json.loads((project / "scholar/results.json").read_bytes())["attempts"]
    assert [c["passed"] for c in checks] == [False, True]
    assert checks[1]["values"]["experiment"] == checks[1]["values"]["replicate"] == {"count": 385}
    cli("verify")


@pytest.mark.parametrize("problem", ["identical", "mismatch", "unsafe", "unsupported", "unbound", "review", "citation", "number"])
def test_inadequate_support_never_releases_a_paper(offline, problem):
    project, answers, calls, cli = offline
    if problem == "identical":
        answers["replicate"]["code"] = answers["experiment"]["code"].replace(" p ", " q ").replace('p["', 'q["')
    if problem == "mismatch":
        answers["replicate"]["code"] = answers["replicate"]["code"].replace("2021", "2022")
    if problem == "unsafe":
        answers["replicate"]["code"] = 'def experiment(papers):\n    import os\n    return {"count":len(papers)}'
    if problem == "unsupported":
        answers["design"]["kind"] = "unsupported"
    if problem == "unbound":
        answers["design"]["evidence"][0]["quote"] = "This passage was invented"
    if problem == "review":
        answers["review"]["verdict"] = "inconclusive"
    if problem == "citation":
        answers["revise"]["related_work"] = [dict(source_id="S99", discussion="Unretrieved")]
    if problem == "number":
        answers["revise"]["results"] = "We found {{count}} items and 987 extras."
    result = cli("run")
    assert result["status"] == "inconclusive" and result["conclusion"]
    assert calls.count("experiment") <= 2 and calls.count("replicate") <= 2
    assert not (project / "scholar/paper.md").exists()
    if problem in ("identical", "unsafe", "mismatch"):
        assert "draft" not in calls
        assert not json.loads((project / "scholar/results.json").read_bytes())["verified"]
    cli("verify")


def test_permission_and_attempts_survive_interruption(offline):
    project, answers, calls, cli = offline
    for command in ("start", "run"):
        for flags in ([], ALLOW[:1], ALLOW[1:]):
            assert "--allow-search" in cli(command, *flags, fail=True)
    assert not calls and not (project / "scholar.json").exists()
    cli("start")
    cli("step", fail=True)
    cli("step", ALLOW[0], fail=True)
    cli("run", ALLOW[1], fail=True)
    assert not calls
    pending = answers["query"]
    answers["query"] = lambda _: (_ for _ in ()).throw(ValueError("temporary failure"))
    cli("run", *ALLOW, fail=True)
    partial = cli("verify")
    assert partial["codex_requests"] == 1 and partial["steps"] == []
    answers["query"] = pending
    final = cli("run")
    assert final["status"] == "completed" and final["codex_requests"] == 8


def test_search_attempt_cap_and_no_document_overwrite(offline, monkeypatch):
    project, answers, calls, cli = offline
    folder = project / "scholar"
    folder.mkdir()
    existing = folder / "paper.md"
    existing.write_bytes(b"existing paper")
    cli("start", *ALLOW, fail=True)
    assert not calls and existing.read_bytes() == b"existing paper"
    existing.unlink()

    def fail_search(queries):
        raise ValueError("index unavailable")

    monkeypatch.setattr(study.sources, "search", fail_search)
    for _ in range(2):
        cli("run", *ALLOW, fail=True)
    assert cli("run")["status"] == "budget_exhausted"
    assert cli("verify")["search_requests"] == 2


def test_recomputed_checksum_cannot_mask_fabricated_experiment(offline):
    project, answers, calls, cli = offline
    state = cli("run")
    check = study.latest(state, "check")
    check["values"]["experiment"]["count"] = 777
    del state["state_sha256"]
    state["state_sha256"] = study.digest(state)
    (project / "scholar.json").write_text(json.dumps(state), encoding="utf-8")
    assert "재계산" in cli("verify", fail=True)


@pytest.mark.parametrize("name", ["experiment.py", "paper.md"])
def test_resume_only_a_pending_write(offline, monkeypatch, name):
    project, answers, calls, cli = offline
    path = project / "scholar" / name
    write = study.write_atomic

    def interrupted(target, data, *, new):
        if target == path:
            raise OSError("interrupted")
        write(target, data, new=new)

    monkeypatch.setattr(study, "write_atomic", interrupted)
    assert "interrupted" in cli("run", *ALLOW, fail=True)
    cli("verify", fail=True)
    assert not path.exists()
    monkeypatch.setattr(study, "write_atomic", write)
    assert cli("run")["status"] == "completed"
    assert path.is_file() and len(calls) == len(set(calls)) == 8
    cli("verify")
    path.unlink()
    cli("run", *ALLOW, fail=True)
    assert not path.exists()


def test_request_limit_and_no_query_leakage(offline):
    project, answers, calls, cli = offline
    answers["query"]["queries"] = ["How many records date from 2021 or later?"]
    for _ in range(10):
        cli("run", *ALLOW, fail=True)
    state = cli("run")
    assert state["codex_requests"] == state["max_requests"] == 10
    assert calls == ["query"] * 10 and state["status"] == "budget_exhausted"
    cli("verify")


def test_isolated_codex_transport_and_login(tmp_path, monkeypatch):
    model = study.model
    folder = tmp_path / "study"
    folder.mkdir()
    exe = tmp_path / "test-cli"
    monkeypatch.setattr(model, "_executable", lambda: exe)
    monkeypatch.setenv("OPENAI_API_KEY", "private")
    monkeypatch.setenv("CODEX_API_KEY", "private")
    monkeypatch.setenv("OPENAI_BASE_URL", "private")
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", blocked)
    question = {"question": "test question"}
    expected = {"queries": ["public search terms"]}
    mode = b"API key"
    requests = []

    def simulate(args, **kwargs):
        assert args[0] == exe and not kwargs["cwd"].is_relative_to(folder)
        assert all(key not in kwargs["env"] for key in ("OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL"))
        if args[1] == "login":
            return subprocess.CompletedProcess(args, 0, mode)
        requests.append(args)
        assert args[1] == "exec" and args[-1] == "-"
        assert {"--ephemeral", "--no-subagents", "--ignore-user-config", "read-only", "shell_tool",
                'web_search="disabled"', "memories.use_memories=false", "plugins", "apps"} <= set(args)
        assert json.loads(kwargs["input"].split(b"\nDATA\n")[1]) == question
        assert json.loads(Path(args[args.index("--output-schema") + 1]).read_bytes()) == model.SCHEMAS["query"]
        Path(args[args.index("--output-last-message") + 1]).write_text(json.dumps(expected), encoding="utf-8")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", simulate)
    with pytest.raises(ValueError, match="ChatGPT"):
        model.ask("query", question, folder)
    assert not requests
    mode = b"Logged in using ChatGPT"
    assert model.ask("query", question, folder) == expected
    assert len(requests) == 1
    monkeypatch.setattr(model, "_executable", lambda: folder / "codex")
    with pytest.raises(ValueError, match="연구 폴더"):
        model.ask("query", question, folder)


def test_metric_formulas_and_constant_aliases():
    check = study.evidence.inspect_code
    formula = 'def experiment(papers):\n    n = 10\n    return {"total": n * (n+1) * (2*n+1) // 6}'
    assert check(formula, ["total"], False)
    for body in ('answer = 385\n    return {"total": answer}',
                 'answer = len(papers)\n    answer = 385\n    return {"total": answer}',
                 'if papers:\n        return {"total": 385}\n    return {"total": len(papers)}'):
        with pytest.raises(ValueError):
            check("def experiment(papers):\n    " + body, ["total"], False)



def test_synthetic_helper_and_measured_difference():
    plan = {"kind": "synthetic", "metrics": [{"key": "total"}]}
    experiment = {"code": """def cumulative(n):
    total = 0
    for k in range(1, n + 1):
        total += k
    return total

def experiment(papers):
    return {"total": cumulative(10)}"""}
    replica = {"code": """def experiment(papers):
    n = 10
    return {"total": n * (n+1) / 2}"""}
    check = study.evidence.compare(plan, records(), experiment, replica)
    assert check["passed"] and check["values"]["experiment"]["total"] == 55
    replica["code"] = replica["code"].replace("n = 10", "n = 11")
    assert not study.evidence.compare(plan, records(), experiment, replica)["passed"]
    with pytest.raises(ValueError):
        study.evidence.inspect_code('def experiment(papers):\n    return {"total": sum([55])}', ["total"], False)


def test_app_flags_and_cli_errors(tmp_path):
    # Start saves only a local checkpoint. An empty PATH rules out any model executable.
    project = tmp_path / "새 연구"
    python = [sys.executable, "-E", "-s", "-S", "-B", "-X", "utf8"]
    commands = [
        ["research.py", "init", str(project), "--question", "검산할 질문"],
        ["scholar.py", "start", str(project), *ALLOW],
        ["scholar.py", "verify", str(project)],
        ["scholar.py", "step", str(project)],
        ["scholar.py", "verify", str(project), "--allow-codex"],
    ]
    for i, (script, *args) in enumerate(commands):
        result = subprocess.run([*python, str(SCRIPTS / script), *args], cwd=SCRIPTS.parent,
                                env={**os.environ, "PATH": ""}, capture_output=True, timeout=30)
        if i >= 3:
            assert result.returncode and not result.stdout and json.loads(result.stderr)["error"]
        else:
            assert not result.returncode and not result.stderr, result.stderr
            data = json.loads(result.stdout)
            if i:
                assert data["status"] == "running" and data["step_count"] == 0
                assert Path(data["file"]) == project / "scholar.json"
                assert data.get("verified") == (True if i == 2 else None)

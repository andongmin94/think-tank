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
V1_ALLOW = ["--allow-codex", "--allow-search"]
ALLOW = [*V1_ALLOW, "--allow-full-text"]
DATA = [*ALLOW, "--allow-data"]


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
    design = dict(kind="literature", missing_data="Exclude missing years.", hypothesis="Most records meet the cutoff.", alternative="At most half qualify.",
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
        "query": {"queries": ["temporal coverage literature indexing"],
                  "origins": ["original bibliometric coverage"], "dataset_queries": []},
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
        assert "unpreviewed-cell" not in prompt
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

    def read(queries, origins):
        assert origins == answers["query"]["origins"]
        review = {"body_mode": "complete", "texts": [], "links": [], "candidates": [], "notes": [], "examined": 3}
        return search(queries), {**review, "sha256": study.digest(review)}

    monkeypatch.setattr(study.model, "ask", ask)
    monkeypatch.setattr(study.sources, "search", search)
    monkeypatch.setattr(study.reading, "search", read)
    monkeypatch.setattr(study.data, "search", blocked)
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
    assert start["schema_version"] == 2 and start["review_sources"] == {} and start["dataset"] is None
    assert set(start["code_sha256"]) == set(study.SCRIPTS + study.DEEP_SCRIPTS)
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
    monkeypatch.setattr(study.reading, "search", blocked)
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
    consent = cli("start", *V1_ALLOW, fail=True)
    assert "--allow-full-text" in consent and "280,000" in consent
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

    def fail_search(queries, origins):
        raise ValueError("index unavailable")

    monkeypatch.setattr(study.reading, "search", fail_search)
    state = cli("run")
    assert state["status"] == "inconclusive" and "index unavailable" in state["conclusion"]
    assert cli("verify")["search_requests"] == 1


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


def v1_project(project, answers):
    manifest = {name: study.digest_file(SCRIPTS / name) for name in study.SCRIPTS}
    manifest.update({
        "scholar.py": "a25b454b7aa47e797991da1f93c76169460be1f9a8e34cb40c49e560452c9fb3",
        "_scholar_model.py": "73793abf9655ebfefe6b9c09efc286c8126f545ad30a182f8b10c9376ca19ee2",
        "_scholar_runtime.py": "63120981349b5e221850594a9c58db29ed0d1f020af3f4e076e6e52dde9ee064",
        "_scholar_evidence.py": "4dad3c805d84bd31713270e5152844730eeca2029de684ec0e90e85eb69017a8",
    })
    answers["query"] = {"queries": answers["query"]["queries"]}
    del answers["design"]["missing_data"]
    question = json.loads((project / "research.json").read_bytes())["question"]
    state = study.initial(question, version=1, legacy=manifest)
    state.update(started_at="2026-01-01T00:00:00+00:00", python="3.11", platform="win32")
    study.save(project, state, new=True)


def test_legacy_resume_replay_and_exact_revision(offline, monkeypatch):
    project, answers, calls, cli = offline
    v1_project(project, answers)
    cli("run", *ALLOW, fail=True)
    assert not calls
    cli("step", *V1_ALLOW)
    assert cli("verify")["schema_version"] == 1
    state = cli("run", *V1_ALLOW)
    assert state["status"] == "completed" and "review_sources" not in state
    assert "Only the indicated metadata and abstracts" in (project / "scholar/paper.md").read_text(encoding="utf-8")
    monkeypatch.setattr(study.model, "ask", blocked)
    cli("verify")
    state["code_sha256"]["scholar.py"] = "a" * 64
    del state["state_sha256"]
    study.checkpoint(project, state)
    assert "6d0d153" in cli("verify", fail=True)


def test_legacy_search_budget(offline, monkeypatch):
    project, answers, calls, cli = offline
    v1_project(project, answers)

    def fail(queries):
        raise ValueError("index unavailable")

    monkeypatch.setattr(study.sources, "search", fail)
    for _ in range(2):
        cli("run", *V1_ALLOW, fail=True)
    assert cli("run", *V1_ALLOW)["status"] == "budget_exhausted"
    assert cli("verify")["search_requests"] == 2


def test_dataset_needs_opt_in_and_cannot_be_substituted(offline):
    project, answers, calls, cli = offline
    answers["query"]["dataset_queries"] = ["public observations"]
    result = cli("run")
    assert result["status"] == "inconclusive" and calls == ["query"]
    assert result["dataset"] is None and cli("verify")["search_requests"] == 0


def test_dataset_unavailable(offline, monkeypatch):
    project, answers, calls, cli = offline
    answers["query"]["dataset_queries"] = ["public observations"]

    def unavailable(terms):
        assert terms == ["public observations"]
        raise ValueError("no compatible dataset")

    monkeypatch.setattr(study.data, "search", unavailable)
    start = cli("start", *DATA)
    assert start["allow_data"]
    cli("run", *ALLOW, fail=True)
    cli("step", *V1_ALLOW, fail=True)
    assert not calls
    final = cli("run", *DATA)
    assert final["status"] == "inconclusive" and "no compatible dataset" in final["conclusion"]
    assert calls == ["query", "search"] and cli("verify")["search_requests"] == 2


def test_dataset_interpreter_inputs_and_metric_dependence():
    program = 'def experiment(papers, rows):\n    rows[0]["x"] = 3\n    return {"sum": sum(r["x"] for r in rows)}'
    rows = [{"x": 1}, {"x": 2}]
    assert study.runtime.run(program, [], rows) == {"sum": 5}
    assert rows == [{"x": 1}, {"x": 2}]
    for invalid in ([], rows * 2501, [{"x": 1}, {"y": 2}], [{"x": {}}], [{"x": float("nan")}],
                    [{"x": True}], [{str(i): i for i in range(51)}]):
        with pytest.raises(ValueError):
            study.runtime.run(program, [], invalid)
    with pytest.raises(ValueError):
        study.runtime.run(program, [])
    with pytest.raises(ValueError):
        study.runtime.run("def experiment(papers): return {'n': len(papers)}", [], rows)
    plan = {"kind": "dataset", "metrics": [{"key": "sum"}]}
    baseline = {"code": 'def experiment(papers, rows):\n    return {"sum": sum(r["x"] for r in rows)}'}
    fake = {"code": 'def experiment(papers, rows):\n    return {"sum": 3 + 0 * len(rows)}'}
    attempt = study.evidence.compare(plan, records(), baseline, fake, {"rows": rows})
    assert not attempt["passed"] and "의존성" in attempt["errors"]["replicate"]
    large = [{str(i): j for i in range(50)} for j in range(5000)]
    assert study.runtime.run('def experiment(papers, rows): return {"sum": sum(r["0"] for r in rows)}',
                             [], large) == {"sum": sum(range(5000))}


def public_table(answers, monkeypatch):
    # Offline CSV fixture. Its second row is intentionally outside the model preview.
    csv = b"count,label\n2,a\n18,unpreviewed-cell\n?,b\n4,c\n6,d\n10,e\n"
    info = dict(provider="Zenodo", id=101, title="Test counts", authors=["Example Author"],
                license="CC BY 4.0", description="Example measurements", matched_query="test counts",
                url="https://zenodo.org/records/101", doi="10.5281/zenodo.101", filename="fixture.csv",
                download_url="https://zenodo.org/api/records/101/files/fixture.csv/content", variables=[])
    table = study.data._table(info, csv)
    answers["query"]["dataset_queries"] = ["test counts"]

    def acquire(queries):
        assert queries == ["test counts"]
        return table

    monkeypatch.setattr(study.data, "search", acquire)
    return table


def test_entire_dataset_is_computed_but_only_sample_is_shared(offline, monkeypatch):
    project, answers, calls, cli = offline
    table = public_table(answers, monkeypatch)
    question = project / "research.json"
    content = json.loads(question.read_bytes())
    content["question"] = "What is the average observed count in Test counts?"
    question.write_text(json.dumps(content), encoding="utf-8")
    design = answers["design"]
    design.update(kind="dataset", method="Average recorded counts after removing missing values.",
                  hypothesis="The observed mean exceeds zero.", alternative="The mean is nonpositive.",
                  decision_rule="Compare the mean with zero.", missing_data="Exclude missing counts.",
                  metrics=[dict(key="count", label="Mean", unit="items")])
    answers["experiment"] = dict(approach="Sum present values", code="""def experiment(papers, rows):
    values = [r["count"] for r in rows if r["count"] is not None]
    return {"count": sum(values) / len(values)}""")
    answers["replicate"] = dict(approach="Online mean", code="""def experiment(papers, rows):
    n = 0
    mean = 0
    for row in rows:
        x = row["count"]
        if x is not None:
            n += 1
            mean += (x - mean) / n
    return {"count": mean}""")
    for key in ("draft", "revise"):
        answers[key].update(title="Average observed count", methods=design["method"],
                            results="Observed mean {{count}}.", conclusion="The average was positive.")
    cli("start", *DATA)
    for step in range(3):
        current = cli("step", *DATA)
        assert len(current["steps"]) == step + 1
    assert current["dataset"] == table
    assert current["search_requests"] == 2 and current["next"] == "design"
    preview = study.context(current)["dataset"]
    assert "rows" not in preview and len(preview["sample_rows"]) == 3
    monkeypatch.setattr(study.data, "search", blocked)
    final = cli("run", *DATA)
    assert final["status"] == "completed" and final["codex_requests"] == 7
    folder = project / "scholar"
    results = json.loads((folder / "results.json").read_bytes())
    assert results["attempts"][0]["values"]["experiment"]["count"] == 8
    assert results["dataset_sha256"] == table["sha256"] and results["download_sha256"] == table["download_sha256"]
    paper = (folder / "paper.md").read_text(encoding="utf-8")
    for field in ("title", "doi", "url", "download_url", "license", "sha256", "download_sha256"):
        assert table[field] in paper
    assert "Exclude missing counts." in paper and "Example Author" in paper and "[D1]" in paper
    assert "@misc{D1," in (folder / "references.bib").read_text(encoding="utf-8")
    assert set(f.name for f in folder.iterdir()) == set(study.ARTIFACTS)
    cli("verify")
    del final["state_sha256"]
    final["dataset"]["rows"][1]["count"] = 19
    study.checkpoint(project, final)
    cli("verify", fail=True)


def test_data_mismatch_stops_before_execution(offline, monkeypatch):
    project, answers, calls, cli = offline
    public_table(answers, monkeypatch)
    answers["design"]["kind"] = "synthetic"
    state = cli("run", *DATA)
    assert state["status"] == "inconclusive" and "experiment" not in calls
    assert not (project / "scholar/paper.md").exists()
    cli("verify")


def full_text_fixture(monkeypatch, *, long=False, legacy=False):
    rows = records()
    for i, row in enumerate(rows[:2], 1):
        del row["sha256"]
        doi = f"10.1000/fixture{i}"
        row.update(doi=doi, url=f"https://doi.org/{doi}")
        row["sha256"] = study.digest(row)
    xml = """<article><front><article-meta>
    <article-id pub-id-type="doi">10.1000/fixture2</article-id>
    <article-id pub-id-type="pmcid">PMC101</article-id>
    <article-id pub-id-type="pmcid-ver">PMC101.1</article-id>
    <permissions><license>https://creativecommons.org/licenses/by/4.0/</license></permissions>
    </article-meta></front><body>
    <sec><title>Introduction</title><p>Coverage depends on the index.</p></sec>
    <sec><title>Sampling</title><p>We examined temporal coverage in a sample.</p>
    <p>{body}</p><p>Hidden final passage.</p></sec>
    </body><back><ref-list><ref><pub-id pub-id-type="doi">10.1000/fixture1</pub-id></ref></ref-list></back>
    </article>""".format(body="Example text. " * (6500 if long else 40))
    monkeypatch.setattr(study.reading.public, "get", lambda *a, **kw: xml.encode())
    text = study.reading._read_pmc("PMC101", rows[1]["doi"])
    text["source_id"] = "S2"
    text["sha256"] = study.digest(text)
    review = {"texts": [text], "examined": 3, "notes": ["Example search."],
              "candidates": [{"source_id": "S1", "reason": "Earlier referenced work."}],
              "links": [{"citing": "S2", "cited": "S1", "via": "PMC JATS"}]}
    if not legacy:
        review["body_mode"] = "complete"
    review["sha256"] = study.digest(review)
    study.reading.validate(rows, review)
    monkeypatch.setattr(study.reading, "search", lambda queries, origins: (rows, review))
    return rows, review


def test_body_quote_trace_and_offline_verification(offline, monkeypatch):
    project, answers, calls, cli = offline
    rows, review = full_text_fixture(monkeypatch)
    answers["design"]["evidence"][0]["field"] = "full_text"
    state = cli("run")
    assert state["status"] == "completed" and state["review_sources"] == review
    paper = (project / "scholar/paper.md").read_text(encoding="utf-8")
    bibliography = (project / "scholar/references.bib").read_text(encoding="utf-8")
    for token in ("section 2, Sampling, character 13", "CC BY 4.0", "Candidate original [S1]",
                  "[S2] cites [S1]", "Complete JATS body", "original bibliometric coverage"):
        assert token in paper
    assert "@misc{S1," in bibliography and "@misc{S2," in bibliography and "S3," not in bibliography
    monkeypatch.setattr(study.reading, "search", blocked)
    monkeypatch.setattr(study.reading.public, "get", blocked)
    monkeypatch.setattr(study.model, "ask", blocked)
    cli("verify")
    del state["state_sha256"]
    state["review_sources"]["texts"][0]["sections"][1]["text"] = "changed"
    study.checkpoint(project, state)
    cli("verify", fail=True)


def test_unseen_text_and_wrong_citation_cannot_support_a_claim(offline, monkeypatch):
    _, answers, _, _ = offline
    rows, review = full_text_fixture(monkeypatch, long=True, legacy=True)
    assert "Hidden final passage" not in json.dumps(study.reading.context(review))
    answers["design"]["evidence"][0].update(field="full_text", quote="Hidden final passage.")
    assert study.evidence.check_design(answers["design"], rows, review)
    review["links"][0]["cited"] = "S3"
    del review["sha256"]
    review["sha256"] = study.digest(review)
    with pytest.raises(ValueError):
        study.reading.validate(rows, review)


def test_complete_body_in_design_and_review_and_only_passages_in_writing(offline, monkeypatch):
    project, answers, calls, cli = offline
    _, review = full_text_fixture(monkeypatch, long=True)
    evidence = answers["design"]["evidence"]
    evidence[0].update(field="full_text", quote="Hidden final passage.")
    original = study.model.ask
    received = {}

    def capture(stage, context, folder):
        if "review_sources" in context:
            received[stage] = context["review_sources"]["texts"][0]["sections"]
        return original(stage, context, folder)

    monkeypatch.setattr(study.model, "ask", capture)
    assert cli("run")["status"] == "completed"
    entire = review["texts"][0]["sections"]
    assert sum(len(section["text"]) for section in entire) > 70_000
    assert received["design"] == received["review"] == entire
    assert received["draft"] == received["revise"]
    assert len(received["draft"]) == 1
    selection = received["draft"][0]["text"]
    assert selection.endswith("Hidden final passage.") and "Example text" in selection
    assert "We examined temporal coverage" not in selection
    assert set(received) == {"design", "draft", "review", "revise"}
    cli("verify")


def test_previous_excerpt_manifest_is_completed_verify_only(offline, monkeypatch):
    project, answers, calls, cli = offline
    rows, review = full_text_fixture(monkeypatch, long=True, legacy=True)
    answers["design"]["evidence"][0]["field"] = "full_text"
    question = json.loads((project / "research.json").read_bytes())["question"]
    state = study.initial(question)
    state.update(started_at="2026-01-01T00:00:00+00:00", python="3.11", platform="win32",
                 codex_requests=7, search_requests=1)
    state["code_sha256"].update({
        "scholar.py": "353e36ed846b851c321c40fb70390e0bb084f3522a32641259cc972d40a8edaa",
        "_scholar_model.py": "543d5a9b29adb8920ca4978d06e587a5e456c436e878b072a16e4cbdd57cc6eb",
        "_scholar_reading.py": "9c6fceaac1bd23d7f9b6d53dbec6d89393dc609edfba8234f518953e25185146",
    })
    assert study.digest(state["code_sha256"]) == study.EXCERPT_MANIFEST
    monkeypatch.setattr(study.model, "ask", blocked)
    monkeypatch.setattr(study.reading, "search", blocked)
    monkeypatch.setattr(study.reading.public, "get", blocked)
    for stage in ("query", "search", "design", "experiment", "replicate", "check", "draft", "review", "revise"):
        if stage == "search":
            state.update(sources=rows, review_sources=review)
        study.advance(state, answers.get(stage))
    study.save(project, state, new=True)
    paper = project / "scholar/paper.md"
    assert "Section excerpts only" in paper.read_text(encoding="utf-8")
    before = {p: p.read_bytes() for p in [project / study.STATE, *(project / "scholar").iterdir()]}
    assert cli("verify")["status"] == "completed" and not calls
    for action in ("run", "step"):
        assert "code_sha256" in cli(action, *ALLOW, fail=True)
    assert all(p.read_bytes() == value for p, value in before.items())

    for change in ({"status": "running"}, {"status": "inconclusive"},
                   {"review_sources": {**review, "body_mode": "complete"}},
                   {"code_sha256": {**state["code_sha256"], "scholar.py": "f" * 64}}):
        study.checkpoint(project, {**state, **change})
        assert "code_sha256" in cli("verify", fail=True)
    study.checkpoint(project, {**state, "conclusion": "Fabricated result"})
    assert "재검산" in cli("verify", fail=True)
    study.checkpoint(project, state)
    paper.write_bytes(before[paper] + b"changed")
    assert "paper.md" in cli("verify", fail=True)

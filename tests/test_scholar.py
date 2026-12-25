"""End-to-end scholarship with offline model/index doubles and the real restricted interpreter."""

import hashlib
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
V2_DEPENDENCIES = {
    "_scholar_sources.py": "fb4ec6e8d9c9c180d9cf830a2d8549fd11526b19339f82f3d4af479c08ff9d12",
    "_scholar_runtime.py": "340ca165f308e3f5e654915b98ff406427a6c3538fd1c62cc1483fa88101bcf6",
    "_scholar_evidence.py": "1bec45faf6f22ada050085bbb5562fa74cf5909e09a0e0ab6b3406c462a6ef2a",
    "_scholar_data.py": "1ac33d568603cca3664a0813221323d7b6af55e84f69315f4ac638a8353f541e",
}


def pin_pre_agent(hashes):
    # Exact hashes before local CLI setup (7963787), independent of current source files.
    if "_scholar_large.py" in hashes:
        hashes["_scholar_large.py"] = study.PRE_MATRIX_SQL
    if "_scholar_public.py" in hashes:
        hashes.update(study.PRE_FOCUS_FILES)
    hashes.pop("_agent_cli.py", None)
    hashes.pop(study.MATH_SCRIPT, None)
    hashes.update({
        "_scholar_evidence.py": "462dbc488c3f15a7ea37cf453cc4908f8d9dff398f885b69396879cf2e63c8ec",
        "autoresearch.py": "3dc14e4eb2cef0371947210c97d1a49d8fedfdd745c8f1b8cf98ffd212192bf7",
        "_codex_study.py": "1f74ccb45e7903581ab4481592fdb6f01e213e6cdcb3c51d60f1ee05f3b0cd87",
        "scholar.py": "1eb1eddbeb04ce0046d3be553d964a641ee908eda8172fac2266768f4dac7a3b",
        "_scholar_model.py": "d54c808c831d1ec5e5f6adc0619c2eed58e115ee7cad3bf5c3bd0623c8f45094",
    })


def pin_pre_claude(state):
    """Restore the files of 362bbc3, the last version that could only ask Codex."""
    hashes = state["code_sha256"]
    hashes.update(study.PRE_FOCUS_FILES)
    if "_scholar_large.py" in hashes:
        hashes["_scholar_large.py"] = study.PRE_MATRIX_SQL
    hashes.update({
        "scholar.py": "d3e1ebc4685b587d1dfd5327b78f2c2c19b51380ad6873079e6226d30c6052ff",
        "_scholar_math.py": "ea834180d13bd3941ee527b4846f4e29c56198d3d16fb9d2d6c18951b5ae384b",
        "_scholar_evidence.py": "0ae20eeb1ea0a8628f63553819bd2e5e1208d4bbfbb1e6291b167c48ed823380",
        "_scholar_model.py": "f00ea5557d155e0d97b303d4b73282c4a71f2b6346d7b322df8eee726342146b",
        "autoresearch.py": "bc72ccf2b28d2bd5c68e2a49c5f39b29abfd2812e4cc094cae56913e7090006c",
        "_codex_study.py": "fc582181e9a634e9860f8ce197e6b2b2064d230cf783e9da6c48a9bb3f56fbfc",
        "_agent_cli.py": "20315bcb1ab52912ada44aa1f2c6c6a50dc324ddbe0fcab5d4a12dc5be319399",
    })
    assert study.digest(hashes) in study.PRE_CLAUDE_MANIFESTS


def pin_pre_math(state):
    """Restore the files of 5d7540e, the last version with one block per section."""
    pin_pre_claude(state)
    hashes = state["code_sha256"]
    del hashes[study.MATH_SCRIPT]
    hashes.update({
        "scholar.py": "9274b09a7af1e9a22ca87e2d1b9ca71a82a1bed44870c111954566eed8249cd7",
        "_scholar_evidence.py": "462dbc488c3f15a7ea37cf453cc4908f8d9dff398f885b69396879cf2e63c8ec",
        "_scholar_model.py": "ba6b486234727a6bb47e8151904cf1911d07b63d6e72c9bc62d2270eb5a8e39e",
    })
    assert study.digest(hashes) in study.PRE_MATH_MANIFESTS


def pin_pre_patch(state):
    hashes = state["code_sha256"]
    pin_pre_agent(hashes)
    for name, value in {
        "scholar.py": "b19bca62544ccd73fd9d8e535b3ff8ffc554bd9f77e18598700bcf5b5e428c6d",
        "_scholar_python.py": "a0ec2dc7bc53972a646848e7b1a9656eb09a13a4c8dc8bdb42cfa115c6b714a8",
        "_scholar_sandbox.py": "1c098645d655f79cf8a3e4e6e67597ad9efb9456e612947f36b532ec979e6c71",
        "_scholar_ddp.py": "67a6ba95830e468790f9608961916a15bec77341155866efbf91809444d95515",
    }.items():
        if name in hashes:
            hashes[name] = value
    assert study.digest(hashes) == study.PRE_PATCH_MANIFESTS[len(hashes)]


def pin_pre_315(state):
    hashes = state["code_sha256"]
    pin_pre_agent(hashes)
    state.pop("experiment_python", None)
    hashes["scholar.py"] = "3da7b485f32af03a75ac259f4656c06be0e929249f483ecdecc0780b2d9325d7"
    if "python_experiment" in state:
        hashes.update({
            "_scholar_python.py": "5fcdcb60fe27a3012d110a63fde5796b439ffdff373d901d9652ad7108f76598",
            "_scholar_sandbox.py": "8688fa3a99ed0c21b2b240fd7511964e3618416933cba1a7fdedec2bfd0a7071",
        })
    if "ddp_config" in state:
        hashes.update({
            "_scholar_ddp.py": "4175fd66aaa67a75285b094bc56a5f737368640d45fb25a9760b7fd225c640c4",
            "ddp_train.py": "00e5dddfb7196753ba5d28ac65b4123a2d14ecaf7646a7fe2bd321b3037c0bb3",
        })
    assert study.digest(hashes) == study.PRE_315_MANIFESTS[len(hashes)]


def pin_pre_workload(state):
    """Restore only the files changed since the 7a49b24 release."""
    pin_pre_315(state)
    hashes = state["code_sha256"]
    hashes.update({
        "scholar.py": "9a5dc2f274bf4f0f1c0960b0ec11cd079318393b7b71509a4cdc6baa3a6bcbd8",
        "_scholar_evidence.py": "2339c92907bf1513c815e35db63110232d0596121e0cb230842c58438b914c28",
        "_scholar_model.py": "2671b584fafafb1edb0b2e8da5204495e8335ab6810df1668a80fef3ccef6e97",
    })
    if "ddp_config" in state:
        hashes.update({
            "_scholar_ddp.py": "d02309339c7d8b5f5f1b1e813d94b1d6bdd8168c164b4c1a739d4f9628b26d0a",
            "ddp_train.py": "8875c0abcbec308af8ccd964224344a470e1a4f31811e69b619182913a19d236",
        })
        for name in study.DDP_WORKLOADS:
            del hashes[name]
    assert study.digest(hashes) == study.PRE_WORKLOAD_MANIFESTS[len(hashes)]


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
        assert summary.get("training_budget") == state.get("training_budget")
        assert summary.get("ddp_config") == state.get("ddp_config")
        return state

    return project, answers, calls, cli


def test_focus_change_preserves_saved_search_and_refuses_mixed_versions(offline):
    project, _, calls, cli = offline
    state = cli("run")
    del state["state_sha256"]
    state["code_sha256"]["scholar.py"] = study.PRE_FOCUS
    state["code_sha256"]["_scholar_model.py"] = study.PRE_CLASSIFY_MODEL
    state["code_sha256"].update(study.PRE_FOCUS_FILES)
    study.checkpoint(project, state)
    calls.clear()
    assert cli("verify")["code_sha256"] == state["code_sha256"]
    state["code_sha256"]["_scholar_reading.py"] = study.digest_file(SCRIPTS / "_scholar_reading.py")
    study.checkpoint(project, state)
    assert "code_sha256" in cli("verify", fail=True)
    assert not calls


def test_original_title_keeps_the_full_answer_but_searches_whole_words(offline, monkeypatch):
    project, answers, calls, cli = offline
    title = "precision recall " * 6 + "binary classifiers in rare events"
    assert 120 < len(title) <= 240
    prefix = title[:121].rpartition(" ")[0]
    answers["query"]["origins"] = [title]
    read = study.reading.search

    def search(queries, origins):
        assert origins == [prefix] and len(prefix) <= 120
        return read(queries, [title])

    monkeypatch.setattr(study.reading, "search", search)
    start = cli("start")
    del start["state_sha256"]
    start["code_sha256"].update(study.PRE_FOCUS_FILES)
    start["code_sha256"]["scholar.py"] = study.PRE_LONG_TITLE
    start["code_sha256"]["_scholar_model.py"] = study.PRE_CLASSIFY_MODEL
    start["codex_requests"] = 3
    study.checkpoint(project, start)
    final = cli("run")
    assert final["status"] == "completed" and final["codex_requests"] == 3 + len(calls) - 1
    assert final["code_sha256"]["scholar.py"] == study.digest_file(SCRIPTS / "scholar.py")
    assert all(final["code_sha256"][f] == study.digest_file(SCRIPTS / f) for f in study.PRE_FOCUS_FILES)
    assert final["steps"][0]["response"]["origins"] == [title]
    assert prefix in final["steps"][0]["summary"] and title not in final["steps"][0]["summary"]
    assert cli("verify") == final


@pytest.mark.parametrize("suffix", ["@site", ":443", "www.example.org", "/path", "12345678", "\nline", "x"*130])
def test_original_title_checks_the_whole_input_before_shortening(suffix):
    with pytest.raises(ValueError):
        study.origin_terms(["terms " * 22 + suffix], "study question")


def test_original_title_search_boundary_and_private_question():
    text = "a" * 120
    assert study.origin_terms([text, text + " with results"], "other") == [text, text]
    with pytest.raises(ValueError):
        study.origin_terms([text + " with results"], text)
    with pytest.raises(ValueError):
        study.origin_terms([text + "x"], "other")


def test_complete_track_on_existing_project_and_offline_replay(offline, monkeypatch):
    project, answers, calls, cli = offline
    before = {p: p.read_bytes() for p in project.iterdir()}
    start = cli("start")
    assert start["schema_version"] == 2 and start["review_sources"] == {} and start["dataset"] is None
    assert set(start["code_sha256"]) == {*study.SCRIPTS, *study.DEEP_SCRIPTS, "_agent_cli.py", study.MATH_SCRIPT}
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
    monkeypatch.setattr(model, "_executable", lambda project: exe)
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
    monkeypatch.setattr(model, "_executable", lambda project: folder / "codex")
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
    # Start and verify must work without PATH tools or authorization for a model request.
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
    pin_pre_agent(manifest)
    manifest.update({
        "scholar.py": "a25b454b7aa47e797991da1f93c76169460be1f9a8e34cb40c49e560452c9fb3",
        "_scholar_model.py": "73793abf9655ebfefe6b9c09efc286c8126f545ad30a182f8b10c9376ca19ee2",
        "_scholar_runtime.py": "63120981349b5e221850594a9c58db29ed0d1f020af3f4e076e6e52dde9ee064",
        "_scholar_evidence.py": "4dad3c805d84bd31713270e5152844730eeca2029de684ec0e90e85eb69017a8",
        "_scholar_sources.py": V2_DEPENDENCIES["_scholar_sources.py"],
    })
    answers["query"] = {"queries": answers["query"]["queries"]}
    del answers["design"]["missing_data"]
    question = json.loads((project / "research.json").read_bytes())["question"]
    state = study.initial(question, version=1, legacy=manifest)
    state.update(started_at="2026-01-01T00:00:00+00:00", python="3.11", platform="win32")
    study.save(project, state, new=True)


def test_pre_agent_study_replays_only_unchanged_hashes(offline, monkeypatch):
    project, _, calls, cli = offline
    state = cli("start")
    state.pop("state_sha256")
    hashes = state["code_sha256"]
    assert hashes["_agent_cli.py"] == study.digest_file(SCRIPTS / "_agent_cli.py")
    pin_pre_agent(hashes)
    study.checkpoint(project, state)
    assert cli("verify")["code_sha256"] == hashes and not calls
    assert cli("run")["status"] == "completed"
    monkeypatch.setattr(study.model, "ask", blocked)
    assert cli("verify")["code_sha256"] == hashes
    hashes["_codex_study.py"] = "b" * 64
    study.checkpoint(project, state)
    assert "code_sha256" in cli("verify", fail=True)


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


@pytest.mark.parametrize("reader", [
    "e4de1e089c6db13261c50326e064403c95c4394ec962c60f3ef44043ff89f4da",
    "ffba8ba555ffea4ad9ce74e16147a501100cf58faef9e018db104c9a6a85240b",
])
def test_prior_complete_body_v2_resume_and_replay(offline, reader):
    project, answers, calls, cli = offline
    state = cli("start")
    del state["state_sha256"]
    pin_pre_agent(state["code_sha256"])
    state["code_sha256"].update({
        **V2_DEPENDENCIES,
        "scholar.py": "244dd98742da9ab06ecc1f9976627603037a912136c63da57792ef15bb104fd8",
        "_scholar_model.py": "0e09e9cdcc78e707c406f6e9f3a82ff0f243cb12222c637bed91a7e07c880eaf",
        "_scholar_reading.py": reader,
    })
    assert study.digest(state["code_sha256"]) in study.V2_MANIFESTS
    study.checkpoint(project, state)
    assert cli("step")["schema_version"] == 2
    assert cli("run")["status"] == "completed"
    assert cli("verify")["code_sha256"] == state["code_sha256"]


def test_previous_excerpt_manifest_is_completed_verify_only(offline, monkeypatch):
    project, answers, calls, cli = offline
    rows, review = full_text_fixture(monkeypatch, long=True, legacy=True)
    answers["design"]["evidence"][0]["field"] = "full_text"
    question = json.loads((project / "research.json").read_bytes())["question"]
    state = study.initial(question)
    state.update(started_at="2026-01-01T00:00:00+00:00", python="3.11", platform="win32",
                 codex_requests=7, search_requests=1)
    pin_pre_agent(state["code_sha256"])
    state["code_sha256"].update({
        "scholar.py": "353e36ed846b851c321c40fb70390e0bb084f3522a32641259cc972d40a8edaa",
        "_scholar_model.py": "543d5a9b29adb8920ca4978d06e587a5e456c436e878b072a16e4cbdd57cc6eb",
        "_scholar_reading.py": "9c6fceaac1bd23d7f9b6d53dbec6d89393dc609edfba8234f518953e25185146",
        **V2_DEPENDENCIES,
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


def batched_study(offline, monkeypatch, count, *, length=700):
    project, answers, calls, cli = offline
    records_out, texts, items, related = [], [], [], []
    for i in range(1, count + 1):
        ref, doi, pmcid = f"S{i}", f"10.1000/batch{i}", f"PMC{1000+i}"
        row = {**records()[0], "id": ref, "doi": doi, "url": "https://doi.org/" + doi,
               "title": f"Annual catalog coverage witness {i}", "year": 2022 if i % 2 else 2018}
        del row["sha256"]
        records_out.append({**row, "sha256": study.digest(row)})
        quote = f"Annual coverage for catalog number {i} was evaluated."
        text = dict(source_id=ref, doi=doi, pmcid=pmcid, license="CC BY 4.0", format="JATS XML",
                    url=study.reading._document(pmcid), download_sha256="b"*64,
                    retrieved_at=row["retrieved_at"], references=[],
                    sections=[{"heading": "Sampling", "text": "Batch-only " + "a"*length + " " + quote}])
        texts.append({**text, "sha256": study.digest(text)})
        items.append(dict(source_id=ref, field="full_text", quote=quote, relevance="Coverage by year."))
        related.append(dict(source_id=ref, discussion="The study examined annual coverage."))
    review = dict(texts=texts, links=[], candidates=[], examined=count, notes=[], body_mode="batched")
    review["sha256"] = study.digest(review)

    def search(queries, origins, *, paper_limit):
        assert paper_limit == count
        calls.append("search")
        return records_out, review

    def read(context):
        assert len(context["texts"]) <= 5
        assert sum(len(s["text"]) for t in context["texts"] for s in t["sections"]) <= 280_000
        return {"notes": [dict(source_id=t["source_id"], summary="Reports annual coverage.",
                               quote="Annual " + t["sections"][0]["text"].split(" Annual ")[-1])
                          for t in context["texts"]]}

    answers["read"] = read
    answers["design"]["evidence"] = items
    for key in ("draft", "revise"):
        answers[key]["related_work"] = related
    monkeypatch.setattr(study.reading, "search", search)
    return project, answers, calls, cli


def test_fifty_bodies_stop_resume_and_synthesize_all(offline, monkeypatch):
    project, answers, calls, cli = batched_study(offline, monkeypatch, 50)
    original = study.model.ask

    def capture(stage, context, folder):
        if stage != "read":
            assert "Batch-only" not in json.dumps(context)
        if stage in ("design", "draft", "review", "revise"):
            assert len(context["review_sources"]["reading_notes"]) == 50
        return original(stage, context, folder)

    monkeypatch.setattr(study.model, "ask", capture)
    state = cli("start", *ALLOW, "--paper-limit", "50")
    assert state["schema_version"] == 3 and state["paper_limit"] == 50 and state["max_requests"] == 60
    assert "_scholar_large.py" in state["code_sha256"]
    cli("step", *ALLOW, "--paper-limit", "49", fail=True)
    cli("step", *V1_ALLOW, fail=True)
    assert not calls
    for _ in range(3):
        state = cli("step")
    assert state["next"] == "read" and len(study.read_notes(state)) == 5
    assert cli("verify")["steps"] == state["steps"]
    final = cli("run")
    notes = study.read_notes(final)
    assert final["status"] == "completed" and final["codex_requests"] == 17
    assert calls.count("read") == 10 and calls.count("search") == 1
    assert [n["source_id"] for n in notes] == [f"S{i}" for i in range(1, 51)]
    assert all(n["section"] == 1 and n["offset"] == 713 for n in notes)
    assert "[S50]" in (project / "scholar/paper.md").read_text(encoding="utf-8")
    assert (project / "scholar/references.bib").read_text(encoding="utf-8").count("@misc{") == 50
    assert study.latest(final, "check")["values"]["experiment"]["count"] == 25
    monkeypatch.setattr(study.model, "ask", blocked)
    monkeypatch.setattr(study.reading, "search", blocked)
    cli("verify")
    del final["state_sha256"]
    notes[-1]["offset"] = 1
    study.checkpoint(project, final)
    assert "재계산" in cli("verify", fail=True)


@pytest.mark.parametrize("problem", ["source", "invented", "empty", "omitted", "unread"])
def test_batch_cannot_use_unverified_passages(offline, monkeypatch, problem):
    project, answers, calls, cli = batched_study(offline, monkeypatch, 2)
    original = answers["read"]

    def read(context):
        result = original(context)
        notes = result["notes"]
        if problem == "source":
            notes.reverse()
        elif problem == "invented":
            notes[0]["quote"] = "not in a retained body"
        elif problem == "empty":
            for note in notes:
                note.update(quote="", summary="The source offers no relevant observation.")
        elif problem == "omitted":
            notes.pop()
        return result

    answers["read"] = read
    if problem == "unread":
        answers["design"]["evidence"][0]["quote"] = "a" * 24
    final = cli("run", *ALLOW, "--paper-limit", "2")
    assert final["status"] == "inconclusive" and "experiment" not in calls
    assert not (project / "scholar/paper.md").exists()
    cli("verify")


def test_one_unmatched_quote_keeps_the_other_papers_without_resending(offline, monkeypatch):
    project, answers, calls, cli = batched_study(offline, monkeypatch, 6)
    original = answers["read"]

    def read(context):
        response = original(context)
        if response["notes"][0]["source_id"] == "S1":
            response["notes"][1].update(quote="Absent quotation.", summary="Unsupported interpretation.")
        return response

    answers["read"] = read
    design = answers["design"]
    del design["evidence"][1]
    for stage in ("draft", "revise"):
        answers[stage]["related_work"] = [r for r in answers[stage]["related_work"] if r["source_id"] != "S2"]
    original_ask = study.model.ask

    def capture(stage, context, folder):
        if stage in ("design", "draft", "review", "revise"):
            notes = context["review_sources"]["reading_notes"]
            assert [n["source_id"] for n in notes] == ["S1", "S3", "S4", "S5", "S6"]
            assert "Absent quotation." not in json.dumps(context)
            assert "Unsupported interpretation." not in json.dumps(context)
        return original_ask(stage, context, folder)

    monkeypatch.setattr(study.model, "ask", capture)
    state = cli("run", *ALLOW, "--paper-limit", "6")
    assert state["status"] == "completed" and calls.count("read") == 2
    notes = study.read_notes(state)
    assert len(notes) == 6 and notes[1]["quote"] == "" and "불일치" in notes[1]["summary"]
    assert "Unsupported interpretation" not in json.dumps(state)
    assert all(n["quote"] and n["section"] == 1 for n in notes if n["source_id"] != "S2")
    assert "Absent quotation" not in (project / "scholar/paper.md").read_text(encoding="utf-8")
    monkeypatch.setattr(study.model, "ask", blocked)
    cli("verify")


def test_all_quotes_mismatched_stop_without_design(offline, monkeypatch):
    project, answers, calls, cli = batched_study(offline, monkeypatch, 3)
    answers["read"] = lambda context: {"notes": [
        {"source_id": t["source_id"], "summary": "Unsupported", "quote": "Invented evidence"}
        for t in context["texts"]]}
    state = cli("run", *ALLOW, "--paper-limit", "3")
    assert state["status"] == "inconclusive" and "design" not in calls
    assert all(not n["quote"] and "불일치" in n["summary"] for n in study.read_notes(state))
    cli("verify")


def test_large_collection_checkpoint_preserves_final_sections(offline, monkeypatch):
    project, answers, calls, cli = batched_study(offline, monkeypatch, 50, length=279900)
    cli("start", *ALLOW, "--paper-limit", "50")
    cli("step")
    state = cli("step")
    texts = state["review_sources"]["texts"]
    assert 13_990_000 < sum(len(s["text"]) for t in texts for s in t["sections"]) <= 14_000_000
    assert texts[-1]["sections"][0]["text"].endswith("number 50 was evaluated.")
    assert len(study.context(state)["texts"]) == 1
    assert (project / "scholar.json").stat().st_size < 15_000_000
    monkeypatch.setattr(study.model, "ask", blocked)
    cli("verify")


def test_v3_request_and_body_limits(offline, monkeypatch):
    project, answers, calls, cli = batched_study(offline, monkeypatch, 2, length=160_000)
    for invalid in ("0", "51", "-1"):
        cli("start", *ALLOW, "--paper-limit", invalid, fail=True)
    assert not calls and not (project / "scholar.json").exists()
    assert cli("run", *ALLOW, "--paper-limit", "2")["status"] == "completed"
    assert calls.count("read") == 2


def v3_csv(offline, monkeypatch, *, target_column=False):
    import _scholar_large as large

    project, answers, calls, cli = batched_study(offline, monkeypatch, 30)
    answers["query"]["dataset_queries"] = ["observed annual values"]
    answers["design"].update(kind="dataset", method="Measure the population and mean on all rows.",
                             metrics=[dict(key="n", label="Number", unit="rows"),
                                      dict(key="x", label="Average", unit="items")])
    answers["experiment"]["code"] = "SELECT COUNT(*) AS n, avg(a) AS x FROM observations"
    answers["replicate"]["code"] = "SELECT SUM(1) n, 1.0 * sum(a) / count(a) x FROM observations"
    for key in ("draft", "revise"):
        answers[key]["results"] = "Mean {{x}} from {{n}} observations."

    def catalog(queries, *, fetch):
        assert queries == answers["query"]["dataset_queries"]
        return fetch(dict(provider="Zenodo", id=101, title="Annual values", authors=["Example Author"],
                          license="CC BY 4.0", description="Offline data", matched_query=queries[0],
                          url="https://zenodo.org/records/101", doi="10.5281/zenodo.101", filename="fixture.csv",
                          download_url="https://zenodo.org/api/records/101/files/fixture.csv/content", variables=[]))

    def download(meta, target, *args):
        body = (("a,label\n" + "".join(f"{i},{i % 2}\n" for i in range(1, 10002))) if target_column else
                ("a\n" + "".join(f"{i}\n" for i in range(1, 10002)))).encode()
        target.write_bytes(body)
        return len(body), hashlib.sha256(body).hexdigest()

    monkeypatch.setattr(study.data, "search", catalog)
    monkeypatch.setattr(large, "_download", download)
    return project, answers, calls, cli


def test_v3_sql_uses_complete_csv_and_rechecks_original(offline, monkeypatch):
    import _scholar_large as large
    project, answers, calls, cli = v3_csv(offline, monkeypatch)
    original = study.model.ask

    def ask(stage, context, folder):
        if stage in ("design", "experiment", "replicate"):
            assert context["language"] == large.GUIDE
            assert len(context["dataset"]["sample_rows"]) == 3 and "rows" not in context["dataset"]
        return original(stage, context, folder)

    monkeypatch.setattr(study.model, "ask", ask)
    state = cli("run", *DATA, "--paper-limit", "30")
    assert state["status"] == "completed" and state["search_requests"] == 2
    assert state["dataset"]["row_count"] == 10001 and len(state["dataset"]["rows"]) == 5
    assert study.latest(state, "check")["values"]["replicate"] == {"n": 10001, "x": 5001.0}
    folder = project / "scholar"
    assert {p.name for p in folder.iterdir()} == {"dataset.csv", "experiment.sql", "replicate.sql",
                                                  "paper.md", "results.json", "references.bib"}
    assert "SQLite" in (folder / "paper.md").read_text(encoding="utf-8")
    monkeypatch.setattr(study.model, "ask", blocked)
    monkeypatch.setattr(large, "search", blocked)
    cli("verify")
    # Recheck the same offline table using the complete 48952f2 manifest.
    pre_python_checkpoint(project, state)
    cli("verify")
    csv = folder / "dataset.csv"
    csv.write_bytes(csv.read_bytes().replace(b"9999\n", b"8888\n"))
    assert "dataset.csv" in cli("verify", fail=True)


def test_v3_matrix_repair_stays_blind_and_keeps_grouped_strategy(offline, monkeypatch):
    project, answers, calls, cli = v3_csv(offline, monkeypatch, target_column=True)
    answers["design"]["method"] = "Use a binary confusion matrix. Measure the sample size and precision."
    answers["experiment"]["code"] = """SELECT count(*) n, avg(CASE WHEN a%3=0 THEN label END) x,
        sum(label*(a%3=0)) __tp1, sum((1-label)*(a%3=0)) __fp1,
        sum(label*(a%3!=0)) __fn1, sum((1-label)*(a%3!=0)) __tn1,
        0 __excluded, 0 __missing_a, 0 __invalid_a, 0 __missing_label, 0 __invalid_label FROM observations"""
    grouped = """WITH cells AS (SELECT label AS actual, a%3=0 AS pred, count(*) AS k
        FROM observations GROUP BY actual,pred)
        SELECT sum(k) n, 1.0*sum(k*actual*pred)/sum(k*pred) x,
        sum(k*actual*pred) __tp1, sum(k*(1-actual)*pred) __fp1,
        sum(k*actual*(1-pred)) __fn1, sum(k*(1-actual)*(1-pred)) __tn1,
        0 __excluded, 0 __missing_a, 0 __invalid_a, 0 __missing_label, 0 __invalid_label FROM cells"""
    gated = grouped.replace("sum(k) n", "CASE WHEN sum(k)=10001 THEN sum(k) END n")

    def reply(context):
        assert "Preserve this GROUP BY" in context["language"]
        assert "experiment" not in context and "comparison" not in context
        if calls.count("replicate") == 1:
            return {"approach": "Grouped with size gate", "code": gated}
        assert context["previous_implementation"]["code"] == gated
        assert "전체 행 수" in context["error"]
        return {"approach": "Grouped without size gate", "code": grouped}

    original = study.model.ask

    def ask(stage, context, folder):
        if stage == "replicate":
            calls.append(stage)
            return reply(context)
        if stage == "experiment":
            assert "without GROUP BY" in context["language"]
        if stage in ("draft", "review", "revise"):
            assert context["comparison"]["counts"]["replicate"]["__tp1"] == 1667
            assert all(context[role].keys() == {"code"} for role in ("experiment", "replicate"))
        return original(stage, context, folder)

    monkeypatch.setattr(study.model, "ask", ask)
    state = cli("run", *DATA, "--paper-limit", "30")
    assert state["status"] == "completed" and calls.count("replicate") == 2 and calls.count("experiment") == 1
    assert (project / "scholar" / "replicate.sql").read_text(encoding="utf-8") == grouped
    saved = json.loads((project / "scholar" / "results.json").read_bytes())["attempts"]
    assert not saved[0]["passed"] and saved[1]["passed"]
    assert saved[1]["counts"]["replicate"] == saved[1]["counts"]["experiment"]
    assert saved[1]["values"]["replicate"].keys() == {"n", "x"}
    monkeypatch.setattr(study.model, "ask", blocked)
    assert cli("verify") == state


def test_pre_matrix_replay_rejects_mixed_sql_versions(offline, monkeypatch):
    project, answers, calls, cli = v3_csv(offline, monkeypatch)
    flags = [*DATA, "--paper-limit", "30"]
    cli("start", *flags)
    state = cli("step", *flags)
    del state["state_sha256"]
    state["code_sha256"].update({"scholar.py": study.PRE_MATRIX, "_scholar_large.py": study.PRE_MATRIX_SQL})
    state["code_sha256"]["_scholar_model.py"] = study.PRE_CLASSIFY_MODEL
    study.checkpoint(project, state)
    answers["design"]["method"] = "Describe a binary confusion matrix and measure the mean."
    final = cli("run", *flags)
    assert final["status"] == "completed" and "counts" not in study.latest(final, "check")
    calls.clear()
    assert cli("verify") == final
    del final["state_sha256"]
    final["code_sha256"]["_scholar_large.py"] = study.digest_file(SCRIPTS / "_scholar_large.py")
    study.checkpoint(project, final)
    assert "code_sha256" in cli("verify", fail=True)
    assert not calls


def pre_python_checkpoint(project, state, *, older=False):
    del state["state_sha256"]
    pin_pre_agent(state["code_sha256"])
    state["code_sha256"].update({
        "scholar.py": "6312c958e9f473d7a360f9eb38285eee3b5d93a49c13ac594815d89c5a7b2a99",
        "_scholar_model.py": "e7eb88666520a872b62c8c64d8ade5b6bb89eef033f326ac68b10ef18df0c6d8",
        "_scholar_evidence.py": "8ebac3f3a462fc76f1547ceda107cb70ac675945945fc847c5419b44f2352462",
    })
    if older:
        state["code_sha256"]["_scholar_reading.py"] = "59d90a9394d933ec7de113ce2645407fd24d63367234aa120e48600903509582"
    assert study.digest(state["code_sha256"]) in study.NON_PYTHON_MANIFESTS[state["schema_version"]]
    study.checkpoint(project, state)


@pytest.mark.parametrize("version", [2, 3])
@pytest.mark.parametrize("older", [False, True])
def test_pre_python_resume_and_verify(offline, monkeypatch, version, older):
    project, answers, calls, cli = batched_study(offline, monkeypatch, 2) if version == 3 else offline
    flags = [*ALLOW, "--paper-limit", "2"] if version == 3 else ALLOW
    state = cli("start", *flags)
    assert "python_experiment" not in state and not set(study.PYTHON_SCRIPTS) & state["code_sha256"].keys()
    pre_python_checkpoint(project, state, older=older)
    assert "--python-experiment" in cli("step", *flags, "--python-experiment", "cpu", fail=True)
    assert not calls and cli("run", *flags)["status"] == "completed"
    assert cli("verify")["code_sha256"] == state["code_sha256"]
    state["code_sha256"]["_scholar_model.py"] = "a" * 64
    study.checkpoint(project, state)
    assert "code_sha256" in cli("verify", fail=True)


@pytest.fixture
def python_runner(monkeypatch):
    """Record dispatch and return synthetic runner outputs. Never execute a program or load weights."""
    events = []

    def compare(plan, records, primary, replica, dataset, project, device, *, verify=False, budget=None,
                python_version=None):
        events.append((device, verify) if budget is None else (device, verify, budget))
        assert records and (plan["kind"] == "dataset") == (dataset is not None)
        codes = {"experiment": primary["code"], "replicate": replica["code"]}
        errors = {"experiment": "private-local diagnostic"} if primary["code"] == "broken" else {}
        values = {"n": dataset["row_count"], "x": 5001.0} if dataset else {"count": 2}
        assert set(values) == {metric["key"] for metric in plan["metrics"]}
        result = dict(passed=not errors, errors=errors,
                      values={name: values for name in codes if name not in errors},
                      code_sha256={k: hashlib.sha256(v.encode()).hexdigest() for k, v in codes.items()},
                      runtime=dict(device=device, python=python_version, torch="2.7", gpu="private-gpu", seed=42),
                      training={})
        if budget:
            result["runtime"].update(training_budget=budget, gpus=["private-gpu"] * len(budget["gpu_ids"]))
        if device == "cuda" and not errors:
            path = project / "scholar" / "model.safetensors"
            if not verify:
                path.parent.mkdir(exist_ok=True)
                assert not path.exists()
                path.write_bytes(b"weights fixture only")
            result["model_sha256"] = study.digest_file(path)
            result["training"] = {k: dict(steps=7, parameters=24) for k in codes}
        return result

    def preflight(device, budget=None, *, python_version=None):
        events.append(device if budget is None else {"device": device, "budget": budget})
        return {"python": "3.12.16" if python_version in ("3.12", "3.12.16") else "3.15.2"}

    def guide(device, budget=None, *, python_version=None):
        assert python_version in ("3.15.2", "3.12.16")
        return "Python guide " + device + (f" for {len(budget['gpu_ids'])} GPUs" if budget else "")

    monkeypatch.setattr(study.pyexp, "guide", guide)
    monkeypatch.setattr(study.pyexp, "compare", compare)
    monkeypatch.setattr(study.pyexp, "preflight", preflight)
    return study.pyexp, events


def test_python_requires_v3_and_matching_authorization(offline, python_runner):
    project, answers, calls, cli = offline
    runner, events = python_runner
    cuda = ["--python-experiment", "cuda"]
    flags = [*ALLOW, "--paper-limit", "2"]
    assert "--paper-limit" in cli("start", *ALLOW, *cuda, fail=True)

    def unavailable(device, budget=None, *, python_version=None):
        raise ValueError("CUDA unavailable")

    preflight = runner.preflight
    runner.preflight = unavailable
    assert "CUDA unavailable" in cli("run", *flags, *cuda, fail=True)
    assert not (project / study.STATE).exists() and not calls
    runner.preflight = preflight
    state = cli("start", *flags, *cuda)
    assert events == ["cuda"] and state["python_experiment"] == "cuda"
    assert state["experiment_python"] == "3.15.2"
    assert "3.15.2" in cli("step", *flags, *cuda, "--python-version", "3.12", fail=True)
    for name in study.PYTHON_SCRIPTS:
        assert state["code_sha256"][name] == study.digest_file(SCRIPTS / name)
    for action in ("step", "run", "verify"):
        for options in ([], ["--python-experiment", "cpu"]):
            consent = [] if action == "verify" else ALLOW
            assert "--python-experiment" in cli(action, *consent, *options, fail=True)
    del state["state_sha256"]
    state["code_sha256"]["_scholar_sandbox.py"] = "a" * 64
    study.checkpoint(project, state)
    assert "code_sha256" in cli("verify", *cuda, fail=True)
    assert events == ["cuda"] and not calls


def test_python_replay_pins_previous_worker_without_writing(offline, python_runner, monkeypatch):
    project, _, _, cli = batched_study(offline, monkeypatch, 2)
    flags = [*ALLOW, "--paper-limit", "2"]
    options = ["--python-experiment", "cpu"]
    assert "--python-experiment" in cli("start", *flags, "--python-version", "3.15", fail=True)
    state = cli("start", *flags, *options, "--python-version", "3.12")
    assert state["experiment_python"] == "3.12.16"
    finished = cli("run", *flags, *options)
    assert study.latest(finished, "check")["runtime"]["python"] == "3.12.16"
    del finished["state_sha256"]
    pin_pre_315(finished)
    study.checkpoint(project, finished)
    original = (project / study.STATE).read_bytes()
    assert "3.12.16" in cli("verify", *options, "--python-version", "3.15", fail=True)
    assert cli("verify", *options)["status"] == "completed"
    assert (project / study.STATE).read_bytes() == original


def test_python_does_not_grant_data_or_overwrite_weights(offline, python_runner):
    project, answers, calls, cli = offline
    _, events = python_runner
    flags = [*ALLOW, "--paper-limit", "2", "--python-experiment", "cuda"]
    path = project / "scholar" / "model.safetensors"
    path.parent.mkdir()
    path.write_bytes(b"existing")
    assert "model.safetensors" in cli("start", *flags, fail=True)
    assert not calls and not events and path.read_bytes() == b"existing"
    path.unlink()
    answers["query"]["dataset_queries"] = ["public observations"]
    assert cli("run", *flags)["status"] == "inconclusive"
    assert calls == ["query"] and events == ["cuda"]


@pytest.mark.parametrize("device", ["cpu", "cuda"])
def test_isolated_python_study_and_offline_replay(offline, monkeypatch, python_runner, device):
    _, events = python_runner
    cuda = device == "cuda"
    if cuda:
        project, answers, calls, cli = v3_csv(offline, monkeypatch)
    else:
        project, answers, calls, cli = batched_study(offline, monkeypatch, 2)
        answers["design"].update(kind="synthetic", method="Count qualifying values in a synthetic array.")
    # These are opaque fixture strings. No experiment file is executed in this integration test.
    answers["experiment"]["code"] = "primary fixture" if cuda else "broken"
    answers["replicate"]["code"] = "replica fixture"
    answers["replicate"]["approach"] = "The program is unexecuted."
    original = study.model.ask

    def ask(stage, context, folder):
        if stage in ("design", "experiment", "replicate"):
            assert context["language"] == "Python guide " + device
            assert context["python_experiment"] == device
            if cuda:
                assert len(context["dataset"]["sample_rows"]) == 3 and "rows" not in context["dataset"]
            else:
                assert "dataset" not in context
        if stage == "experiment" and "previous_implementation" in context:
            assert context["error"] and context["previous_implementation"]["code"] == "broken"
            answers[stage] = {**answers[stage], "code": "corrected fixture"}
        if stage in ("draft", "review", "revise"):
            assert set(context["comparison"]) == {"passed", "values"}
            assert set(context["experiment"]) == set(context["replicate"]) == {"code"}
            assert "The program is unexecuted." not in json.dumps(context)
        return original(stage, context, folder)

    monkeypatch.setattr(study.model, "ask", ask)
    options = ["--python-experiment", device]
    consent = DATA if cuda else ALLOW
    cli("start", *consent, "--paper-limit", "30" if cuda else "2", *options)
    cli("step", *consent, *options)
    state = cli("run", *consent, *options)
    assert state["status"] == "completed"
    folder = project / "scholar"
    result = json.loads((folder / "results.json").read_bytes())
    check = study.latest(state, "check")
    assert result["python_experiment"] == device and result["attempts"][-1] == check
    assert "training_budget" not in state and "training_budget" not in result
    assert "_scholar_training.py" not in state["code_sha256"]
    assert check["runtime"]["device"] == device
    assert len(result["attempts"]) == (1 if cuda else 2)
    assert not list(folder.glob("*.sql"))
    for name in ("experiment", "replicate"):
        assert (folder / (name + ".py")).read_text(encoding="utf-8") == answers[name]["code"]
    paper = (folder / "paper.md").read_text(encoding="utf-8")
    assert f"verify PROJECT --python-experiment {device}" in paper
    assert "SQLite" not in paper and "restricted local interpreter" not in paper
    weights = folder / "model.safetensors"
    if cuda:
        assert "7 optimizer steps" in paper and "24 parameters" in paper
        assert study.digest_file(weights) == check["model_sha256"] and check["model_sha256"] in paper
    else:
        assert "model_sha256" not in check and not weights.exists()
        assert not result["attempts"][0]["passed"] and calls.count("experiment") == 2
    monkeypatch.setattr(study.model, "ask", blocked)
    monkeypatch.setattr(study.reading, "search", blocked)
    before = {f: f.stat().st_mtime_ns for f in [project / study.STATE, *folder.iterdir()]}
    assert "--python-experiment" in cli("verify", fail=True)
    assert cli("verify", *options) == state
    assert all(f.stat().st_mtime_ns == t for f, t in before.items())
    checks = [item for item in events if isinstance(item, tuple)]
    assert checks == [(device, mode) for mode in (False, True) for _ in result["attempts"]]
    events.clear()
    if cuda:
        weights.write_bytes(b"changed")
        assert "model.safetensors" in cli("verify", *options, fail=True)
        csv = folder / "dataset.csv"
        csv.write_bytes(csv.read_bytes().replace(b"9999\n", b"8888\n"))
        assert "dataset.csv" in cli("verify", *options, fail=True)
    else:
        (folder / "experiment.py").write_bytes(b"changed")
        assert "experiment.py" in cli("verify", *options, fail=True)
    assert not events


@pytest.mark.parametrize("version,device", [(2, None), (3, None), (3, "cuda")])
def test_b6c9372_manifest_replays_without_a_new_training_budget(offline, monkeypatch, python_runner, version, device):
    project, answers, calls, cli = batched_study(offline, monkeypatch, 2) if version == 3 else offline
    options = ["--python-experiment", device] if device else []
    flags = [*ALLOW, "--paper-limit", "2", *options] if version == 3 else ALLOW
    state = cli("start", *flags)
    del state["state_sha256"]
    hashes = state["code_sha256"]
    pin_pre_agent(hashes)
    hashes.update({
        "scholar.py": "e89119ad19a15c56be18af4157781f929cf1b6d93040f3f82be1b52d1b3470c9",
        "_scholar_model.py": "813555d9f24b69488de9e6a698fd3702f87154fa4e3878ac4aa2d1951c43cf0f",
        "_scholar_evidence.py": "71a3097df0eeda33dc5d88a86100e6209e00600e83ba6b34d783090e04cb93a8",
    })
    if device:
        hashes.update({
            "_scholar_python.py": "0703d8cd7f2d4714d5d2a27e51dd8c695a9b7b782171bfdfef20727249c3de2a",
            "_scholar_sandbox.py": "a0d4a3c0e1160cb452bb478be5501ffa9e0a79acbd79bd8909dccff4af976642",
        })
        assert len(hashes) == 17 and study.digest(hashes) == study.PYTHON_MANIFEST
    study.checkpoint(project, state)
    finished = cli("run", *flags)
    assert finished["status"] == "completed" and "training_budget" not in finished
    assert "--training-hours" not in (project / "scholar/paper.md").read_text(encoding="utf-8")
    monkeypatch.setattr(study.model, "ask", blocked)
    assert cli("verify", *options)["code_sha256"] == hashes
    if device:
        assert "--training-hours" in cli("verify", *options, "--training-hours", "1", fail=True)
        hashes["_scholar_python.py"] = "f" * 64
        study.checkpoint(project, state)
        assert "code_sha256" in cli("verify", *options, fail=True)


@pytest.mark.parametrize("mode", ["v2", "v3", "cpu", "cuda", "extended"])
@pytest.mark.parametrize("revision", ["39d4426", "7a49b24", "988f412", "a7a4c92", "5d7540e", "362bbc3"])
def test_non_ddp_version_replay(offline, monkeypatch, python_runner, mode, revision):
    project, answers, calls, cli = offline if mode == "v2" else batched_study(offline, monkeypatch, 2)
    consent = ALLOW if mode == "v2" else [*ALLOW, "--paper-limit", "2"]
    options = []
    if mode in ("cpu", "cuda", "extended"):
        options = ["--python-experiment", "cpu" if mode == "cpu" else "cuda"]
    if mode == "extended":
        options.extend(["--training-hours", "2"])
    state = cli("start", *consent, *options)
    assert "ddp_config" not in state and not set(study.DDP_SCRIPTS) & state["code_sha256"].keys()
    del state["state_sha256"]
    hashes = state["code_sha256"]
    if revision == "362bbc3":
        pin_pre_claude(state)
    elif revision == "5d7540e":
        pin_pre_math(state)
    elif revision == "a7a4c92":
        pin_pre_patch(state)
    elif revision == "7a49b24":
        pin_pre_workload(state)
    else:
        pin_pre_315(state)
    if revision == "39d4426":
        hashes.update({
            "scholar.py": "bf85d242e7e87fee53551f6d9a814819e00b88569d55980d78f1ee79706f0264",
            "_scholar_evidence.py": "388d4844323d2ca5896f1e8a85ac5f8c249042acc4e9f5a5d428960d7d36b109",
            "_scholar_model.py": "22e789f79c27545dcc7e9ef343d7726c9235961ba88a6786438e6eccb73cb747",
        })
        assert study.digest(hashes) == study.PRE_DDP_MANIFESTS[len(hashes)]
    study.checkpoint(project, state)
    assert cli("run", *consent, *options)["status"] == "completed"
    monkeypatch.setattr(study.model, "ask", blocked)
    assert cli("verify", *options)["code_sha256"] == hashes


def test_training_limits_require_explicit_cuda_and_pin_the_runner(offline, python_runner):
    project, answers, calls, cli = offline
    runner, events = python_runner
    flags = [*ALLOW, "--paper-limit", "2"]
    cuda = ["--python-experiment", "cuda"]
    for options in (["--training-hours", "1"], ["--python-experiment", "cpu", "--training-hours", "1"],
                    [*cuda, "--gpu-memory-percent", "75"], [*cuda, "--gpu-ids", "0,1"]):
        cli("start", *flags, *options, fail=True)
    assert not (project / study.STATE).exists() and not calls and not events
    options = [*cuda, "--training-hours", "1"]
    state = cli("start", *flags, *options)
    expected = {"hours": 1, "gpu_memory_percent": 85, "gpu_ids": [0]}
    assert state["training_budget"] == expected and events == [{"device": "cuda", "budget": expected}]
    assert state["code_sha256"]["_scholar_training.py"] == study.digest_file(SCRIPTS / "_scholar_training.py")
    cli("verify", *options, "--gpu-memory-percent", "85", "--gpu-ids", "0")
    del state["state_sha256"]
    state["code_sha256"]["_scholar_training.py"] = "b" * 64
    study.checkpoint(project, state)
    events.clear()
    assert "code_sha256" in cli("run", *flags, *options, fail=True)
    assert not events and not calls


def test_training_rejects_silent_device_reduction(monkeypatch):
    budget = {"hours": 12, "gpu_memory_percent": 85, "gpu_ids": [0, 1]}
    state = study.initial("Test selected GPUs", version=3, paper_limit=1, python_experiment="cuda",
                          training_budget=budget)
    state["next"] = "check"
    state["experiment_python"] = "3.15.2"

    def partial(*args, **kwargs):
        return {"passed": True, "runtime": {"training_budget": budget, "gpus": ["only one"]}}

    monkeypatch.setattr(study.pyexp, "compare", partial)
    with pytest.raises(ValueError, match="GPU 구성"):
        study.advance(state)
    assert state["next"] == "check" and not state["steps"]


def test_multi_gpu_timeout_resume_and_cold_verification(offline, monkeypatch, python_runner):
    project, answers, calls, cli = batched_study(offline, monkeypatch, 2)
    runner, events = python_runner
    answers["design"].update(kind="synthetic", method="Evaluate held-out predictions.")
    budget = {"hours": 24, "gpu_memory_percent": 92, "gpu_ids": [3, 1]}
    options = ["--python-experiment", "cuda", "--training-hours", "24",
               "--gpu-memory-percent", "92", "--gpu-ids", "3,1"]
    attempts = []
    original, compare = study.model.ask, runner.compare

    def ask(stage, context, folder):
        if stage in ("design", "experiment", "replicate", "draft", "review", "revise"):
            assert context["training_limits"] == {"hours_per_implementation": 24, "gpu_count": 2,
                                                  "gpu_memory_percent": 92}
            assert "gpu_ids" not in json.dumps(context)
            if stage in ("design", "experiment", "replicate"):
                assert context["language"] == "Python guide cuda for 2 GPUs"
        return original(stage, context, folder)

    def interrupted(*args, verify=False, budget=None, python_version=None):
        attempts.append((verify, budget))
        if len(attempts) == 1:
            raise ValueError("Training timeout")
        return compare(*args, verify=verify, budget=budget, python_version=python_version)

    monkeypatch.setattr(study.model, "ask", ask)
    monkeypatch.setattr(runner, "compare", interrupted)
    assert "timeout" in cli("run", *ALLOW, "--paper-limit", "2", *options, fail=True)
    path = project / study.STATE
    before = path.read_bytes()
    paused = json.loads(before)
    assert paused["status"] == "running" and paused["next"] == "check" and not study.latest(paused, "check")
    assert "GPU 2개" in paused["phase"] and paused["training_budget"] == budget
    assert not (project / "scholar/paper.md").exists()
    events.clear()
    prior = calls.copy()
    for command, changed in (("step", options[:2]), ("run", options[:-1] + ["1,3"]),
                             ("verify", options[:3] + ["12"] + options[4:]),
                             ("verify", options[:5] + ["85"] + options[6:])):
        flags = [] if command == "verify" else ALLOW
        assert "--training-hours" in cli(command, *flags, *changed, fail=True)
    assert before == path.read_bytes() and not events and calls == prior
    checked = cli("step", *ALLOW, *options)
    assert checked["next"] == "draft" and calls == prior
    assert study.latest(checked, "check")["runtime"]["training_budget"] == budget
    finished = cli("run", *ALLOW, *options)
    assert finished["status"] == "completed" and calls == prior + ["draft", "review", "revise"]
    folder = project / "scholar"
    result = json.loads((folder / "results.json").read_bytes())
    assert result["training_budget"] == budget and len(result["attempts"][0]["runtime"]["gpus"]) == 2
    paper = (folder / "paper.md").read_text(encoding="utf-8")
    assert "verify PROJECT " + " ".join(options) in paper and "92%" in paper
    assert "from scratch" in paper and "private-gpu" not in paper
    monkeypatch.setattr(study.model, "ask", blocked)
    assert cli("verify", *options) == finished
    assert attempts == [(False, budget), (False, budget), (True, budget)]


DDP_CPU = ["--python-experiment", "ddp", "--ddp-device", "cpu", "--ddp-backend", "gloo",
           "--ddp-nodes", "1", "--ddp-workers", "2", "--training-hours", "1"]
DDP_CUDA = ["--python-experiment", "ddp", "--ddp-device", "cuda", "--ddp-backend", "gloo",
            "--ddp-nodes", "2", "--ddp-workers", "2", "--training-hours", "12", "--gpu-ids", "3,1"]
PEERS = ["--master-addr", "10.23.45.67", "--master-port", "29457", "--allow-ddp-network"]


@pytest.fixture
def distributed(monkeypatch):
    """Use the real CLI configuration with an in-memory substitute for participating ranks."""
    calls = []
    for name in ("preflight", "guide", "compare"):
        monkeypatch.setattr(study.pyexp, name, blocked)

    ordinary_budget = study.pyexp.training_budget

    def budget(args, device):
        assert device != "ddp"
        return ordinary_budget(args, device)

    monkeypatch.setattr(study.pyexp, "training_budget", budget)

    def compare(plan, records, primary, replica, dataset, project, config, *, endpoint=None, verify=False,
                local_inputs=None, python_version=None):
        calls.append((endpoint, verify))
        assert records and (plan["kind"] == "dataset") == (dataset is not None)
        training = {"steps": 7, "parameters": 24}
        work = config.get("workload")
        study.ddp.workload.check_inputs(config, local_inputs)
        spec = study.ddp.parse(primary["code"], dataset is not None, work)
        metric = study.ddp.metric(spec)
        if work:
            assert all("private-" in value for value in local_inputs.values())
            assert plan["kind"] == "local" and dataset is None and metric == "loss"
            training["trainable_parameters"] = 8 if work.get("finetune") == "lora" else 24
        assert spec["evaluation"] == "direct" and plan["metrics"][0]["key"] == metric
        world = config["workers"] * config["nodes"]
        gpus = ["private-gpu"] * world if config["device"] == "cuda" else []
        runtime = dict(device="ddp", ddp_config=config, world_size=world, python=python_version, torch="test",
                       seed=42, gpu=gpus[0] if gpus else "", gpus=gpus)
        hashes = {key: hashlib.sha256(item["code"].encode()).hexdigest()
                  for key, item in (("experiment", primary), ("replicate", replica))}
        if replica["code"] == "invalid":
            runtime.update(gpus=[], gpu="")
            return dict(passed=False, code_sha256=hashes, errors={"replicate": "Invalid JSON plan"},
                        values={}, training={}, runtime=runtime)
        other = study.ddp.parse(replica["code"], dataset is not None, work)
        assert other == {**spec, "evaluation": "aggregate"}
        weights = project / "scholar/model.safetensors"
        if not verify:
            weights.parent.mkdir(exist_ok=True)
            assert not weights.exists()
            weights.write_bytes(b"DDP fixture weights only")
        values = {metric: 0.5}
        return dict(passed=True, errors={}, code_sha256=hashes, runtime=runtime,
                    training={key: training for key in hashes},
                    values={key: values for key in hashes}, model_sha256=study.digest_file(weights))

    monkeypatch.setattr(study.ddp, "compare", compare)
    monkeypatch.setattr(study.ddp, "preflight", lambda config, python_version=None: {"python": python_version or "3.15.2"})
    return calls


def test_ddp_parser_omits_invalid_endpoint_input(capsys):
    with pytest.raises(SystemExit) as error:
        study.main(["verify", "unused", "--python-experiment", "ddp", "--master-port", "malformed-private-port"])
    out, err = capsys.readouterr()
    assert error.value.code != 0 and not out and "--master-port" in json.loads(err)["error"]
    assert "malformed-private-port" not in err


def test_ddp_requires_explicit_configuration_and_permissions(offline, distributed, monkeypatch):
    project, answers, calls, cli = offline
    flags = [*ALLOW, "--paper-limit", "2"]
    monkeypatch.setattr(study.ddp, "preflight", blocked)
    for options in (["--ddp-device", "cpu"], DDP_CPU[:2], DDP_CPU[:-2], DDP_CPU + PEERS, DDP_CPU + ["--gpu-ids", "0,1"],
                    DDP_CUDA, DDP_CUDA + PEERS[:-1], DDP_CUDA + ["--allow-ddp-network"]):
        cli("start", *flags, *options, fail=True)
    cli("start", *ALLOW, *DDP_CPU, fail=True)
    assert not calls and not distributed and not (project / study.STATE).exists()
    folder = project / "scholar"
    folder.mkdir()
    (folder / "replicate.json").write_bytes(b"existing")
    assert "replicate.json" in cli("start", *flags, *DDP_CPU, fail=True)
    assert (folder / "replicate.json").read_bytes() == b"existing"


@pytest.mark.parametrize("multi,legacy", [(False, None), (True, None), (False, "7a49b24"), (False, "988f412"),
                                          (False, "a7a4c92"), (False, "5d7540e"), (False, "362bbc3")])
def test_ddp_json_plans_resume_and_verify(offline, monkeypatch, distributed, multi, legacy):
    if multi:
        project, answers, calls, cli = v3_csv(offline, monkeypatch, target_column=True)
        flags = [*DATA, "--paper-limit", "30"]
        options = DDP_CUDA + PEERS
    else:
        project, answers, calls, cli = batched_study(offline, monkeypatch, 2)
        answers["design"].update(kind="synthetic", method="Synthetic classification with a held-out set.")
        flags = [*ALLOW, "--paper-limit", "2"]
        options = DDP_CPU
    spec = dict(task="classification", features=["a"] if multi else [], target="label" if multi else "",
                hidden=[16], activation="relu", optimizer="adamw", learning_rate=0.01,
                batch_size=32, steps=7, checkpoint_every=2)
    answers["design"].update(method="Held-out classification", metrics=[dict(key="accuracy", label="Accuracy", unit="fraction")])
    for stage in ("draft", "revise"):
        answers[stage]["results"] = "Held-out accuracy was {{accuracy}}."
    answers["experiment"]["code"] = json.dumps({**spec, "evaluation": "direct"})
    aggregate = json.dumps({**spec, "evaluation": "aggregate"})
    answers["replicate"]["code"] = "invalid"
    original, compare = study.model.ask, study.ddp.compare

    def ask(stage, context, folder):
        prompt = json.dumps(context)
        assert all(secret not in prompt for secret in ("10.23.45.67", "29457", "gpu_ids", "master_addr"))
        if stage not in ("query", "read"):
            assert context["python_experiment"] == "ddp"
            assert context["ddp"]["world_size"] == (4 if multi else 2)
        if stage == "replicate" and "previous_implementation" in context:
            assert "JSON" in context["error"]
            answers[stage] = {**answers[stage], "code": aggregate}
        return original(stage, context, folder)

    monkeypatch.setattr(study.model, "ask", ask)
    state = cli("start", *flags, *options)
    assert "training_budget" not in state and state["python_experiment"] == "ddp"
    assert state["ddp_config"] == dict(device="cuda" if multi else "cpu", backend="gloo",
                                       nodes=2 if multi else 1, workers=2, hours=12 if multi else 1,
                                       gpu_ids=[3, 1] if multi else [], gpu_memory_percent=85 if multi else 0)
    for name in (*study.PYTHON_SCRIPTS, "_scholar_training.py", *study.DDP_SCRIPTS):
        assert state["code_sha256"][name] == study.digest_file(SCRIPTS / name)
    if legacy:
        del state["state_sha256"]
        if legacy == "362bbc3":
            pin_pre_claude(state)
        elif legacy == "5d7540e":
            pin_pre_math(state)
        elif legacy == "a7a4c92":
            pin_pre_patch(state)
        elif legacy == "988f412":
            pin_pre_315(state)
        else:
            pin_pre_workload(state)
        study.checkpoint(project, state)
    if multi:
        def pause(*args, endpoint, verify, local_inputs, python_version):
            assert local_inputs is None and python_version == "3.15.2"
            assert not verify and endpoint == ("10.23.45.67", 29457)
            raise ValueError(f"DDP paused {endpoint[0]}:{endpoint[1]}")

        monkeypatch.setattr(study.ddp, "compare", pause)
        error = cli("run", *flags, *options, fail=True)
        assert "paused" in error and "10.23.45.67" not in error and "29457" not in error
        before = (project / study.STATE).read_bytes()
        assert json.loads(before)["next"] == "check" and "300" in json.loads(before)["phase"]
        prior = calls.copy()
        cli("step", *flags, *DDP_CUDA, fail=True)
        cli("step", *flags, *DDP_CUDA[:-1], "1,3", *PEERS, fail=True)
        assert (project / study.STATE).read_bytes() == before and calls == prior
        monkeypatch.setattr(study.ddp, "compare", compare)
        assert cli("step", *flags, *options)["next"] == "replicate" and calls == prior
    result = cli("run", *flags, *options)
    assert result["status"] == "completed" and result["code_sha256"] == state["code_sha256"]
    assert calls.count("replicate") == 2
    folder = project / "scholar"
    assert not list(folder.glob("*.py")) and not list(folder.glob("*.sql"))
    assert (folder / "experiment.json").read_text(encoding="utf-8") == answers["experiment"]["code"]
    assert (folder / "replicate.json").read_text(encoding="utf-8") == aggregate
    report = json.loads((folder / "results.json").read_bytes())
    assert report["ddp_config"] == state["ddp_config"] and "training_budget" not in report
    assert [a["passed"] for a in report["attempts"]] == [False, True]
    assert report["attempts"][0]["runtime"]["gpus"] == []
    assert report["attempts"][-1]["model_sha256"] == study.digest_file(folder / "model.safetensors")
    paper = (folder / "paper.md").read_text(encoding="utf-8")
    assert f"{4 if multi else 2} ranks" in paper and "replicate.json" in paper
    assert "| Direct | Aggregate |" in paper and "Local calculations" not in paper
    assert "Isolated" not in paper and "SQLite" not in paper and "offline" not in paper
    assert ("--allow-ddp-network" in paper) == multi
    for path in (project / study.STATE, *folder.iterdir()):
        body = path.read_bytes()
        assert b"10.23.45.67" not in body and b'"master_port"' not in body and b'"master_addr"' not in body
    monkeypatch.setattr(study.model, "ask", blocked)
    cli("verify", fail=True)
    if multi:
        cli("verify", *DDP_CUDA, *PEERS[:-1], fail=True)
        assert distributed == [(("10.23.45.67", 29457), False)] * 2
        options = [*DDP_CUDA, "--master-addr", "10.23.45.68", "--master-port", "29458", "--allow-ddp-network"]
    assert cli("verify", *options) == result
    assert distributed[-1] == (("10.23.45.68", 29458) if multi else None, True)
    distributed.clear()
    (folder / "replicate.json").write_bytes(b"{}")
    assert "replicate.json" in cli("verify", *options, fail=True)
    assert not distributed


@pytest.mark.parametrize("mode", ["module", "module_data", "lora", "full"])
def test_local_ddp_inputs_never_leave_invocation(offline, monkeypatch, distributed, mode):
    project, answers, calls, cli = batched_study(offline, monkeypatch, 2)
    flags = [*ALLOW, "--paper-limit", "2"]
    topology = DDP_CUDA + PEERS if mode == "full" else DDP_CPU
    corpus = project.parent / "private-학습 자료.jsonl"
    corpus.write_bytes(b'{"prompt":"private-question","completion":"private-answer"}\n')
    module = project.parent / "private-사용자 모델.py"
    module.write_bytes(b'raise AssertionError("private-source never imported by the CLI")')
    local = ["--ddp-data", str(corpus)] if mode != "module" else []
    spec = dict(optimizer="adamw", learning_rate=0.001, batch_size=4, steps=7, checkpoint_every=2)
    if mode.startswith("module"):
        spec["task"] = "module"
        local.extend(["--ddp-module", str(module), "--trust-ddp-module"])
        cli("start", *flags, *topology, *local[:-1], fail=True)
        public = {"kind": "module"}
    else:
        base = project.parent / "private-base"
        base.mkdir()
        (base / "config.json").write_bytes(b'{"model_type":"gpt2"}')
        (base / "tokenizer.json").write_bytes(b'{"private-tokenizer":"dummy"}')
        (base / "model.safetensors").write_bytes(b"private-fixture-weights")
        spec.update(task="causal_lm", max_length=128)
        local.extend(["--ddp-model", str(base)])
        if mode == "full":
            local.extend(["--ddp-finetune", mode])
        public = dict(kind="causal_lm", finetune=mode)
    options = topology + local
    assert "DDP" in cli("start", *flags, *options, "--allow-data", fail=True)
    assert not calls and not (project / study.STATE).exists()
    answers["design"].update(kind="local", method="Train and score the registered model on the validation split.",
                             metrics=[dict(key="loss", label="Validation loss", unit="mean")])
    for role, evaluation in (("experiment", "direct"), ("replicate", "aggregate")):
        answers[role]["code"] = json.dumps(dict(spec, evaluation=evaluation))
    for key in ("draft", "revise"):
        answers[key]["results"] = "Validation loss was {{loss}}."
    state = cli("start", *flags, *options)
    workload = state["ddp_config"]["workload"]
    assert workload["data_sha256"] == (None if mode == "module" else study.digest_file(corpus))
    assert not state["allow_data"] and state["dataset"] is None
    assert len(state["code_sha256"]) == 24
    assert all(n in state["code_sha256"] for n in (*study.DDP_WORKLOADS, "_agent_cli.py", study.MATH_SCRIPT))
    original = study.model.ask

    def ask(stage, context, folder):
        if stage != "read":
            assert context["workload"] == public
        assert "dataset" not in context
        prompt = json.dumps(context)
        assert all(value not in prompt for key, value in workload.items() if key.endswith("_sha256") and value)
        if stage in ("draft", "review", "revise"):
            assert context["comparison"] == {"passed": True, "values": {"experiment": {"loss": 0.5},
                                                                       "replicate": {"loss": 0.5}}}
        return original(stage, context, folder)

    monkeypatch.setattr(study.model, "ask", ask)
    cli("step", *flags, *topology, fail=True)
    assert not calls
    assert cli("step", *flags, *options)["next"] == "search"
    finished = cli("run", *flags, *options)
    assert finished["status"] == "completed" and "dataset" not in calls
    folder = project / "scholar"
    report = json.loads((folder / "results.json").read_bytes())
    assert report["kind"] == "local" and report["ddp_config"] == state["ddp_config"]
    check = report["attempts"][0]
    assert check["runtime"]["ddp_config"]["workload"] == workload
    assert check["training"]["experiment"]["trainable_parameters"] == (8 if mode == "lora" else 24)
    paper = (folder / "paper.md").read_text(encoding="utf-8")
    assert "trainable" in paper and "0.5" in paper and "Local inputs" in paper
    assert "adamw" in paper and "learning rate of 0.001" in paper and "per-rank batch limit of 4" in paper
    if mode.startswith("module"):
        assert "--ddp-module MODULE.py --trust-ddp-module" in paper
        assert ("--ddp-data DATA_FILE" in paper) == (mode == "module_data")
        assert workload["module_sha256"] == study.digest_file(module)
        cli("verify", *options[:-1], fail=True)
    else:
        assert "--ddp-model BASE_DIR --ddp-data CORPUS_FILE --ddp-finetune " + mode in paper
        assert "negative log likelihood" in paper and "128 tokens" in paper
        assert workload["data_format"] == "jsonl" and "JSONL" in paper
        renamed = corpus.rename(corpus.with_suffix(".txt"))
        assert "DDP" in cli("verify", *topology, "--ddp-data", str(renamed), *local[2:], fail=True)
        renamed.rename(corpus)
        assert ("LoRA adapter weights only" in paper) == (mode == "lora")
        cli("verify", *topology, *local[:4], "--ddp-finetune", "full" if mode == "lora" else "lora", fail=True)
    saved = {p: p.read_bytes() for p in [project / study.STATE, *folder.iterdir()]}
    secrets = [module.name, corpus.name, "private-base", "private-source", "private-question", "private-answer",
               "private-tokenizer", "private-fixture-weights", "ddp_inputs"]
    for value in saved.values():
        assert not any(secret.encode() in value for secret in secrets)
    monkeypatch.setattr(study.model, "ask", blocked)
    original_input = module if mode == "module" else corpus
    blob = original_input.read_bytes()
    original_input.write_bytes(blob + b"\n")
    assert "DDP" in cli("verify", *options, fail=True) and len(distributed) == 1
    original_input.write_bytes(blob)
    moved = original_input.rename(original_input.with_name("private-new" + original_input.suffix))
    options[options.index(str(original_input))] = str(moved)
    assert cli("verify", *options) == finished
    assert [verify for _, verify in distributed] == [False, True]
    assert all(p.read_bytes() == value for p, value in saved.items())
    del finished["state_sha256"]
    pin_pre_workload(finished)
    study.checkpoint(project, finished)
    assert "code_sha256" in cli("verify", *options, fail=True)
    assert len(distributed) == 2


def test_ddp_stops_before_sending_an_input_path_or_requesting_a_catalog(offline, distributed):
    project, answers, calls, cli = offline
    script = project.parent / "private-model.py"
    script.write_bytes(b"raise AssertionError()")
    args = [*ALLOW, "--paper-limit", "2", *DDP_CPU, "--ddp-module", str(script), "--trust-ddp-module"]
    source = project / "research.json"
    original = source.read_bytes()
    question = {**json.loads(original), "question": "Train the model at " + script.as_posix()}
    source.write_text(json.dumps(question), encoding="utf-8")
    error = cli("run", *args, fail=True)
    assert "경로" in error and script.name not in error and not calls and not (project / study.STATE).exists()
    source.write_bytes(original)
    answers["query"]["dataset_queries"] = ["public data"]
    finished = cli("run", *args)
    assert finished["status"] == "inconclusive" and calls == ["query"] and not distributed


def test_local_design_requires_the_matching_runner_and_loss_metric():
    local = {**responses()["design"], "kind": "local"}
    with pytest.raises(ValueError):
        study.model.validate("design", local, deep=True, batched=True)
    assert "local" in study.evidence.check_design(local, records())
    assert "loss" in study.evidence.check_design(local, records(), workload={"kind": "module"})
    local["metrics"] = [dict(key="loss", label="Validation loss", unit="mean")]
    study.model.validate("design", local, deep=True, batched=True, local=True)
    assert not study.evidence.check_design(local, records(), workload={"kind": "module"})


@pytest.mark.parametrize("task", [None, "module", "causal_lm"])
def test_ddp_model_requests_declarative_plans_only(tmp_path, monkeypatch, task):
    model = study.model
    monkeypatch.setattr(model, "_executable", lambda project: tmp_path / "test-cli")
    answers = responses()
    payload = {"schema_version": 3, "question": "Compare classifiers", "python_experiment": "ddp",
               "language": "Fixture JSON schema", "ddp": {"world_size": 4}}
    if task:
        payload["workload"] = {"kind": task}
        answers["design"].update(kind="local", metrics=[dict(key="loss", label="Validation loss", unit="mean")])
    else:
        payload["dataset"] = {"sample_rows": []}

    def simulate(args, **kwargs):
        if args[1] == "login":
            return subprocess.CompletedProcess(args, 0, b"ChatGPT")
        instructions, data = kwargs["input"].decode().split("\n\nDATA\n")
        assert json.loads(data) == payload
        if stage != "query":
            assert "JSON" in instructions and "DDP" in instructions
        if task:
            assert "cannot see the module" in instructions and "catalog terms" not in instructions
            if stage == "query":
                assert "dataset_queries=[]" in instructions
            if stage == "design":
                assert "key loss" in instructions and "accuracy" not in instructions
                schema = json.loads(Path(args[args.index("--output-schema") + 1]).read_bytes())
                assert schema["properties"]["kind"]["enum"] == ["local", "unsupported"]
        for forbidden in ("def experiment", "experiment(data_path", "SQLite", "AppContainer", "TRAINING."):
            assert forbidden not in instructions
        if stage in ("experiment", "replicate"):
            kind = "direct" if stage == "experiment" else "aggregate"
            assert f"with {kind} evaluation" in instructions and "no executable code" in instructions
        if stage in ("draft", "review", "revise"):
            assert "number of ranks" in instructions and "Do not infer speedup" in instructions
        Path(args[args.index("--output-last-message") + 1]).write_text(json.dumps(answers[stage]), encoding="utf-8")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", simulate)
    for stage in ("query", "design", "experiment", "replicate", "draft", "review", "revise"):
        assert model.ask(stage, payload, tmp_path / "project") == answers[stage]


def test_verified_python_rejects_stale_execution_claim_after_numeric_correction():
    data = responses()
    state = study.initial("Test execution claims", version=3, paper_limit=1, python_experiment="cuda")
    state.update(next="revise", steps=[
        {"key": "design", "response": data["design"]},
        {"key": "check", "response": {"passed": True, "values": {"experiment": {"count": 4}}}},
    ])
    study.advance(state, {**data["revise"], "methods": "The code used float32."})
    assert state["next"] == "revise" and "Numbers outside formulas" in state["steps"][-1]["summary"]
    study.advance(state, {**data["revise"], "abstract": "Authors describe both programs as unexecuted."})
    assert state["next"] == "revise" and "ran locally" in state["steps"][-1]["summary"]
    study.advance(state, {**data["revise"], "limitations": "External replication remains unverified."})
    assert state["status"] == "completed"


@pytest.mark.parametrize("gpu_count", [None, 1, 2])
def test_python_prompt_uses_only_the_selected_runner(tmp_path, monkeypatch, gpu_count):
    model = study.model
    folder = tmp_path / "study"
    monkeypatch.setattr(model, "_executable", lambda project: tmp_path / "test-cli")
    answers = responses()
    context = {"schema_version": 3, "question": "Train a classifier", "dataset": {"sample_rows": []},
               "language": "Offline Python guide", "python_experiment": "cuda"}
    if gpu_count:
        context["training_limits"] = {"gpu_count": gpu_count, "hours_per_implementation": 12, "gpu_memory_percent": 85}

    def simulate(args, **kwargs):
        if args[1] == "login":
            return subprocess.CompletedProcess(args, 0, b"ChatGPT")
        prompt = kwargs["input"].decode()
        assert "SQLite" not in prompt and "experiment(papers" not in prompt
        assert "No external data or packages" not in prompt
        if stage in ("draft", "review", "revise"):
            assert "same training protocol" in prompt and "independence of the evaluation" in prompt
            assert "completed local execution" in prompt and "without digits" in prompt
            assert ("parallel speedup" in prompt) == bool(gpu_count)
        else:
            assert "Offline Python guide" in prompt and "seed 42" in prompt and "held-out" in prompt
            assert ("TRAINING.restore" in prompt and "TRAINING.save" in prompt) == bool(gpu_count)
            assert ("TRAINING.parallelize" in prompt) == (gpu_count == 2)
            if gpu_count:
                assert "TRAINING.devices" in prompt and "small deterministic experiment" not in prompt
        if stage in ("experiment", "replicate"):
            assert "experiment(data_path, device)" in prompt
        if stage == "replicate":
            assert "different derivation" in prompt
        Path(args[args.index("--output-last-message") + 1]).write_text(json.dumps(answers[stage]), encoding="utf-8")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", simulate)
    for stage in ("design", "experiment", "replicate", "draft", "review", "revise"):
        assert model.ask(stage, context, folder) == answers[stage]

"""A bounded pilot, isolated prediction, independent scoring and no model on replay."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _basis_selection as planner
import _experiment_choice as model
import autoresearch
import basis_selection as selection
import convergence
import research
import three_body_convergence

TWO = "--mu 1 --inverse=-1 --r-min 0.5 --r-max 5 --energy-tol 1e-4 --radius-tol 1e-3 --length-unit PRIVATE".split()
THREE = ("--m1 1 --m2 1 --m3 2 --square12 0.5 --square13 1 --square23 1 --r-min 0.1 --r-max 5 "
         "--energy-tol 0.01 --distance-tol 0.02 --max-basis 30").split()


def make(path, bodies):
    assert research.main(["init", str(path), "--question", "PRIVATE question"]) == 0
    script, args = (convergence, TWO) if bodies == 2 else (three_body_convergence, THREE)
    assert script.main(["run", str(path), *args]) == 0
    return path / script.STATE


def fake(task, observation, choices, quantities, project):
    assert len(observation["pilot"]) == 2
    assert set(observation) == {"bodies", "problem", "settings", "r_min", "r_max", "tolerance", "pilot"}
    assert "PRIVATE" not in json.dumps(observation)
    assert "reference" not in json.dumps(observation)
    return ({"choice": "balanced", "quantity": "energy", "direction": "lower", "reason": "관측 거리에 맞춘다."},
            {"cli_version": "test", "usage": {"input_tokens": 123, "output_tokens": 9}})


def no_request(*args, **kwargs):
    raise AssertionError("Unexpected model request")


@pytest.mark.parametrize("bodies", [2, 3])
def test_selection_uses_measurements_and_replays_without_a_request(bodies, tmp_path, monkeypatch):
    project = tmp_path / "선택 실험"
    src = make(project, bodies)
    original = src.read_bytes()
    monkeypatch.setattr(model, "ask", fake)
    report = selection.compare(project, bodies, allow_codex=True)
    result = report["results"]
    assert list(result) == ["baseline", "rule", "codex"]
    proposed = result["codex"]
    assert proposed["calculations"][:2] == result["baseline"]["calculations"][:2]
    assert proposed["decision"]["choice"] == "balanced"
    assert proposed["calculations"][2]["r_min"] == proposed["choices"]["balanced"]["r_min"]
    assert report["reference"]["energy"] == pytest.approx(-0.5 if bodies == 2 else 6.0)
    for entry in result.values():
        assert entry["cost"]["solves"] == len(entry["calculations"])
        assert 2 <= entry["cost"]["solves"] <= (60 if bodies == 2 else 40)
        for q in entry["quantities"].values():
            if q["verdict"] == "converged":
                assert len(q["evidence"]["compared"]) == bodies + 1
                assert q["error_estimate"] <= q["tolerance"]
    monkeypatch.setattr(model, "ask", no_request)
    path = project / selection.FILES[bodies]
    data = path.read_bytes()
    replay = selection.compare(project, bodies, verify=True)
    assert replay["results"] == result and path.read_bytes() == data and src.read_bytes() == original
    with pytest.raises(FileExistsError):
        selection.compare(project, bodies, allow_codex=True)
    edited = json.loads(data)
    edited["results"]["codex"]["quantities"]["energy"]["value"] += 1
    edited.pop("record_sha256")
    edited["record_sha256"] = autoresearch.digest(edited)
    path.write_text(json.dumps(edited), encoding="utf-8")
    with pytest.raises(ValueError, match="다시 계산한"):
        selection.compare(project, bodies, verify=True)


@pytest.mark.parametrize("bodies", [2, 3])
def test_keep_reuses_pilot_and_keeps_the_full_strict_checks(bodies, tmp_path):
    path = make(tmp_path, bodies)
    case = selection._case(bodies, json.loads(path.read_bytes())["input"])
    answer = {"choice": "keep", "reason": "그대로 확인한다.", "quantity": "energy", "direction": "within"}
    kept, _ = planner.trial(case, "codex", recorded=answer)
    reference, _ = planner.trial(case, "baseline")
    assert {k: kept[k] for k in reference} == reference


def test_local_default_and_changed_source_are_safe(tmp_path, monkeypatch):
    monkeypatch.setattr(model, "ask", no_request)
    path = make(tmp_path, 2)
    with pytest.raises(ValueError, match="변경"):
        selection.compare(tmp_path, 2, expected_source="0" * 64, allow_codex=True)
    report = selection.compare(tmp_path, 2, expected_source=hashlib.sha256(path.read_bytes()).hexdigest())
    assert set(report["results"]) == {"baseline", "rule"}
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="달라"):
        selection.compare(tmp_path, 2, verify=True)


def test_console_error_keeps_korean_portable(tmp_path, capsys):
    assert selection.main(["verify", str(tmp_path), "--bodies", "2"]) == 2
    error = capsys.readouterr().err
    assert error.isascii() and "연구 폴더" in json.loads(error)["error"]


def test_bad_inputs_never_reach_the_agent(tmp_path, monkeypatch):
    monkeypatch.setattr(model, "ask", no_request)
    path = make(tmp_path, 3)
    data = json.loads(path.read_bytes())
    data["input"]["settings"]["seed"] = "user text"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="시드"):
        selection.compare(tmp_path, 3, allow_codex=True)
    assert not (tmp_path / selection.FILES[3]).exists()


@pytest.mark.parametrize("changes", [{"choice": "custom"}, {"quantity": "path"}, {"direction": "unknown"},
                                     {"code": "import sys"}, {"reason": "a@b.com"}, {"reason": "not\nplain"}])
def test_closed_choice_schema(changes):
    with pytest.raises(ValueError):
        model.validate({"choice": "keep", "reason": "ok", "quantity": "energy",
                        "direction": "lower", **changes}, ["keep"], ["energy"])


def test_one_account_only_request_and_usage(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    monkeypatch.setattr(model, "prepare_agent", lambda *a, **kw: {"path": "codex", "version": "test"})
    monkeypatch.setattr(model, "check_login", lambda *a, **kw: None)
    calls = []

    def run(cmd, **options):
        calls.append(cmd)
        assert "--ephemeral" in cmd and "--no-subagents" in cmd and "read-only" in cmd
        assert "--ignore-user-config" in cmd and "--json" in cmd
        assert "OPENAI_API_KEY" not in options["env"] and options["cwd"] != tmp_path
        assert str(tmp_path).encode() not in options["input"]
        Path(cmd[cmd.index("--output-last-message") + 1]).write_text(json.dumps({
            "choice": "keep", "quantity": "energy", "direction": "lower", "reason": "ok"}), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, b'{"type":"turn.completed","usage":{"input_tokens":34}}')

    monkeypatch.setattr(model.subprocess, "run", run)
    answer, usage = model.ask("choose", {}, {"keep": {}}, {"energy": 1}, tmp_path)
    assert len(calls) == 1 and answer["choice"] == "keep" and usage["usage"] == {"input_tokens": 34}


def test_benchmark_freezes_sources_and_caps_requests_before_starting(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "dev" / "benchmark"))
    import selection as bench

    cases = list(bench.problems())
    assert len(cases) == bench.COUNT == 20
    monkeypatch.setattr(bench, "COUNT", 2)
    monkeypatch.setattr(bench, "problems", lambda: iter(cases[:2]))
    monkeypatch.setattr(model, "ask", no_request)
    bench.prepare(tmp_path)
    with pytest.raises(ValueError, match="max-requests"):
        bench.run(tmp_path, True, 1)
    assert not list(tmp_path.glob("*/*-selection.json"))
    bench.run(tmp_path, False, None)
    summary = bench.verify(tmp_path)
    assert set(summary["totals"][2]) == {"baseline", "rule", "full_basis", "first_small_change"}
    assert summary["totals"][2]["baseline"]["correct"] == 4
    (tmp_path / "case-02" / selection.SOURCES[2]).write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="Changed source"):
        bench.run(tmp_path, True, 2)


def test_local_comparison_uses_the_original_problems_and_references(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "dev" / "benchmark"))
    monkeypatch.setattr(model, "ask", no_request)
    import selection_local as local

    # A Coulomb case where stopping at the first small change misses a large radius error.
    case = list(local.two_body.cases("final"))[40]
    row = local.evaluate((2, 40, case))
    assert row["index"] == row["problem"] == 41 and row["family"] == "coulomb"
    assert row["baseline"]["correct"] == 2 and row["baseline"]["solves"] == 16
    assert row["choice"] in planner.LABELS
    # A literature case with no independent reference for the electron-electron distance.
    cases = list(local.three_body.cases("final"))
    row = local.evaluate((3, 1, cases[1]))
    assert row["problem"] == 1 and row["index"] == 2 and row["family"] == "ion"
    for key in ("baseline", "rule"):
        assert row[key]["no_reference"] == 1
        assert sum(row[key].get(outcome, 0) for outcome in
                   ("correct", "false_convergence", "unclaimed_but_within", "unclaimed_and_off")) == 3

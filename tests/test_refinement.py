"""Follow-up requests and choices must respect the user's authorization and numerical evidence."""

import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _refinement as engine
import autoresearch
import convergence
import refinement
import research
import three_body_convergence


def make(project, bodies=2, budget=24):
    assert research.main(["init", str(project), "--question", "PRIVATE question"]) == 0
    if bodies == 2:
        script = convergence
        args = ("--mu 1 --square 0.5 --level 1 --r-min .02 --r-max 35 --energy-tol 1e-4 "
                f"--radius-tol 1e-3 --max-basis {budget}").split()
    else:
        script = three_body_convergence
        args = ("--m1 1 --m2 1 --m3 2 --square12 0.5 --square13 1 --square23 1 --r-min .1 --r-max 5 "
                "--energy-tol .01 --distance-tol .02 --max-basis 30").split()
    assert script.main(["run", str(project), *args, "--length-unit", "PRIVATE"]) == 0
    return project / script.STATE


def forbidden(*args, **kwargs):
    pytest.fail("Unexpected external request")


@pytest.mark.parametrize("bodies", (2, 3))
def test_replay_and_immutable_source(bodies, tmp_path, monkeypatch):
    path = make(tmp_path, bodies)
    original = path.read_bytes()
    monkeypatch.setattr(engine.choice, "ask", forbidden)
    report = refinement.study(tmp_path, bodies)
    rows = report["attempts"]
    assert 1 <= len(rows) <= 3
    assert report["gate"] == "local" and report["wait_ns"] == 0
    assert len({tuple(a["bounds"].values()) for a in rows}) == len(rows)
    for a in rows:
        assert 0 < a["cost"]["solves"] <= (60 if bodies == 2 else 40)
        for name, q in a["quantities"].items():
            assert q["tolerance"] == rows[0]["quantities"][name]["tolerance"]
    if bodies == 2:
        assert not engine.passed(rows[0]["quantities"])
        assert report["selected"] == 1 and report["stop"] == "resolved" and len(rows) == 2
        assert engine.passed(rows[1]["quantities"]) == {"energy", "rms_radius"}
    result = tmp_path / refinement.FILES[bodies]
    saved = result.read_bytes()
    assert refinement.study(tmp_path, bodies, verify=True) == report
    assert result.read_bytes() == saved and path.read_bytes() == original
    with pytest.raises(FileExistsError):
        refinement.study(tmp_path, bodies, allow_codex=True)
    record = json.loads(saved)
    record["report"]["attempts"][0]["quantities"]["energy"]["value"] += 1
    del record["record_sha256"]
    record["record_sha256"] = autoresearch.digest(record)
    result.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError, match="다시 계산한"):
        refinement.study(tmp_path, bodies, verify=True)


def test_one_retry_is_a_hard_limit(tmp_path, monkeypatch):
    make(tmp_path, budget=6)
    monkeypatch.setattr(engine.choice, "ask", forbidden)
    with pytest.raises(ValueError, match="두 번째"):
        refinement.study(tmp_path, 2, rounds=1, allow_codex=True)
    report = refinement.study(tmp_path, 2, rounds=1)
    assert report["stop"] == "limit" and len(report["attempts"]) == 2


@pytest.mark.parametrize("duration", (engine.WAIT_NS - 1, engine.WAIT_NS))
def test_one_explicit_request_only_after_a_slow_unsuccessful_retry(duration, tmp_path, monkeypatch):
    source = make(tmp_path, budget=6)
    actual = engine.basis.trial
    calls = []

    def controlled(case, method):
        result, timing = actual(case, method)
        timing["elapsed_ns"] = duration
        return result, timing

    def answer(task, observation, options, quantities, project):
        assert project == tmp_path and len(observation["pilot"]) == 2
        assert "PRIVATE" not in json.dumps(observation)
        assert "reference" not in observation and "keep" not in options
        calls.append(observation)
        return ({"choice": next(iter(options)), "quantity": "energy", "direction": "within", "reason": "폭을 조정한다."},
                {"usage": {"output_tokens": 12}})

    monkeypatch.setattr(engine.basis, "trial", controlled)
    monkeypatch.setattr(engine.choice, "ask", answer)
    with pytest.raises(ValueError, match="변경"):
        refinement.study(tmp_path, 2, allow_codex=True, expected_source="0" * 64)
    assert not calls
    report = refinement.study(tmp_path, 2, allow_codex=True)
    assert len(calls) == int(duration >= engine.WAIT_NS)
    assert report["gate"] == ("asked" if calls else "fast")
    assert len(report["attempts"]) == 3 and report["stop"] == "limit"
    monkeypatch.setattr(engine.choice, "ask", forbidden)
    monkeypatch.setattr(engine.basis, "trial", actual)
    assert refinement.study(tmp_path, 2, verify=True) == report
    source.write_bytes(source.read_bytes() + b" ")
    with pytest.raises(ValueError, match="달라졌습니다"):
        refinement.study(tmp_path, 2, verify=True)


def test_already_resolved_does_no_extra_work_or_request(tmp_path, monkeypatch):
    assert research.main(["init", str(tmp_path), "--question", "ready"]) == 0
    assert convergence.main(["run", str(tmp_path), "--mu", "1", "--inverse=-1", "--r-min", ".1",
                             "--r-max", "8", "--energy-tol", ".01", "--radius-tol", ".01"]) == 0
    monkeypatch.setattr(engine.choice, "ask", forbidden)
    report = refinement.study(tmp_path, 2, allow_codex=True)
    assert report["stop"] == "resolved" and report["gate"] == "unneeded" and len(report["attempts"]) == 1


def test_no_attractive_or_confining_pair_for_one_particle_stops_retries(tmp_path, monkeypatch):
    assert research.main(["init", str(tmp_path), "--question", "세 번째 입자"]) == 0
    args = ("--m1 1 --m2 1 --m3 2 --inverse12=-1 --inverse13=.5 --inverse23=.5 --r-min .1 --r-max 5 "
            "--energy-tol .001 --distance-tol .01 --max-basis 30").split()
    assert three_body_convergence.main(["run", str(tmp_path), *args]) == 0
    monkeypatch.setattr(engine.choice, "ask", forbidden)
    report = refinement.study(tmp_path, 3, allow_codex=True)
    assert report["stop"] == "free_particle" and len(report["attempts"]) == 1


def test_no_mixing_of_trials_and_incompatible_results_trigger_review():
    def trial(e, r, passed):
        return {"quantities": {k: {"value": v, "tolerance": .01, "evidence": {"roundoff": 1e-8},
                                   "verdict": "converged" if k in passed else "inconclusive"}
                               for k, v in (("energy", e), ("radius", r))}}

    initial = trial(1, 1, ["radius"])
    partial = trial(1, 1, ["energy"])
    assert engine.select([initial, partial]) == (0, set())
    improved = trial(1, 1.001, ["energy", "radius"])
    assert engine.select([initial, partial, improved]) == (2, set())
    different = trial(1, 1.04, ["energy", "radius"])
    assert engine.select([initial, different]) == (0, {"radius"})
    lower_bound = trial(.95, 1, [])
    assert engine.select([improved, lower_bound]) == (0, {"energy"})


def test_benchmark_keeps_costs_and_scores_separate(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "dev" / "benchmark"))
    import refinement_local as bench

    monkeypatch.setattr(engine.choice, "ask", forbidden)
    inputs = list(bench.cases())
    assert len(inputs) == 192 and inputs == list(bench.cases())
    _, row = bench.evaluate(inputs[3])
    strict, _, once, twice, fixed = row["scores"].values()
    assert strict["solves"] <= once["solves"] <= twice["solves"]
    assert fixed["solves"] >= strict["solves"]
    for result in row["scores"].values():
        assert sum(result.get(key, 0) for key in
                   ("correct", "false", "not_converged", "inconclusive", "uncertain", "conflict")) == 2

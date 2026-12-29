"""Run a local model on the same candidates as fixed selection, without breaking old comparisons."""
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _basis_policy as policy
import _experiment_choice as api
import autoresearch
import basis_policy as command
import basis_selection
import convergence
import research
import three_body_convergence


def study(path, bodies):
    assert research.main(["init", str(path), "--question", "PRIVATE question"]) == 0
    executable, argv = ((convergence, "--mu 1 --inverse=-1 --r-min 0.5 --r-max 5 --energy-tol 1e-4 --radius-tol 1e-3")
                        if bodies == 2 else (three_body_convergence,
                        "--m1 1 --m2 1 --m3 2 --square12 0.5 --square13 1 --square23 1 --r-min 0.1 --r-max 5 "
                        "--energy-tol 0.01 --distance-tol 0.02 --max-basis 30"))
    assert executable.main(["run", str(path), *argv.split(), "--length-unit", "PRIVATE"]) == 0
    source = path / executable.STATE
    case = basis_selection._case(bodies, json.loads(source.read_bytes())["input"])
    model = dict(format=policy.MODEL, bodies=bodies, choices=list(policy.CHOICES), fixed="keep",
                 cost_weight=0.25, examples=10, regimes=[policy._regime(case)], trees=[[0., .01, .02, .03, .04]])
    return source, case, model


@pytest.mark.parametrize("bodies", (2, 3))
def test_local_model_replay_respects_original_and_rejects_tamper(bodies, tmp_path, monkeypatch):
    source, case, model = study(tmp_path, bodies)
    raw = source.read_bytes()
    monkeypatch.setattr(api, "ask", lambda *a: pytest.fail("unexpected request"))
    doc = command.compare(tmp_path, bodies, model=model)
    assert set(doc["results"]) == {"baseline", "rule", "fixed", "learned"}
    fixed, trained = doc["results"]["fixed"], doc["results"]["learned"]
    assert fixed["calculations"] == doc["results"]["baseline"]["calculations"]
    assert trained["decision"]["choice"] == "wide"
    assert trained["quantities"] == policy.trial(case, model, "learned")[0]["quantities"]
    assert set(trained["choices"]) == set(doc["results"]["rule"]["choices"])
    with pytest.raises(FileExistsError):
        command.compare(tmp_path, bodies, model=model)
    file = tmp_path / basis_selection.FILES[bodies]
    before = file.read_bytes()
    command.compare(tmp_path, bodies, verify=True)
    assert file.read_bytes() == before and source.read_bytes() == raw
    report = json.loads(before)
    report["results"]["learned"]["decision"]["choice"] = "keep"
    report.pop("record_sha256")
    report["record_sha256"] = autoresearch.digest(report)
    file.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(ValueError, match="재현"):
        command.compare(tmp_path, bodies, verify=True)


def test_model_is_data_only_and_fails_closed(tmp_path):
    src, case, model = study(tmp_path, 2)
    with pytest.raises(ValueError, match="원본"):
        command.compare(tmp_path, 2, model=model, source_sha256="0"*64)
    for bad in [{"weights":"run"}, {"fixed":"unlisted"}, {"trees":[[float("nan")]*5]},
                {"trees":[[15, 1, [0]*5, [0]*5]]}, {"bodies":3}, {"trees":[]}, {"regimes":[[]]}]:
        with pytest.raises(ValueError):
            policy.validate({**model, **bad}, 2)
    with pytest.raises(ValueError, match="학습에 없는"):
        policy.trial({**case, "settings":{"max_basis":21}}, model, "learned")
    assert not (tmp_path / basis_selection.FILES[2]).exists()
    file = tmp_path / "weights.json"
    file.write_text(json.dumps(model), encoding="utf-8")
    assert command.main(["solve", str(src), "--model", str(file), "--bodies", "2"]) == 0
    assert command.main(["--fast", "solve", str(src), "--model", str(file), "--bodies", "2"]) == 2


def test_probe_constrains_target_and_never_requests_on_verify(tmp_path, monkeypatch):
    _, case, model = study(tmp_path, 2)
    calls = []

    def ask(task, observation, options, permitted, project):
        calls.append(True)
        assert project == tmp_path
        assert "PRIVATE" not in json.dumps(observation)
        assert "reference" not in observation
        a, b = observation["pilot"]
        largest = max(case["tolerance"],key=lambda k:abs(b[k]-a[k])/case["tolerance"][k])
        assert list(permitted) == [largest] == [observation["target"]]
        return {"choice":"longer", "direction":"within", "reason":"점검", "quantity":largest}, {}
    monkeypatch.setattr(api, "ask", ask)
    decisive = {**model, "trees":[[0.,0.,0.,0.,1.]]}
    assert policy.probe(case, decisive) is None
    stable = {**case, "tolerance":{"energy":10.,"rms_radius":10.}}
    assert policy.probe(stable, model) is None
    command.compare(tmp_path, 2, model=model, probe=True)
    command.compare(tmp_path, 2, verify=True)
    assert len(calls) == 1
    path = tmp_path / basis_selection.FILES[2]
    saved = json.loads(path.read_bytes())
    saved["results"].pop("codex")
    saved.pop("record_sha256")
    saved["record_sha256"] = autoresearch.digest(saved)
    path.write_text(json.dumps(saved),encoding="utf-8")
    with pytest.raises(ValueError, match="허용"):
        command.compare(tmp_path, 2, verify=True)
    assert len(calls) == 1


def test_fit_is_portable_and_uses_real_elapsed_cost(tmp_path):
    pytest.importorskip("sklearn")
    _, case, _ = study(tmp_path, 2)
    pilot = policy.basis.pilot(case).rows
    flops = {k:dict(ns=10 if k=="wide" else 1000,score={"correct":2}) for k in policy.CHOICES}
    examples = [dict(case=case, pilot=pilot, arms=flops) for _ in range(5)]
    model = policy.train(examples, cost_weight=.5, leaf=1, trees=2)
    scores = policy.rank(case, pilot, json.loads(json.dumps(model)))
    assert max(scores, key=scores.get) == model["fixed"] == "wide"
    flops["wide"]["score"] = {"correct":1, "false":1}
    assert policy.train(examples, cost_weight=.5, leaf=1, trees=2)["fixed"] != "wide"

"""Policy-independent checks of budget, replay and held results."""
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "dev")]
import _basis_budget as budget
import _basis_retry as retry
import _experiment_choice as agent
import autoresearch
import basis_queue as queue
from basis_queue_example import create


@pytest.mark.parametrize("bodies", (2, 3))
def test_batch_and_replay_are_local_and_preserve_inputs(bodies, tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "ask", lambda *args: pytest.fail("model request"))
    create(tmp_path, bodies)
    p = tmp_path / "inputs/02.json"
    doc = json.loads(p.read_bytes())
    doc["question"] = "PRIVATE data"
    p.write_text(json.dumps(doc), encoding="utf8")
    original = p.read_bytes()
    out = queue.execute(tmp_path, bodies, limit_ns=60_000_000_000)
    summary = queue.summary(out["result"])
    assert summary["retried"] == summary["count"] == 2
    assert summary["elapsed_ns"] > summary["extra_ns"] > 0
    for row in out["result"]["rows"]:
        assert row["retry"]["seed"] == (9 if bodies == 3 else None)
        assert row["offer"]["gain"] == pytest.approx(sum(row["offer"]["probability"].values()))
        assert row["offer"]["rate"] == pytest.approx(row["offer"]["gain"] / .15)
        assert row["first"]["choices"]["keep"] != row["retry"]["bounds"]
    with pytest.raises(FileExistsError):
        queue.execute(tmp_path, bodies)
    assert queue.execute(tmp_path, bodies, verify=True) == out
    assert p.read_bytes() == original
    assert "PRIVATE" not in json.dumps(out) and "PRIVATE" not in queue.table(out)
    p.write_bytes(original + b" ")
    with pytest.raises(ValueError, match="달라"):
        queue.execute(tmp_path, bodies, verify=True)
    p.write_bytes(original)
    out["result"]["rows"][0]["offer"]["rate"] += .2
    out.pop("record_sha256")
    out["record_sha256"] = autoresearch.digest(out)
    (tmp_path / queue.REPORT).write_text(json.dumps(out), encoding="utf8")
    with pytest.raises(ValueError, match="재현"):
        queue.execute(tmp_path, bodies, verify=True)


@pytest.mark.parametrize("order", budget.ORDERS)
def test_cli_replays_the_explicit_batch_order(tmp_path, order, capsys):
    create(tmp_path, 2)
    target = [str(tmp_path), "--bodies", "2"]
    assert queue.main(["run", *target, "--order", order, "--budget-seconds", "5"]) == 0
    saved = json.loads(capsys.readouterr().out)
    raw = (tmp_path / queue.REPORT).read_bytes()
    batch = json.loads(raw)["result"]
    assert batch["mode"] == order
    assert batch["attempted"] == budget.order(batch["rows"], order)[:saved["retried"]]
    assert queue.main(["verify", *target]) == 0
    checked = json.loads(capsys.readouterr().out)
    assert checked["verified"] and checked["file_sha256"] == saved["file_sha256"]
    assert f"추가 검산 순서 `{order}`" in checked["markdown"]
    assert (tmp_path / queue.REPORT).read_bytes() == raw


def test_threshold_zero_time_overrun_and_order(tmp_path):
    model = create(tmp_path, 2)
    _, cases, _ = queue.inputs(tmp_path, 2)
    assert not queue.run(cases, model, 0, "input")["attempted"]
    assert not queue.run(cases, {**model, "min_rate": 10.}, 10**9, "rate")["attempted"]
    delayed = queue.run(cases, model, 1, "change")
    i, = delayed["attempted"]
    assert delayed["extra_ns"] > 1 and delayed["rows"][i]["late"]
    assert not delayed["rows"][i]["selected"] and "넘겨" in queue.table(
        dict(bodies=2, result=delayed, record_sha256="x", model_sha256="y"))
    assert queue.run(cases, model, 1, "change", saved=delayed) == delayed
    inputs = [{"offer": dict(change=v, rate=r, eligible=e)}
              for v, r, e in [(1, 3, True), (2, 6, True), (4, 3, True), (100, 100, False)]]
    inputs.append({"offer": None})
    assert [budget.order(inputs, k) for k in budget.ORDERS] == [[0, 1, 2], [2, 1, 0], [1, 0, 2]]


def test_unresolved_or_conflicting_energy_never_enters_table(tmp_path):
    create(tmp_path, 2)
    model, cases, _ = queue.inputs(tmp_path, 2)
    state = queue.run(cases[:1], model, 60_000_000_000, "rate")
    row = state["rows"][0]
    a = row["first"]["quantities"]["energy"]
    b = row["retry"]["quantities"]["energy"]
    a.update(value=-1., verdict="converged", interval=[-1., -1.])
    b.update(value=-2., verdict="converged", interval=[-2., -2.])
    decision = retry.select(row["first"], row["retry"])
    assert decision["conflicts"] == ["energy"] and decision["selected"] == 0
    row.update(selected=0, conflicts=decision["conflicts"])
    assert queue.final(row)["energy"]["interval"] is None
    assert "에너지 | 수렴 | 충돌 | —" in queue.table(
        dict(bodies=2, result=state, record_sha256="x", model_sha256="y"))


def test_refuse_bad_costs_nonstandard_settings_and_unseen_regime(tmp_path):
    model = create(tmp_path, 2)
    for bad in ({"trees": [[1., .1, 0.]]}, {"min_rate": float("nan")}, {"trees": [[2., .1, 1.]]},
                {"trees": [[37, 1, [.2, .3, 1.], [.4, .5, 2.]]]}, {"method": "agent"}):
        with pytest.raises(ValueError):
            budget.validate({**model, **bad}, 2)
    p = tmp_path / "inputs/01.json"
    case = json.loads(p.read_bytes())
    for cfg in (dict(max_basis=13), dict(max_basis=12, safety=.1)):
        p.write_text(json.dumps({**case, "settings": cfg}), encoding="utf8")
        with pytest.raises(ValueError):
            queue.execute(tmp_path, 2)
        assert not (tmp_path / queue.REPORT).exists()


def test_fit_cost_and_outcomes_without_solver_labels_at_prediction(tmp_path):
    pytest.importorskip("sklearn")
    model = create(tmp_path, 2)
    _, cases, _ = queue.inputs(tmp_path, 2)
    records = []
    for case in cases:
        first = budget.begin(case, model)["first"]
        pilot = [{n: row[n] for n in case["tolerance"]} for row in budget.basis.pilot(case).rows]
        solved = retry.held(first)
        arms = {k: dict(ns=1000000 if k == "wide" else 10000000, resolved=solved, bad=0)
                for k in retry.alternatives(first)}
        records.append(dict(case=case, pilot=pilot, first=first, arms=arms))
    path = tmp_path / "examples.jsonl"
    path.write_text("\n".join(map(json.dumps, records)), encoding="utf8")
    initial = tmp_path / "first.json"
    initial.write_text(json.dumps(model["initial"]), encoding="utf8")
    fitted = tmp_path / "new.json"
    assert queue.main(["fit", str(path), "--bodies", "2", "--initial", str(initial),
                       "--method", "learned", "--leaf", "1", "--min-rate", "0", "--output", str(fitted)]) == 0
    new = json.loads(fitted.read_bytes())
    assert budget.begin(cases[0], new)["offer"]["choice"] == "wide"
    records[0]["arms"]["wide"]["resolved"] = ["unknown"]
    with pytest.raises(ValueError):
        budget.train(model["initial"], "learned", records, leaf=1)

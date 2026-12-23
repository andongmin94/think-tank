"""Test thresholds independently of basis growth and the convergence classifier."""
import json
import math
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import dissociation as d
import refinement
import research
import three_body_convergence as three


def model(inverse=(1, -2, -2), masses=(1, 1, None), linear=(0, 0, 0), square=(0, 0, 0)):
    return {"masses": list(masses), "potentials": {
        k: {"inverse": inverse[i], "linear": linear[i], "square": square[i]} for i, k in enumerate(d.PAIRS)
    }}


def test_helium_has_two_equal_open_channels_and_a_free_continuum():
    answer = d.compare(model(), -2.90, 0.001, True)
    assert [c["energy"] for c in answer["channels"]] == [0., -2., -2.]
    assert answer["threshold"] == -2 and answer["status"] == "below"
    assert answer["upper"] == pytest.approx(-2.899) and answer["gap"] == pytest.approx(0.899)


AU = {"energy": "Eh", "distance": "a₀"}
VALUES = {"energy": [-0.527699605, 0.001], "rms_r12": [5.01651336, 0.02],
          "rms_r13": [3.450867287, 0.02], "rms_r23": [3.450867287, 0.02]}


@pytest.mark.parametrize(("z", "dot"), [(1, -0.687312967569), (2, -0.064736661398),
                                        (3, -0.017253390330), (4, -0.006905947040)])
def test_published_squared_separation_agrees_with_independent_drake_dot_product(z, dot):
    # Table 11.6 also gives <r1 dot r2>. The electron-nuclear values come
    # from another paper. This catches misread exponents, columns and labels.
    result = d.literature(model((1, -z, -z)), AU, VALUES)["checks"]
    ee, en = (result[name]["reference"] for name in ("rms_r12", "rms_r13"))
    assert abs(ee**2 - 2*(en**2 - dot)) < (1e-10 if z == 1 else 3e-12)


def test_paper_values_are_postchecks_and_do_not_change_the_precision_verdict():
    p = model((1, -1, -1))
    info = d.compare(p, VALUES["energy"][0], 1e-12, False, AU, VALUES)
    assert info["status"] == "upper_only"
    assert all(row["within"] for row in info["literature"]["checks"].values())
    assert info["literature"]["checks"]["rms_r12"]["reference"] == pytest.approx(5.02016187899)
    swapped = d.literature(model((-1, -1, 1), (None, 1, 1)), AU, VALUES)["checks"]
    assert swapped["rms_r23"]["reference"] == pytest.approx(5.02016187899)
    assert swapped["rms_r12"]["within"] is False
    boundary = {**VALUES, "energy": [d.IONS[1][1], 1e-15]}
    assert d.literature(p, AU, boundary)["checks"]["energy"]["within"] is None


@pytest.mark.parametrize(("p", "units"), [
    (model(masses=(1, 1, 1836)), AU), (model(square=(0, 0, 1e-10)), AU),
    (model((1, -2, -1)), AU), (model((1, -5, -5)), AU), (model((0, -1, -1)), AU),
    (model(), {"energy": "eV", "distance": "a0"}), (model(), {"energy": "Eh", "distance": "nm"}),
])
def test_do_not_use_published_answers_outside_the_exact_model(p, units):
    assert d.literature(p, units, VALUES) is None


def test_lowest_accessible_pair_uses_both_finite_masses():
    # Reduced masses are 2/3, 3/4 and 6/5, respectively. The last channel is deepest.
    answer = d.compare(model((-1, -2, -2), (1, 2, 3)), -1.9, 1e-9, True)
    assert [c["energy"] for c in answer["channels"]] == pytest.approx([-1/3, -1.5, -2.4])
    assert answer["status"] == "inconclusive" and answer["threshold"] == pytest.approx(-2.4)


@pytest.mark.parametrize(("energy", "noise", "accepted", "status"), [
    (-2., 0, True, "inconclusive"), (-2.001, 0.002, True, "inconclusive"),
    (math.nextafter(-2., -3.), 0, True, "inconclusive"),
    (-2.9, 0, False, "upper_only"), (-2.9, None, True, "unresolved"),
    (-1.8, 0, True, "inconclusive"),
])
def test_no_claim_at_an_ambiguous_crossing(energy, noise, accepted, status):
    assert d.compare(model(), energy, noise, accepted)["status"] == status


def test_trial_upper_endpoint_does_not_certify_the_precision_of_hydrogen_anion():
    p = model((1, -1, -1))
    result = d.compare(p, -0.527699605, 2.2e-12, False)
    assert result["threshold"] == -0.5 and result["status"] == "upper_only"
    assert result["gap"] == pytest.approx(0.027699605)
    assert d.compare(p, -0.527699605, None, False)["gap"] is None


def test_only_unconfined_separations_are_candidates():
    # Pair 12 cannot be split, even in the presence of an attractive 13 potential.
    p = model((0, -3, 0), (1, 1, 2), square=(1, 0, 0))
    result = d.compare(p, 2.1, 1e-5, True)
    assert [c["kind"] for c in result["channels"]] == ["harmonic", "closed", "closed"]
    assert result["threshold"] == 3 and result["status"] == "below"
    p["potentials"]["23"]["linear"] = 1
    result = d.compare(p, 2.1, 1e-5, True)
    assert result["threshold"] is None and result["status"] == "confined"


def test_repulsive_continuum_and_mixed_channels():
    result = d.compare(model((1, 0, 0)), 0.005, 0, True)
    assert result["threshold"] == 0 and result["status"] == "inconclusive"
    result = d.compare(model(linear=(0, 1, 0)), -2.5, 0., True)
    assert result["threshold"] is None and result["status"] == "unsolved"


@pytest.mark.parametrize("problem", [model((1, 1, 0)), model((1, -1, 0)), model((0, 0, 1), square=(1, 0, 0))])
def test_impossible_energy_for_a_free_spectator_is_not_evidence_of_binding(problem):
    with pytest.raises(ValueError, match="인력이 없는데"):
        d.compare(problem, -5, 1e-8, True)


@pytest.mark.parametrize(("problem", "energy", "noise"), [
    (model(masses=(1, None, None)), -2.9, 0), (model(square=(-1, 0, 0)), -2.9, 0),
    (model(), math.nan, 0), (model(), -2., -0.1), (model(), -2., math.inf),
])
def test_invalid_numeric_inputs_are_refused(problem, energy, noise):
    with pytest.raises(ValueError):
        d.compare(problem, energy, noise, True)


def test_cli_values_and_verified_files_do_not_change_the_study(tmp_path, capsys):
    project = tmp_path / "3체 연구"
    assert research.main(["init", str(project), "--question", "검산 문제"]) == 0
    args = ("--m1 1 --m2 1 --m3 inf --inverse12 1 --inverse13 -2 --inverse23 -2 "
            "--r-min 0.05 --r-max 10 --energy-tol .03 --distance-tol .08 --max-basis 30 "
            "--energy-unit Eh --length-unit a₀").split()
    assert three.main(["run", str(project), *args]) == 0
    assert refinement.main(["run", str(project), "--bodies", "3", "--rounds", "1"]) == 0
    capsys.readouterr()
    before = {f: f.read_bytes() for f in project.iterdir()}
    assert d.main([str(project)]) == 0
    baseline = json.loads(capsys.readouterr().out)
    source = json.loads(before[project / three.STATE])
    q, = [v for v in source["quantities"] if v["id"] == "energy"]
    assert baseline["literature"]["ion"] == "He"
    info = {"problem": source["input"]["problem"], "energy": q["value"], "units": source["input"]["units"],
            "samples": {v["id"]: [v["value"], v["tolerance"]] for v in source["quantities"]},
            "roundoff": q["error"]["upper"]["value"], "converged": q["verdict"] == "converged"}
    assert d.main(["--values", json.dumps(info)]) == 0
    assert json.loads(capsys.readouterr().out) == baseline
    assert d.main([str(project), "--refined"]) == 0
    result = json.loads(capsys.readouterr().out)
    r = json.loads(before[project / refinement.FILES[3]])["report"]
    assert result["energy"] == r["attempts"][r["selected"]]["quantities"]["energy"]["value"]
    assert result["threshold"] == -2.
    assert result["literature"]["ion"] == "He"
    assert result["literature"]["checks"]["energy"]["absolute_difference"] == abs(result["energy"] - d.IONS[2][1])
    assert before == {f: f.read_bytes() for f in project.iterdir()}
    q["value"] = -12
    (project / three.STATE).write_text(json.dumps(source), encoding="utf-8")
    assert d.main([str(project)]) == d.main([str(project), "--refined"]) == 2

"""Compare the Gaussian two-body solver and its stopping rules with exact S states."""

import importlib.util
import json
import math
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _two_body as tb

spec = importlib.util.spec_from_file_location("two_body_benchmark", ROOT / "dev" / "benchmark" / "two_body.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


def judge(potential, level, low, high, method="strict", loose=1, **settings):
    problem, energy, length = bench.build(potential, level)
    tolerance = {"energy": 1e-4 * loose * energy, "rms_radius": 1e-3 * loose * length}
    result = tb.judge(problem, low * length, high * length, tolerance, method, **settings)
    # A judgement has to survive the same disk boundary as the app's files.
    result = json.loads(json.dumps(result, allow_nan=False))
    return result, bench.score(result, bench.exact(potential, level, energy, length))


def test_reference_airy_zeros_solve_the_airy_equation():
    def airy(x):
        f = f_term = 1.0
        g = g_term = x
        for k in range(1, 60):
            f_term *= x**3 / ((3 * k - 1) * (3 * k))
            g_term *= x**3 / ((3 * k) * (3 * k + 1))
            f, g = f + f_term, g + g_term
        return f / (3 ** (2 / 3) * math.gamma(2 / 3)) - g / (3 ** (1 / 3) * math.gamma(1 / 3))

    for zero in bench.AIRY:
        assert abs(airy(-zero)) < 1e-12
        assert airy(-zero - 1e-3) * airy(-zero + 1e-3) < 0


def test_matrix_elements_match_direct_radial_integrals():
    problem = {"mu": 0.7, "inverse": -1.3, "linear": 0.4, "square": 0.9, "level": 0}
    s, h, _, r2 = tb.matrices(problem, 0.8, 2.0, 2)
    a, b = 0.8**-2, 2.0**-2
    norm = (4 * a * b / math.pi**2) ** 0.75
    steps, width = 40000, 12.0

    def integral(weight):  # Simpson rule for 4 pi r² weight(r) phi_a phi_b
        total = math.fsum((1 if i in (0, steps) else 4 if i % 2 else 2) * weight(i * width / steps)
                          * math.exp(-(a + b) * (i * width / steps) ** 2) for i in range(steps + 1))
        return 4 * math.pi * norm * total * width / steps / 3

    assert s[0][1] == pytest.approx(integral(lambda r: r * r), rel=1e-10)
    assert r2[0][1] == pytest.approx(integral(lambda r: r**4), rel=1e-10)
    kinetic = integral(lambda r: 4 * a * b * r**4 / (2 * problem["mu"]))
    potential = integral(lambda r: problem["inverse"] * r + problem["linear"] * r**3 + problem["square"] * r**4)
    assert h[0][1] == pytest.approx(kinetic + potential, rel=1e-10)


@pytest.mark.parametrize("potential", bench.POTENTIALS)
@pytest.mark.parametrize("level", range(3))
def test_wide_basis_approaches_the_exact_state_from_above(potential, level):
    problem, energy, length = bench.build(potential, level, mu=1.7, strength=0.6)
    reference = bench.exact(potential, level, energy, length)
    high = 40 if potential == "coulomb" else 6
    row = tb.solve(problem, 0.1 * length, high * length, 22)
    assert -row["roundoff"]["energy"] <= row["energy"] - reference["energy"] < 1e-4 * energy
    assert row["rms_radius"] == pytest.approx(reference["rms_radius"], abs=3e-4 * length)


def test_short_width_range_gives_a_false_plateau_that_range_extension_rejects():
    for method in ("first_small_change", "full_basis"):
        result, score = judge("coulomb", 0, 0.5, 20, method)
        assert result["quantities"]["energy"]["verdict"] == "converged"
        assert score["energy"]["outcome"] == "false_convergence"
    result, score = judge("coulomb", 0, 0.5, 20)
    assert {s["outcome"] for s in score.values()} == {"correct"}
    assert any(row["r_min"] < 0.5 for row in result["calculations"])


def test_too_small_largest_width_is_a_false_plateau():
    result, score = judge("coulomb", 2, 1, 3, "full_basis")
    assert result["quantities"]["energy"]["verdict"] == "converged"
    assert score["energy"]["outcome"] == "false_convergence" and score["energy"]["error"] > 0.1
    result, score = judge("coulomb", 2, 1, 3)
    assert {s["outcome"] for s in score.values()} == {"correct"}
    assert result["calculations"][-1]["r_max"] > 3


def test_grid_reference_agrees_with_closed_forms_and_bounds_the_mixed_potential():
    for potential, level in (("linear", 1), ("oscillator", 2)):
        problem, energy, length = bench.build(potential, level, 1.3, 0.7)
        value, error = bench.grid_reference(problem, length)
        known = bench.exact(potential, level, energy, length)
        assert abs(value["energy"] - known["energy"]) < 1e-9 * energy and error["energy"] < 1e-9 * energy
        assert abs(value["rms_radius"] - known["rms_radius"]) < 1e-9 * length
    problem, energy, length = bench.build("cornell", 0, 1.3, 0.7, 1.0)
    value, error = bench.grid_reference(problem, length)
    row = tb.solve(problem, 0.04 * length, 8 * length, 24)
    assert -error["energy"] < row["energy"] - value["energy"] < 1e-5 * energy
    assert row["rms_radius"] == pytest.approx(value["rms_radius"], abs=1e-4 * length)


def test_guided_rule_agrees_at_lower_cost_when_the_first_range_is_too_narrow():
    guided, score = judge("coulomb", 2, 0.5, 2, "guided")
    plain, _ = judge("coulomb", 2, 0.5, 2, "range_checked")
    assert {s["outcome"] for s in score.values()} == {"correct"}
    assert guided["cost"]["cubic_work"] < 0.6 * plain["cost"]["cubic_work"]
    for q in guided["quantities"].values():  # The same three checks support the claim.
        assert set(q["evidence"]["compared"]) == set(tb.CHECKS)


def test_accidental_agreement_of_neighbouring_sizes_is_rejected():
    # At the basis limit the previous default claimed a radius that is off by 1.6 tolerances.
    old, score = judge("coulomb", 2, 0.01, 40.96, "range_checked")
    assert old["quantities"]["rms_radius"]["verdict"] == "converged"
    assert score["rms_radius"]["outcome"] == "false_convergence"
    # Below the limit the same accident fooled a rule that looks back only at the limit.
    for level, low, high, loose in ((2, 0.01, 40.96, 1), (1, 0.02209683700918046, 90.69446317344665, 100)):
        result, score = judge("coulomb", level, low, high, "strict", loose)
        assert "false_convergence" not in {s["outcome"] for s in score.values()}


def test_error_interval_is_an_estimate_that_can_miss():
    # Documented limit: the claim is right, but the error is larger than its estimate.
    result, score = judge("oscillator", 0, 0.003645564260612736, 0.03182645177202485, loose=3, max_basis=18)
    assert score["energy"]["outcome"] == "correct" and score["energy"]["interval_contains_reference"] is False
    assert result["quantities"]["energy"]["upper_end"] == "variational_bound"


def test_second_density_comparison_can_overturn_a_verdict():
    row = {"index": 3, "size": 16, "kept": 16, "energy": 1.0, "rms_radius": 2.0,
           "roundoff": {"energy": 0.0, "rms_radius": 0.0}}
    probes = {k: {**row, "index": i, "size": 18, "kept": 18} for i, k in enumerate(tb.CHECKS, 4)}
    earlier = {**row, "index": 2, "size": 14, "kept": 14, "rms_radius": 2.1}
    assert tb._verdict("rms_radius", row, probes, 0.01, 2.0)["verdict"] == "converged"
    found = tb._verdict("rms_radius", row, probes, 0.01, 2.0, earlier)
    assert found["verdict"] == "not_converged" and found["evidence"]["compared"]["density"] == 2
    assert tb._verdict("energy", row, probes, 0.01, 2.0, earlier)["verdict"] == "converged"


def test_too_wide_range_is_narrowed_only_for_a_lower_energy_bound():
    old, _ = judge("linear", 1, 0.05, 30, "range_checked")
    assert old["quantities"]["rms_radius"]["verdict"] == "inconclusive"
    result, score = judge("linear", 1, 0.05, 30)
    assert {s["outcome"] for s in score.values()} == {"correct"}
    final = result["calculations"][result["quantities"]["energy"]["evidence"]["calculation"] - 1]
    assert final["r_max"] / final["r_min"] < 200
    first = [r["energy"] for r in result["calculations"] if r["r_max"] / r["r_min"] > 590]
    assert first and final["energy"] < min(first)


def test_one_small_density_change_at_the_basis_limit_is_not_enough():
    # Sizes 22 and 24 happen to agree while the radius is still off by more than its tolerance.
    result, score = judge("coulomb", 2, 0.01, 0.04, "guided", scout=10)
    assert abs(score["rms_radius"]["error"]) > 1e-3
    assert result["quantities"]["rms_radius"]["verdict"] != "converged"


def test_radius_error_can_have_either_sign_but_energy_stays_above():
    signs = set()
    for low, high in ((0.1, 2), (0.05, 30), (0.5, 20)):
        result, score = judge("coulomb", 0, low, high, "full_basis")
        assert score["energy"]["error"] >= -result["quantities"]["energy"]["evidence"]["roundoff"]
        signs.add(score["rms_radius"]["error"] > 0)
    assert signs == {True, False}


def test_nearly_dependent_basis_is_reported_instead_of_trusted():
    problem = bench.build("coulomb", 0)[0]
    raw = tb.solve(problem, 0.5, 2, 20, cutoff=0)
    safe = tb.solve(problem, 0.5, 2, 20)
    assert raw["overlap_min"] < 1e-14 * raw["overlap_max"]
    assert raw["roundoff"]["rms_radius"] > 0.1 and safe["roundoff"]["rms_radius"] < 1e-6
    assert safe["kept"] < safe["size"]
    # With no useful basis limit left, added functions bring no independent direction.
    result, _ = judge("linear", 1, 0.5, 2, "range_checked")
    assert {q["verdict"] for q in result["quantities"].values()} == {"inconclusive"}
    assert all(q["interval"] is None for q in result["quantities"].values())
    # Keeping noise directions trips the roundoff check.
    result, _ = judge("coulomb", 0, 0.5, 0.8, overlap_cutoff=0.0, max_basis=12)
    assert result["quantities"]["rms_radius"]["verdict"] != "converged"


def test_quantities_and_costs_are_recorded_separately():
    result, _ = judge("linear", 1, 0.05, 30, "range_checked")
    assert [result["quantities"][k]["verdict"] for k in tb.QUANTITIES] == ["converged", "inconclusive"]
    energy = result["quantities"]["energy"]
    row = result["calculations"][energy["evidence"]["calculation"] - 1]
    assert row["energy"] == energy["value"]
    assert energy["interval"] == [energy["value"] - energy["error_estimate"], energy["value"] + energy["evidence"]["roundoff"]]
    assert result["cost"]["solves"] == len(result["calculations"])
    assert result["cost"]["cubic_work"] == sum(r["size"] ** 3 for r in result["calculations"])


def test_exhausted_budget_never_claims_convergence():
    for method in ("range_checked", "guided", "strict"):
        result, _ = judge("coulomb", 0, 0.5, 5, method, max_solves=11)
        assert result["cost"]["solves"] <= 11
        assert all(q["verdict"] != "converged" for q in result["quantities"].values())


def test_rules_hold_no_reference_values():
    source = Path(tb.__file__).read_text(encoding="utf-8")
    assert "2.338" not in source and "airy" not in source.lower() and "coulomb" not in source.lower()
    result, _ = judge("oscillator", 0, 0.5, 5)
    assert "reference" not in json.dumps(result)


@pytest.mark.parametrize("change", [
    {"mu": 0.0}, {"mu": math.nan}, {"inverse": 1.0}, {"linear": -1.0}, {"level": -1}, {"level": True},
])
def test_invalid_problems_are_rejected(change):
    problem = {**bench.build("coulomb", 0)[0], **change}
    with pytest.raises(ValueError):
        tb.judge(problem, 0.1, 10, bench.TOLERANCE)


def test_invalid_conditions_are_rejected():
    problem = bench.build("coulomb", 0)[0]
    for low, high, tolerance, settings in (
        (2, 1, bench.TOLERANCE, {}), (0.1, 10, {"energy": 1e-4}, {}),
        (0.1, 10, {**bench.TOLERANCE, "energy": 0}, {}), (0.1, 10, bench.TOLERANCE, {"unknown": 1}),
        (0.1, 10, bench.TOLERANCE, {"max_basis": 4}),
    ):
        with pytest.raises(ValueError):
            tb.judge(problem, low, high, tolerance, **settings)

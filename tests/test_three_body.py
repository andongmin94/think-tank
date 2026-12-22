"""Compare the correlated Gaussian three-body solver and its stopping rules with known ground states."""

from decimal import Decimal, localcontext
import importlib.util
import json
import math
from pathlib import Path
import random

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("three_body_benchmark", ROOT / "dev" / "benchmark" / "three_body.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)
tb = bench.tb


def solve(family, arguments, size, low=0.05, high=10, seed=1):
    energy, length = bench.units(family, arguments)
    problem, (reference, _) = bench.FAMILIES[family](*arguments)
    return tb.solve(problem, low * length, high * length, size, seed), reference, energy, length


def judge(case, method="strict", **settings):
    rows = {r["judgement"]["method"]: r for r in bench.evaluate(case, **settings)}
    # A judgement has to survive a disk boundary.
    return json.loads(json.dumps(rows[method] if method else rows, allow_nan=False))


def test_closed_form_of_the_springs_matches_the_textbook_case():
    # Three equal masses and springs: V = k * sum r² and both internal frequencies are sqrt(6 k / m).
    mass, k = 1.3, 0.7
    omega = math.sqrt(6 * k / mass)
    _, (answer, _) = bench.harmonic([mass] * 3, (k,) * 3)
    assert answer["energy"] == pytest.approx(3 * omega)
    for name in tb.DISTANCES:  # The virial theorem gives 3 k <r²> = E / 2.
        assert answer[name] ** 2 == pytest.approx(omega / (2 * k))
    # Two electrons in a trap of frequency 1/2 have the exact energy 2.
    assert bench.trap((1.0, 1.0), 0.5, 1.0)[1][0]["energy"] == pytest.approx(2, abs=1e-9)


@pytest.mark.parametrize(("family", "arguments", "energy_error", "distance_error"), [
    ("harmonic", ([1.0, 2.0, 3.0], (0.5, 1.0, 2.0)), 1e-3, 1e-3),
    ("harmonic", ([1.0, 1.0, 1.0], (1.0, 1.0, 1.0)), 1e-3, 1e-3),
    ("harmonic", ([0.6, 1.5, None], (1.5, 0.4, 1.0)), 1e-3, 1e-3),
    ("separable", (("linear", 1.0, 1.0, 0.0), ("cornell", 0.7, 1.4, 0.8)), 3e-3, 1e-2),
    ("trap", ((1.0, 1.0), 0.5, 1.0), 1e-3, 5e-3),
    ("trap", ((0.8, 1.6), 0.7, -1.0, 0.5), 2e-3, 5e-3),
])
def test_energies_and_distances_match_known_answers(family, arguments, energy_error, distance_error):
    row, reference, energy, length = solve(family, arguments, 60)
    assert 0 < row["energy"] - reference["energy"] < energy_error * energy
    for name in tb.DISTANCES:
        assert abs(row[name] - reference[name]) < distance_error * length


@pytest.mark.parametrize(("family", "argument", "high", "energy_error", "distance_error"), [
    ("ion", 2, 20, 3e-4, 5e-4), ("ion", 1, 40, 2e-4, 5e-3), ("unit_charges", 1, 30, 4e-5, None)])
def test_helium_and_the_negative_ions_match_published_values(family, argument, high, energy_error, distance_error):
    row, reference, _, _ = solve(family, (argument,), 100, high=high)
    assert 0 < row["energy"] - reference["energy"] < energy_error
    if distance_error:
        assert abs(row["rms_r13"] - reference["rms_r13"]) < distance_error
    assert row["rms_r13"] == pytest.approx(row["rms_r23"], rel=1e-9)  # Identical electrons


def test_identical_particles_are_found_from_the_problem():
    def images(*arguments):
        return len(tb.symmetry(bench.harmonic(*arguments)[0]))

    assert images([1.0, 1.0, 1.0], (1.0, 1.0, 1.0)) == 6
    assert images([1.0, 1.0, 2.0], (0.3, 1.0, 1.0)) == 2
    assert images([1.0, 1.0, 2.0], (0.3, 1.0, 1.1)) == 1  # Equal masses alone do not suffice.
    assert images([1.0, 1.2, 2.0], (1.0, 1.0, 1.0)) == 1


def test_matrix_elements_do_not_depend_on_the_labels():
    masses, springs, first, second = [1.0, 2.0, 3.0], (0.5, 1.0, 2.0), (0.7, 1.1, 1.9), (1.3, 0.8, 2.4)

    def element(order):
        moved = [tb.PAIRS.index(tuple(sorted((order[i], order[j])))) for i, j in tb.PAIRS]
        problem = bench.harmonic([masses[i] for i in order], [springs[k] for k in moved])[0]
        for name, k in zip(tb.PAIR_NAMES, moved, strict=True):
            problem["potentials"][name].update(inverse=(-1.0, 0.5, -0.2)[k], linear=(0.3, 0.0, 0.1)[k])
        h = tb._Hamiltonian(problem)
        s, e = h.column([h.function([first[k] for k in moved])], h.function([second[k] for k in moved]))
        return s[0], e[0]

    for order in ((1, 0, 2), (2, 1, 0), (1, 2, 0)):
        assert element(order) == pytest.approx(element((0, 1, 2)), rel=1e-13)


def test_nested_bases_never_raise_the_energy_or_cross_the_exact_value():
    problem, (reference, _) = bench.ion(2)
    basis = tb.Basis(tb._Hamiltonian(problem), 1e-10, 20)
    rng, last = random.Random(4), math.inf
    for _ in range(45):
        assert basis.add(lambda: tb.widths(rng, 0.05, 8))
        assert reference["energy"] < basis.energy <= last + 1e-12
        last = basis.energy


def test_rounding_estimate_covers_a_nearly_dependent_basis():
    problem = bench.harmonic([1.0, 2.0, None], (1.0, 1.0, 1.0))[0]
    basis, rng = tb.Basis(tb._Hamiltonian(problem), 1e-12, 20), random.Random(3)
    while len(basis.functions) < 40 and basis.add(lambda: tb.widths(rng, 0.8, 1.3)):
        pass
    row = basis.observe()
    assert row["overlap_pivot_min"] < 1e-7  # Close to singular, and reported
    with localcontext() as context:  # The same state in 40 digits
        context.prec = 40
        functions = [[Decimal(v) for v in f[:3]] for f, _ in basis.functions]

        def det(a):
            return a[1] * a[2] + a[0] * (a[1] + a[2])

        state = [Decimal(c) * (2 * det(a).sqrt()) * (2 * det(a).sqrt()).sqrt()
                 for c, a in zip(basis.state, functions, strict=True)]
        upper = lower = Decimal(0)
        for c, x in zip(state, functions, strict=True):
            for d, y in zip(state, functions, strict=True):
                p = [u + v for u, v in zip(x, y, strict=True)]
                q = [(p[1] + p[2]) / det(p), (p[0] + p[2]) / det(p), (p[0] + p[1]) / det(p)]
                overlap = c * d / (det(p) * det(p).sqrt())
                kinetic = (3 * (x[0] * y[0] * q[0] + x[1] * y[1] * q[1] + (x[0] * y[1] + x[1] * y[0]) * p[2] / det(p))
                           + Decimal("1.5") * (x[0] * y[0] * q[0] + x[2] * y[2] * q[2]
                                               + (x[0] * y[2] + x[2] * y[0]) * p[1] / det(p)))
                lower += overlap
                upper += overlap * (kinetic + Decimal("1.5") * sum(q))
        difference = abs(float(Decimal(basis.energy) - upper / lower))
    assert difference < row["roundoff"]["energy"] < 1e-3


def test_cutoff_stops_growth_and_withholds_convergence():
    problem = bench.harmonic([1.0, 1.0, 1.0], (1.0, 1.0, 1.0))[0]
    tolerance = dict.fromkeys(tb.QUANTITIES, 10.0)
    result = tb.judge(problem, 1.0, 1.1, tolerance, overlap_cutoff=1e-3, extend=1.01, trials=5, max_basis=40)
    assert all(row["rejected"] for row in result["calculations"] if row["size"] < row["requested"])
    assert {q["reason"]["code"] for q in result["quantities"].values()} == {"overlap"}


def test_strict_rule_accepts_a_good_case_with_all_its_evidence():
    record = judge(("harmonic", ([1.0, 2.0, 3.0], (0.5, 1.0, 2.0)), 0.2, 6, 1, 1))
    result = record["judgement"]
    assert {s["outcome"] for s in record["score"].values()} == {"correct"}
    assert {"grow", "longer", "shorter", "seed"} == {row["purpose"] for row in result["calculations"]}
    assert {row["seed"] for row in result["calculations"]} == {1, 2}
    for q in result["quantities"].values():
        assert set(q["evidence"]["changes"]) == set(tb.CHECKS)
        assert q["interval"][0] < q["value"] <= q["interval"][1]
    assert result["quantities"]["energy"]["upper_end"] == "variational_bound"


def test_strict_rule_withholds_the_plateaus_that_fool_the_simple_rules():
    # Development problems in which the largest basis agrees with the one before it at a wrong value.
    helium = judge(("ion", (2,), 0.1, 5, 13, 1), None)
    assert helium["full_basis"]["score"]["rms_r13"]["outcome"] == "false_convergence"
    assert helium["first_small_change"]["score"]["rms_r13"]["outcome"] == "false_convergence"
    assert helium["strict"]["judgement"]["quantities"]["rms_r13"]["verdict"] != "converged"


def test_an_escaping_particle_never_has_converged_distances():
    arguments = ((0.76, 0.95, 4.06), 0.66, 0.13)
    record = judge(("escape", arguments, 0.3, 3, 1, 10))
    for name in ("rms_r12", "rms_r23"):
        assert record["score"][name]["reference"] == "infinite"
        assert record["judgement"]["quantities"][name]["verdict"] == "not_converged"


def test_same_seed_repeats_and_a_calculation_limit_is_reported():
    problem = bench.harmonic([1.0, 1.0, 2.0], (1.0, 1.0, 1.0))[0]
    tolerance = dict.fromkeys(tb.QUANTITIES, 0.1)
    settings = {"max_basis": 30, "max_solves": 4, "seed": 7}
    first, again = (tb.judge(problem, 0.1, 4, tolerance, **settings) for _ in range(2))
    assert first == again
    assert first["cost"]["solves"] == 4 and first["conditions"]["seed"] == 7
    assert {q["reason"]["code"] for q in first["quantities"].values()} == {"budget"}
    assert {q["verdict"] for q in first["quantities"].values()} == {"inconclusive"}


@pytest.mark.parametrize("change", [
    {"masses": [1.0, 1.0]}, {"masses": [1.0, 0.0, 1.0]}, {"masses": [1.0, None, None]}, {"masses": [1.0, True, 1.0]},
    {"potentials": {}}, {"potentials": {n: bench.pair(linear=-1.0) for n in tb.PAIR_NAMES}},
    {"potentials": {n: bench.pair(inverse=math.nan) for n in tb.PAIR_NAMES}}])
def test_invalid_problems_are_rejected(change):
    problem = {**bench.ion(2)[0], **change}
    with pytest.raises(ValueError):
        tb.solve(problem, 0.1, 1, 5)


@pytest.mark.parametrize("change", [{"method": "unknown"}, {"r_max": 0.05}, {"max_basis": 12}, {"max_solves": 2},
                                    {"safety": 0.5}, {"tolerance": {"energy": 1.0}}])
def test_invalid_settings_are_rejected(change):
    settings = {"r_min": 0.1, "r_max": 5, "tolerance": dict.fromkeys(tb.QUANTITIES, 0.1), **change}
    with pytest.raises(ValueError):
        tb.judge(bench.ion(2)[0], **settings)


def test_rules_never_contain_an_answer():
    source = (ROOT / "scripts" / "_three_body.py").read_text(encoding="utf-8")
    assert not any(text in source for text in ("2.9037", "0.5277", "0.2620", "benchmark"))

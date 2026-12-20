"""Check adaptive decisions against independent analytical values."""

import json
import math
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _quadrature as q


def solve(question, atol=1e-5):
    assert q.matches(question)
    parameters = q.plan(question, atol)["parameters"]
    steps = []
    for i in range(1, 17):
        outcome = q.step(parameters, steps, atol)
        assert outcome["step"]["index"] == i
        # A step has to survive the same disk boundary as the UI.
        steps.append(json.loads(json.dumps(outcome["step"], allow_nan=False)))
        if outcome["status"] != "running":
            assert outcome["conclusion"]
            return outcome["status"], steps
    pytest.fail("did not stop in the test budget")


@pytest.mark.parametrize(("question", "target"), [
    ("integrate sin(x) from 0 to pi", 2),
    ("0부터 1까지 exp(-x*x) 적분", math.sqrt(math.pi) * math.erf(1) / 2),
    ("x²을 1에서 -1까지 적분해줘", -2 / 3),
    ("∫_0^1 x^2 dx", 1 / 3),
    ("integral of 1/(1 + x^2) on [0, 1]", math.pi / 4),
    ("cos(x)를 0부터 π/2까지 적분", 1),
    ("integrate sqrt(x) from 0 to 1", 2 / 3),
])
def test_numerical_integral(question, target):
    status, steps = solve(question)
    assert status == "completed"
    assert steps[-1]["method"] == "gauss5"
    assert steps[-1]["estimate"] == pytest.approx(target, abs=1e-5)
    assert steps[-1]["change"] <= 1e-5
    assert steps[-2]["change"] <= 1e-5


def test_independent_nodes_reject_false_plateau():
    status, steps = solve("integrate cos(32*pi*x) from 0 to 1")
    assert [s["estimate"] for s in steps[:2]] == pytest.approx([1, 1])
    assert steps[2]["method"] == "gauss5" and steps[2]["change"] > 0.9
    assert steps[3]["method"] == "simpson" and steps[3]["n"] % 4 != 0
    assert status == "completed" and abs(steps[-1]["estimate"]) < 1e-5


@pytest.mark.parametrize("background,baseline", [("0", 0), ("1", 1), ("2*x", 1)])
def test_narrow_translated_peak_is_measured_even_on_a_background(background, baseline):
    status, steps = solve(f"integrate {background}+exp(-1e8*(x-0.123)^2) from 0 to 1")
    assert status == "completed"
    assert steps[0]["breakpoints"] == [0.123]
    assert abs(steps[-1]["estimate"] - baseline - math.sqrt(math.pi) / 10000) < 1e-5


def test_scaled_offset_peak_has_an_independent_area_check():
    status, steps = solve("integrate x*x+exp(-1e6*(3*x-1.2)^2) from 0 to 1")
    assert status == "completed"
    assert steps[0]["breakpoints"] == pytest.approx([0.4])
    assert abs(steps[-1]["estimate"] - (1/3 + math.sqrt(math.pi) / 3000)) < 1e-5


def test_unsampled_spike_triggers_another_experiment():
    status, steps = solve("integrate exp(-1e8*cos(x+1.1)**2) from 0 to 1")
    assert steps[2]["request"] == "refine"
    assert abs(steps[2]["estimate"]) < 1e-12
    assert status == "inconclusive" or abs(steps[-1]["estimate"] - math.sqrt(math.pi) / 10000) < 1e-5


def test_invalid_real_sample_or_insufficient_precision_is_inconclusive():
    assert solve("integrate 1/x from -1 to 1")[0] == "inconclusive"
    assert solve("integrate exp(900*x) from 0 to 1")[0] == "inconclusive"
    assert solve("integrate x^2 from 0 to 1", 1e-24)[0] == "inconclusive"


@pytest.mark.parametrize("question", [
    "let's write a paper", "적분을 해줘", "integrate f(x) from 1 to 2",
    "integrate (1).real from 0 to 1", "integrate sum(x) from 0 to 1",
    "integrate 1e500 from 0 to 1", "integrate x from 0 to x",
    "integrate x from 1 to 1", "integrate " + "x+" * 100 + "1 from 0 to 1",
])
def test_unsupported_input_has_no_fallback_experiment(question):
    with pytest.raises(ValueError):
        q.plan(question, 1e-5)

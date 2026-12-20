"""Offline numerical regression cases with analytic references, not a blind evaluation."""

from collections import Counter
import math
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import _quadrature as quad

ATOL = 1e-5
STEPS = 16


def bell(beta, center, scale=1):
    """Integral of exp(-beta * (scale*x - center)**2) over [0, 1]."""
    s = math.sqrt(beta)
    return math.sqrt(math.pi) * (math.erf((scale - center) * s) + math.erf(center * s)) / (2 * scale * s)


def cases():
    for k in range(1, 11):
        yield f"x**{k}", 0, 1, 1 / (k + 1)
    for k in (1, 2, 3, 4, 5, 7, 8, 10, 11, 12, 16, 18, 21, 31, 32, 33, 48, 64, 80, 128, 256, 512, 1024):
        yield f"cos({k}*pi*x)", 0, 1, 0.0
        yield f"sin({k}*pi*x)**2", 0, 1, 0.5
    for k in (1, 2, 5, 25, 200, 1000, 10000):
        yield f"1/(1+{k}*x*x)", -1, 1, 2 * math.atan(math.sqrt(k)) / math.sqrt(k)
    for power in range(2, 9):
        beta = 10**power
        for center in (0.04, 0.123, 0.251, 0.499, 0.555):
            expr = f"exp(-{beta}*(x-{center})**2)"
            area = bell(beta, center)
            yield expr, 0, 1, area
            yield "1+" + expr, 0, 1, 1 + area
    for c in (0.17, 0.33, 0.41, 0.42, 0.45, 0.93):
        yield f"abs(x-{c})", 0, 1, (c**2 + (1 - c)**2) / 2
    for k in (1, 2, 3, 5, 8):
        yield f"exp(-{k}*x)", 0, 2, -math.expm1(-2 * k) / k

    rng = random.Random(20261220)
    for _ in range(18):
        c = rng.uniform(0.05, 0.95)
        a = rng.choice([1, 2, 3, 5])
        b = c * a
        beta = rng.choice([1e3, 1e4, 1e5, 1e6, 1e7])
        yield f"x*x+exp(-{beta}*({a}*x-{b})**2)", 0, 1, 1 / 3 + bell(beta, b, a)
        yield f"exp(-{beta}*(x-{c})**2)", 1, 0, -bell(beta, c)
        yield f"sqrt(abs(x-{c}))", 0, 1, 2 / 3 * (c**1.5 + (1 - c)**1.5)
        k = rng.randrange(3, 256)
        yield f"sin({k}*x+{c})", 0, 1, (math.cos(c) - math.cos(k + c)) / k
        yield f"exp({c}*x)", -2, 1, (math.exp(c) - math.exp(-2 * c)) / c
        s = math.sqrt(beta)
        yield f"1/(1+{beta}*(x-{c})**2)", 0, 1, (math.atan((1 - c) * s) + math.atan(c * s)) / s


def doubling(expr, lo, hi):
    """Same Simpson rule, but stop on the first small change on a single uniform grid."""
    fn = quad._function(expr)
    previous, calls, n = None, 0, 8
    for _ in range(STEPS):
        value, _, _, count = quad._evaluate(fn, [lo, hi], n, False)
        calls += count
        if previous is not None and abs(value - previous) <= ATOL:
            return value, calls, 0
        if n >= quad._MAX_N:
            break
        previous, n = value, 2 * n
    return None, calls, 0


def adaptive(expr, lo, hi):
    params = quad.plan(f"integrate {expr} from {lo} to {hi}", ATOL)["parameters"]
    steps = []
    for _ in range(STEPS):
        result = quad.step(params, steps, ATOL)
        steps.append(result["step"])
        if result["status"] != "running":
            break
    value = steps[-1]["estimate"] if result["status"] == "completed" else None
    return value, sum(s.get("evaluations", 0) for s in steps), sum(s.get("probe_evaluations", 0) for s in steps)


def score(method):
    totals = Counter()
    for expr, lo, hi, reference in cases():
        value, calls, probes = method(expr, lo, hi)
        outcome = "deferred" if value is None else "correct" if abs(value - reference) <= ATOL else "wrong"
        totals.update([outcome])
        totals["evaluations"] += calls
        totals["probes"] += probes
        if method is adaptive and outcome != "correct":
            print(f"{outcome} {expr} [{lo}, {hi}] reference={reference:.12g} estimate={value}")
    print(method.__name__, " ".join(f"{k}={totals[k]}" for k in ("correct", "wrong", "deferred", "evaluations", "probes")))
    return totals


if __name__ == "__main__":
    score(doubling)
    checked = score(adaptive)
    sys.exit(1 if checked["wrong"] or not checked["correct"] else 0)

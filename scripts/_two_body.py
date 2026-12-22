"""Variational S-wave two-body states in a geometric Gaussian basis, and rules that judge convergence.

H = p²/(2 mu) + inverse/r + linear*r + square*r² with hbar = 1. Basis functions are
exp(-(r/b)²) with widths b in geometric progression, so every matrix element is analytic.
Each eigenvalue is an upper bound on the exact one (Hylleraas–Undheim–MacDonald).
The radius has no such bound, so the two quantities are judged separately.

Exact answers are deliberately absent from this module: a rule sees only computed values.
"""

import math
import sys

QUANTITIES = ("energy", "rms_radius")
CHECKS = {"density": "기저 수 변경", "longer": "최대 폭 확대", "shorter": "최소 폭 축소"}
METHODS = ("first_small_change", "full_basis", "range_checked", "guided", "strict")
DEFAULTS = {"start": 4, "step": 2, "max_basis": 24, "max_solves": 60, "extend": 2.0, "overlap_cutoff": 1e-10, "safety": 2.0,
            "scout": 12}
_EPS = sys.float_info.epsilon


def eigh(matrix):
    """Cyclic Jacobi for a small real symmetric matrix. Eigenvalues ascend; vectors are rows."""
    a = [list(row) for row in matrix]
    n = len(a)
    v = [[float(i == j) for j in range(n)] for i in range(n)]
    norm = math.sqrt(math.fsum(x * x for row in a for x in row))
    if not math.isfinite(norm):
        raise ValueError("행렬에 유한하지 않은 값이 있습니다.")
    for _ in range(60):
        off = math.sqrt(math.fsum(a[p][q] ** 2 for p in range(n) for q in range(p)))
        if off <= 1e-17 * norm:
            break
        for p in range(n - 1):
            for q in range(p + 1, n):
                apq = a[p][q]
                if abs(apq) <= 1e-19 * norm:
                    a[p][q] = a[q][p] = 0.0
                    continue
                theta = (a[q][q] - a[p][p]) / (2 * apq)
                t = math.copysign(1.0, theta) / (abs(theta) + math.hypot(theta, 1.0))
                c = 1 / math.hypot(t, 1.0)
                s = t * c
                app, aqq = a[p][p] - t * apq, a[q][q] + t * apq
                rp, rq = a[p], a[q]
                a[p] = [c * x - s * y for x, y in zip(rp, rq, strict=True)]
                a[q] = [s * x + c * y for x, y in zip(rp, rq, strict=True)]
                for k in range(n):
                    a[k][p], a[k][q] = a[p][k], a[q][k]
                a[p][p], a[q][q], a[p][q], a[q][p] = app, aqq, 0.0, 0.0
                vp, vq = v[p], v[q]
                v[p] = [c * x - s * y for x, y in zip(vp, vq, strict=True)]
                v[q] = [s * x + c * y for x, y in zip(vp, vq, strict=True)]
    else:
        raise ValueError("고유값 반복이 끝나지 않았습니다.")
    order = sorted(range(n), key=lambda i: a[i][i])
    return [a[i][i] for i in order], [v[i] for i in order]


def _dot(x, y):
    return math.fsum(p * q for p, q in zip(x, y, strict=True))


def _apply(matrix, x):
    return [_dot(row, x) for row in matrix]


def check_problem(problem):
    values = [problem[k] for k in ("mu", "inverse", "linear", "square")]
    if not all(type(v) in (int, float) and math.isfinite(v) for v in values):
        raise ValueError("질량과 퍼텐셜 계수는 유한한 실수여야 합니다.")
    mu, inverse, linear, square = values
    if mu <= 0 or linear < 0 or square < 0 or not (inverse < 0 or linear or square):
        raise ValueError("속박 상태가 있는 퍼텐셜과 양의 환산질량을 입력하세요.")
    if type(problem["level"]) is not int or problem["level"] < 0:
        raise ValueError("level은 0 이상의 정수여야 합니다.")


def matrices(problem, r_min, r_max, size):
    """Overlap, H, sum of |H terms| and r² between normalized Gaussians."""
    if size < 2 or not 0 < r_min < r_max < math.inf:
        raise ValueError("기저 수와 폭 범위를 확인하세요.")
    ratio = (r_max / r_min) ** (1 / (size - 1))
    a = [(r_min * ratio**i) ** -2 for i in range(size)]
    s, h, mag, r2 = ([[0.0] * size for _ in a] for _ in range(4))
    for i, x in enumerate(a):
        for j, y in enumerate(a[:i + 1]):
            p = x + y
            overlap = (2 * math.sqrt(x * y) / p) ** 1.5
            terms = [overlap * t for t in (3 * x * y / (p * problem["mu"]),
                                           problem["inverse"] * 2 * math.sqrt(p / math.pi),
                                           problem["linear"] * 2 / math.sqrt(math.pi * p),
                                           problem["square"] * 1.5 / p)]
            s[i][j] = s[j][i] = overlap
            h[i][j] = h[j][i] = math.fsum(terms)
            mag[i][j] = mag[j][i] = math.fsum(map(abs, terms))
            r2[i][j] = r2[j][i] = overlap * 1.5 / p
    return s, h, mag, r2


def solve(problem, r_min, r_max, size, cutoff=DEFAULTS["overlap_cutoff"]):
    """Solve Hc = ESc after removing overlap directions below cutoff times the largest eigenvalue.

    `roundoff` is a first-order estimate, not a proof: relative errors of `size` machine epsilons
    in every matrix element, plus eigensolver error proportional to the largest reduced eigenvalue.
    Nearly dependent functions make the coefficients, and so this estimate, large.
    """
    check_problem(problem)
    s, h, mag, r2 = matrices(problem, r_min, r_max, size)
    weights, vectors = eigh(s)
    kept = [(w, v) for w, v in zip(weights, vectors, strict=True) if w > cutoff * weights[-1]]
    level = problem["level"]
    if len(kept) <= level:
        raise ValueError("독립인 기저 수가 구하려는 준위보다 적습니다.")
    x = [[c / math.sqrt(w) for c in v] for w, v in kept]
    hx = [_apply(h, row) for row in x]
    reduced = [[_dot(x[i], hx[j]) if j <= i else 0.0 for j in range(len(x))] for i in range(len(x))]
    for i in range(len(x)):
        for j in range(i):
            reduced[j][i] = reduced[i][j]
    energies, states = eigh(reduced)
    columns = list(zip(*x, strict=True))
    states = [_apply(columns, state) for state in states]
    energy, c = energies[level], states[level]

    rc = _apply(r2, c)
    square = _dot(c, rc)
    if square <= 0:
        raise ValueError("제곱평균 반지름이 양수가 아닙니다.")
    size_c = [abs(z) for z in c]
    eps = size * _EPS
    solver = _EPS * max(map(abs, energies))
    noise = [eps * (m + abs(energy) * o) for m, o in
             zip(_apply(mag, size_c), _apply(s, size_c), strict=True)]
    d_square = eps * (_dot(size_c, _apply(r2, size_c)) + square * _dot(size_c, _apply(s, size_c)))
    for k, other in enumerate(states):
        if k != level:
            gap = max(abs(energies[k] - energy), sys.float_info.min)
            d_square += 2 * abs(_dot(other, rc)) * (_dot([abs(z) for z in other], noise) + solver) / gap
    rms = math.sqrt(square)
    return {"r_min": r_min, "r_max": r_max, "size": size, "kept": len(kept),
            "overlap_min": weights[0], "overlap_max": weights[-1],
            "energy": energy, "rms_radius": rms,
            "roundoff": {"energy": _dot(size_c, noise) + solver, "rms_radius": d_square / (2 * rms)}}


class _Budget(Exception):
    pass


class _Runs:
    """Every distinct calculation of one judgement, in order."""

    def __init__(self, problem, settings):
        self.problem, self.settings, self.rows, self.seen = problem, settings, [], {}

    def __call__(self, r_min, r_max, size, purpose):
        key = (r_min, r_max, size)
        if key not in self.seen:
            if size > self.settings["max_basis"] or len(self.rows) >= self.settings["max_solves"]:
                raise _Budget
            row = {"index": len(self.rows) + 1, "purpose": purpose,
                   **solve(self.problem, *key, self.settings["overlap_cutoff"])}
            self.rows.append(row)
            self.seen[key] = row
        return self.seen[key]

    def cost(self):
        sizes = [row["size"] for row in self.rows]
        return {"solves": len(sizes), "largest_basis": max(sizes),
                "matrix_elements": sum(n * (n + 1) // 2 for n in sizes), "cubic_work": sum(n**3 for n in sizes)}


def _quantity(name, row, changes, compared, tolerance, verdict, reason, safety):
    """Attach an interval to a converged value. Only the energy's upper end comes from a theorem."""
    value, roundoff = row[name], row["roundoff"][name]
    estimate = safety * math.fsum(changes.values()) + roundoff
    upper_bound = name == "energy"
    return {"value": value, "verdict": verdict, "reason": {"code": reason[0], "message": reason[1]}, "tolerance": tolerance,
            "error_estimate": estimate,
            "interval": [value - estimate, value + (roundoff if upper_bound else estimate)]
            if verdict == "converged" else None,
            "upper_end": "variational_bound" if upper_bound else "estimate",
            "evidence": {"calculation": row["index"], "compared": compared, "changes": changes, "roundoff": roundoff}}


def _grow(run, r_min, r_max, tolerance, stop):
    """Add functions at a fixed width range. Return the rows and the first small change of each quantity."""
    cfg, rows, first = run.settings, [], {}
    for size in range(cfg["start"], cfg["max_basis"] + 1, cfg["step"]):
        rows.append(run(r_min, r_max, size, "grow"))
        if len(rows) > 1:
            for name in QUANTITIES:
                if abs(rows[-1][name] - rows[-2][name]) <= tolerance[name]:
                    first.setdefault(name, len(rows) - 1)
        if stop and len(first) == len(QUANTITIES):
            break
    return rows, first


def _simple(run, r_min, r_max, tolerance, stop):
    rows, first = _grow(run, r_min, r_max, tolerance, stop)
    found = {}
    for name in QUANTITIES:
        i = first.get(name, len(rows) - 1) if stop else len(rows) - 1
        change = abs(rows[i][name] - rows[i - 1][name])
        settled = change <= tolerance[name]
        found[name] = _quantity(name, rows[i], {"denser": change}, {"denser": rows[i - 1]["index"]}, tolerance[name],
                                "converged" if settled else "not_converged",
                                ("small_change", "직전 기저와의 차이가 허용치 이하입니다.") if settled else
                                ("changed", "최대 기저에서도 직전 값과의 차이가 허용치보다 큽니다."), run.settings["safety"])
    return found


def _check(run, row, purpose):
    """Compare one calculation with another density or with a wider range at one end.

    At the basis limit the density check looks back one step and the range checks keep the size.
    """
    cfg = run.settings
    lo, hi, size = row["r_min"], row["r_max"], row["size"]
    larger = size + cfg["step"] <= cfg["max_basis"]
    more = size + cfg["step"] if larger else size
    low, high, count = {"density": (lo, hi, more if larger else size - cfg["step"]),
                        "longer": (lo, hi * cfg["extend"], more),
                        "shorter": (lo / cfg["extend"], hi, more)}[purpose]
    try:
        return {purpose: run(low, high, count, purpose)}
    except _Budget:
        return {}


def _probe(run, row):
    return {k: v for purpose in CHECKS for k, v in _check(run, row, purpose).items()}


def _scaled(row, other, tolerance):
    return max(abs(other[name] - row[name]) / tolerance[name] for name in QUANTITIES)


def _range_checked(run, r_min, r_max, tolerance):
    row = _grow(run, r_min, r_max, tolerance, True)[0][-1]
    while True:
        probes = _probe(run, row)
        found = {name: _verdict(name, row, probes, tolerance[name], run.settings["safety"]) for name in QUANTITIES}
        if all(q["verdict"] == "converged" for q in found.values()) or len(probes) < 3:
            return found
        # Move toward the largest scaled change among lower energy bounds. Never shrink the basis:
        # size grows or, at the limit, the energy strictly falls, so the search cannot cycle.
        ahead = {k: p for k, p in probes.items() if p["size"] >= row["size"]}
        better = [k for k, p in ahead.items() if p["energy"] < row["energy"]] or [k for k in ahead if k == "density"]
        if not better:
            return found
        row = probes[max(better, key=lambda k: max(found[n]["evidence"]["changes"][k] / tolerance[n]
                                                   for n in QUANTITIES))]


def _narrower(row, factor):
    """Both ways to take one factor off the width range, unless too little of it would remain."""
    low, high = row["r_min"], row["r_max"]
    return [pair for pair in ((low, high / factor), (low * factor, high)) if pair[1] > 1.5 * pair[0]]


def _scouted_growth(run, r_min, r_max, tolerance, strict):
    """Grow until both quantities settle, but first mend the width range while the basis is still small.

    At `scout` functions, widen the range at either end as long as the same number of functions gives a
    lower energy bound and a change above a tolerance. `strict` also narrows it on the same condition.
    Growth then continues in the mended range.
    """
    cfg = run.settings
    before, settled, scouted = None, set(), False
    for size in range(cfg["start"], cfg["max_basis"] + 1, cfg["step"]):
        try:
            row = run(r_min, r_max, size, "grow")
        except _Budget:
            return before  # Scouting used the calculation limit. The checks will report it.
        if before:
            settled |= {n for n in QUANTITIES if abs(row[n] - before[n]) <= tolerance[n]}
        if len(settled) == len(QUANTITIES):
            break
        if size >= cfg["scout"] and not scouted and size + cfg["step"] <= cfg["max_basis"]:
            scouted, misses, side, factor = True, 0, 0, cfg["extend"]
            sides = 4 if strict else 2
            while misses < sides:
                low, high = ((r_min, r_max * factor), (r_min / factor, r_max),
                             (r_min, r_max / factor), (r_min * factor, r_max))[side]
                trial = None
                if side < 2 or high > 1.5 * low:
                    try:
                        trial = run(low, high, size, "scout")
                    except _Budget:
                        break
                if trial and trial["energy"] < row["energy"] and _scaled(row, trial, tolerance) > 1:
                    row, r_min, r_max, settled, misses = trial, low, high, set(), 0
                else:
                    misses, side = misses + 1, (side + 1) % sides
        before = row
    return row


def _guided(run, r_min, r_max, tolerance, strict=False):
    """Order the same three checks by the last change each one showed, and move on at the first useful failure.

    Convergence needs everything `range_checked` needs. Two neighbouring sizes can agree by accident, so a
    second density comparison must agree as well: at the basis limit, or for `strict` at every size.
    At the limit a range that is too wide leaves the functions too sparse. `strict` then narrows it, again
    only for a lower energy bound, and repeats all checks there.
    """
    cfg = run.settings
    row = _scouted_growth(run, r_min, r_max, tolerance, strict)
    seen = {"longer": math.inf, "shorter": math.inf, "density": math.inf}
    while True:
        probes, following = {}, None
        for purpose in sorted(seen, key=seen.get, reverse=True):
            for other in _check(run, row, purpose).values():
                probes[purpose], seen[purpose] = other, _scaled(row, other, tolerance)
                if (cfg["safety"] * seen[purpose] > 1 and other["energy"] < row["energy"]
                        and other["size"] >= row["size"]):
                    following = other
            if following:
                break
        if following:
            row = following
            continue

        def decide(probes, row=row, earlier=None):
            return {n: _verdict(n, row, probes, tolerance[n], cfg["safety"], earlier) for n in QUANTITIES}

        found = decide(probes)
        if len(probes) < 3:
            return found
        limit = probes["density"]["size"] < row["size"]
        passed = [q["verdict"] == "converged" for q in found.values()]
        if any(passed) if strict else limit and all(passed):
            try:
                earlier = run(row["r_min"], row["r_max"], max(2, row["size"] - (1 + limit) * cfg["step"]), "density")
            except _Budget:
                return decide({k: p for k, p in probes.items() if k != "density"})
            found = decide(probes, earlier=earlier)
            if not strict:
                return found
        if all(q["verdict"] == "converged" for q in found.values()):
            return found
        # Each change is small but the evidence is not enough. Take the lower bound with the largest change, if any.
        lower = [k for k, p in probes.items() if p["energy"] < row["energy"] and p["size"] >= row["size"]]
        if lower or not limit:
            row = probes[max(lower, key=seen.get) if lower else "density"]
            continue
        if not strict:
            return found
        try:
            trials = [run(*pair, row["size"], "narrower") for pair in _narrower(row, cfg["extend"])]
        except _Budget:
            return found
        best = min(trials, key=lambda p: p["energy"], default=row)
        if best["energy"] >= row["energy"]:
            return found
        row = best


def _verdict(name, row, probes, tolerance, safety, earlier=None):
    """`not_converged` needs a measured change above the tolerance. Missing or weak evidence is `inconclusive`.

    `earlier` is a second density comparison. The larger of the two changes counts.
    """
    pair = sorted((row, probes.get("density", row)), key=lambda r: r["size"])
    if earlier and abs(earlier[name] - row[name]) > abs(probes["density"][name] - row[name]):
        probes = {**probes, "density": earlier}
    changes = {k: abs(p[name] - row[name]) for k, p in probes.items()}
    noise = max(r["roundoff"][name] for r in (row, *probes.values()))
    broken = [k for k, change in changes.items() if change > tolerance]
    verdict = "inconclusive"
    if noise > tolerance:
        reason = "roundoff", "겹치는 기저 때문에 반올림 영향이 허용치보다 클 수 있습니다."
    elif broken:
        verdict = "not_converged"
        reason = "changed", f"{', '.join(CHECKS[k] for k in broken)} 검사에서 값이 허용치보다 크게 바뀌었습니다."
    elif len(probes) < 3:
        reason = "budget", "계산 한도 때문에 기저 수와 폭 범위를 모두 확인하지 못했습니다."
    elif safety * math.fsum(changes.values()) + noise > tolerance:
        reason = "margin", "각 변화는 허용치 이하지만 안전 계수를 곱한 추정 오차는 허용치보다 큽니다."
    elif pair[1]["kept"] <= pair[0]["kept"]:
        reason = "overlap", "추가한 기저가 기존 기저와 겹쳐 독립인 방향이 늘지 않았습니다."
    else:
        verdict, reason = "converged", ("stable", "기저 수와 양쪽 폭 범위를 바꿔도 추정 오차가 허용치 이하입니다.")
    compared = {k: p["index"] for k, p in probes.items()}
    return _quantity(name, row, changes, compared, tolerance, verdict, reason, safety)


def judge(problem, r_min, r_max, tolerance, method="strict", **settings):
    """Run one stopping rule. The rule receives the problem and tolerances, never a reference value."""
    check_problem(problem)
    if method not in METHODS or set(settings) - set(DEFAULTS):
        raise ValueError("지원하지 않는 판정 방법이나 설정입니다.")
    if set(tolerance) != set(QUANTITIES) or not all(0 < t < math.inf for t in tolerance.values()):
        raise ValueError("에너지와 반지름의 양수 허용치를 각각 지정하세요.")
    cfg = {**DEFAULTS, **settings}
    if (not problem["level"] < cfg["start"] or cfg["step"] < 1 or cfg["extend"] <= 1 or cfg["safety"] < 1
            or cfg["start"] + cfg["step"] > cfg["max_basis"]
            or cfg["max_solves"] < (cfg["max_basis"] - cfg["start"]) // cfg["step"] + 1):
        raise ValueError("기저 수, 확장 배율 또는 계산 한도를 확인하세요.")
    run = _Runs(problem, cfg)
    if method == "range_checked":
        quantities = _range_checked(run, r_min, r_max, tolerance)
    elif method in ("guided", "strict"):
        quantities = _guided(run, r_min, r_max, tolerance, method == "strict")
    else:
        quantities = _simple(run, r_min, r_max, tolerance, method == "first_small_change")
    return {"format": "think-tank.two-body-convergence", "version": 1, "method": method,
            "problem": dict(problem),
            "conditions": {"r_min": r_min, "r_max": r_max, "tolerance": dict(tolerance), **cfg},
            "quantities": quantities, "cost": run.cost(), "calculations": run.rows}

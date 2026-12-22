"""Variational ground states (L = 0) of three particles in correlated Gaussians, and rules that judge convergence.

H = sum p_k²/(2 m_k) + sum over pairs of inverse/r + linear*r + square*r², with hbar = 1. Basis functions are
exp(-sum over pairs (r_ij/b_ij)²). They depend on relative distances only, so the center of mass is at rest exactly
and every matrix element is analytic. One particle may have infinite mass, written as None.

Particles that the Hamiltonian cannot tell apart are symmetrized. The spatial ground state of such a Hamiltonian has
no node, so this is the absolute ground state. It is physical when the spins allow a symmetric spatial state: two
electrons in a singlet do, three identical spin-1/2 fermions do not.

The energy is an upper bound on the exact one. Distances have no such bound and are judged separately. Exact answers
are deliberately absent from this module: a rule sees only computed values.
"""

from hashlib import sha256
from itertools import permutations
import math
from operator import mul
import random
import sys

PAIRS = ((0, 1), (0, 2), (1, 2))
PAIR_NAMES = ("12", "13", "23")
TERMS = ("inverse", "linear", "square")
DISTANCES = tuple(f"rms_r{name}" for name in PAIR_NAMES)
QUANTITIES = ("energy", *DISTANCES)
CHECKS = {"density": "기저 수 변경", "longer": "최대 폭 확대", "shorter": "최소 폭 축소", "seed": "다른 난수 기저"}
METHODS = ("first_small_change", "full_basis", "strict")
DEFAULTS = {"start": 10, "growth": 1.4, "max_basis": 120, "max_solves": 40, "trials": 50, "extend": 2.0,
            "overlap_cutoff": 1e-10, "safety": 2.0, "seed": 1}
_EPS = sys.float_info.epsilon


def _dot(x, y):
    return math.fsum(map(mul, x, y))


def check_problem(problem):
    masses, potentials = problem["masses"], problem["potentials"]
    if len(masses) != 3 or set(potentials) != set(PAIR_NAMES):
        raise ValueError("질량 세 개와 12, 13, 23 쌍의 퍼텐셜을 입력하세요.")
    if not all(m is None or type(m) in (int, float) and 0 < m < math.inf for m in masses) or masses.count(None) > 1:
        raise ValueError("질량은 양의 유한한 실수여야 하며, 무한대(null)는 한 입자에만 쓸 수 있습니다.")
    for pair in potentials.values():
        if set(pair) != set(TERMS) or not all(type(v) in (int, float) and math.isfinite(v) for v in pair.values()):
            raise ValueError("쌍마다 inverse, linear, square 계수를 유한한 실수로 입력하세요.")
        if pair["linear"] < 0 or pair["square"] < 0:
            raise ValueError("linear와 square 계수는 0 이상이어야 합니다.")


def symmetry(problem):
    """Relabelings of the pairs that leave masses and potentials unchanged."""
    masses = problem["masses"]
    pairs = [tuple(problem["potentials"][name][t] for t in TERMS) for name in PAIR_NAMES]
    found = []
    for p in permutations(range(3)):
        moved = tuple(PAIRS.index(tuple(sorted((p[i], p[j])))) for i, j in PAIRS)
        if all(masses[k] == masses[p[k]] for k in range(3)) and all(pairs[k] == pairs[moved[k]] for k in range(3)):
            found.append(moved)
    return found


class _Hamiltonian:
    def __init__(self, problem):
        check_problem(problem)
        self.w1, self.w2, self.w3 = (3 / m if m else 0.0 for m in problem["masses"])
        root = 2 / math.sqrt(math.pi)
        self.pairs = [(root * v["inverse"], root * v["linear"], 1.5 * v["square"])
                      for v in (problem["potentials"][name] for name in PAIR_NAMES)]
        self.group = symmetry(problem)
        self.elements = 0  # Evaluated matrix elements between unsymmetrized functions

    def function(self, widths):
        """Exponents, their images under the symmetry with normalization factors."""
        a = [b**-2 for b in widths]
        det = a[1] * a[2] + a[0] * (a[1] + a[2])
        images = [tuple(a[k] for k in moved) for moved in self.group]
        plain = (*a, 1.0, det**0.75)
        norm = 1 / math.sqrt(math.fsum(self._plain(plain, image, det**0.75)[0] for image in images))
        return (*a, norm, det**0.75), images

    def _plain(self, f, image, weight):
        """Overlap, the three mean square distances over 1.5, and the determinant of the summed form."""
        c, d, e = f[0] + image[0], f[1] + image[1], f[2] + image[2]
        det = d * e + c * (d + e)
        return 8 * f[4] * weight / (det * math.sqrt(det)), c, d, e, det

    def column(self, functions, new):
        """Overlap and energy of every listed function with a new one."""
        (_, _, _, norm, weight), images = new
        w1, w2, w3 = self.w1, self.w2, self.w3
        (i1, l1, s1), (i2, l2, s2), (i3, l3, s3) = self.pairs
        sqrt, scale = math.sqrt, 8 * norm * weight
        overlaps, energies = [], []
        self.elements += len(functions) * len(images)
        for (a, b, c, n, w), _ in functions:
            total = energy = 0.0
            for x, y, z in images:
                p, q, r = a + x, b + y, c + z
                u, v, t = q + r, p + r, p + q
                det = q * r + p * u
                s = 1 / (det * sqrt(det))
                f, g, h = u / det, v / det, t / det  # Mean square distances over 1.5
                value = (w1 * (a * x * u + b * y * v + (a * y + b * x) * r)
                         + w2 * (a * x * u + c * z * t + (a * z + c * x) * q)
                         + w3 * (b * y * v + c * z * t + (b * z + c * y) * p)) / det
                f1, g1, h1 = sqrt(f), sqrt(g), sqrt(h)
                value += (i1 / f1 + l1 * f1 + s1 * f + i2 / g1 + l2 * g1 + s2 * g + i3 / h1 + l3 * h1 + s3 * h)
                total += s
                energy += s * value
            overlaps.append(scale * n * w * total)
            energies.append(scale * n * w * energy)
        return overlaps, energies

    def details(self, functions, new):
        """Sizes of the energy terms, for rounding estimates, and mean square distances averaged over the symmetry."""
        (_, _, _, norm, weight), images = new
        size, squares = [], ([], [], [])
        for (a, b, c, n, w), _ in functions:
            rough, r2 = 0.0, [0.0] * 3
            for x, y, z in images:
                p, q, r = a + x, b + y, c + z
                det = q * r + p * (q + r)
                s = 8 * norm * weight * n * w / (det * math.sqrt(det))
                q2 = ((q + r) / det, (p + r) / det, (p + q) / det)
                kinetic = (self.w1 * (a * x * (q + r) + b * y * (p + r) + (a * y + b * x) * r)
                           + self.w2 * (a * x * (q + r) + c * z * (p + q) + (a * z + c * x) * q)
                           + self.w3 * (b * y * (p + r) + c * z * (p + q) + (b * z + c * y) * p)) / det
                rough += s * (kinetic + sum(abs(i) / math.sqrt(m) + lin * math.sqrt(m) + sq * m
                                            for (i, lin, sq), m in zip(self.pairs, q2, strict=True)))
                for k in range(3):
                    r2[k] += s * 1.5 * sum(q2[moved[k]] for moved in self.group) / len(self.group)
            size.append(rough)
            for k in range(3):
                squares[k].append(r2[k])
        return size, squares


def _extend(rows, column, diagonal):
    """One more row of a Cholesky factor. Return the row and the square of its pivot, or None if not positive."""
    row = []
    for known, value in zip(rows, column, strict=True):
        row.append((value - _dot(known, row)) / known[-1])
    pivot = diagonal - _dot(row, row)
    return (row + [math.sqrt(pivot)] if pivot > 0 else None), pivot


def _back(rows, x):
    """Solve L Lᵀ y = x."""
    y = []
    for row, value in zip(rows, x, strict=True):
        y.append((value - _dot(row, y)) / row[-1])
    for i in reversed(range(len(y))):
        row, last = rows[i], y[i] / rows[i][-1]
        y[i] = last
        for k in range(i):
            y[k] -= row[k] * last
    return y


def _full(rows, x):
    """Symmetric matrix, stored as lower rows, times a vector."""
    out = [_dot(row, x) for row in rows]
    for i, row in enumerate(rows):
        value = x[i]
        for k in range(i):
            out[k] += row[k] * value
    return out


class Basis:
    """A growing set of functions with its ground state. `copy` lets a check branch off without recomputation."""

    def __init__(self, hamiltonian, cutoff, trials):
        self.h = hamiltonian
        self.cutoff, self.trials = cutoff, trials
        self.functions, self.overlap, self.energies, self.chol, self.shifted = [], [], [], [], []
        self.shift, self.energy, self.state = None, None, []
        self.pivot, self.rejected = 1.0, 0
        self.choices = []  # Number of every chosen candidate, or -1 - number of a rejected one

    def copy(self):
        other = object.__new__(Basis)
        other.__dict__.update(self.__dict__)
        for name in ("functions", "overlap", "energies", "chol", "shifted", "state", "choices"):
            setattr(other, name, list(getattr(self, name)))
        return other

    def _candidate(self, widths):
        """Energy after mixing the present state with one function: the lower root of a 2 by 2 problem."""
        new = self.h.function(widths)
        s, h = self.h.column([*self.functions, new], new)
        if not self.functions:
            return h[0], new, s, h
        a, b, e = _dot(self.state, s[:-1]), _dot(self.state, h[:-1]), self.energy
        rest = s[-1] - a * a
        if rest <= self.cutoff:
            return math.inf, new, s, h
        coupling = (b - e * a) / math.sqrt(rest)
        other = (h[-1] - 2 * a * b + a * a * e) / rest
        half = (other - e) / 2
        below = half + math.hypot(half, coupling)
        # Without coupling the lower root is one of the two energies.
        return e - coupling * coupling / below if below else e + 2 * half, new, s, h

    def add(self, draw):
        """Add the best of `trials` random functions that is independent enough of the present ones."""
        found = sorted(((*self._candidate(draw()), number) for number in range(self.trials)), key=lambda f: f[0])
        for value, new, s, h, number in found:
            if value < math.inf:
                row, pivot = _extend(self.chol, s[:-1], s[-1])
                if pivot > self.cutoff:
                    self.pivot = min(self.pivot, pivot)
                    self.functions.append(new)
                    self.overlap.append(s)
                    self.energies.append(h)
                    self.chol.append(row)
                    self.choices.append(number)
                    self._ground(value)
                    return True
            self.rejected += 1
            self.choices.append(-1 - number)
        return False

    def _ground(self, guess):
        """Inverse iteration with a shift. A positive definite H - shift*S proves that the shift lies below."""
        row = None
        if self.shift is not None:
            row = _extend(self.shifted, [h - self.shift * s for h, s in
                                         zip(self.energies[-1][:-1], self.overlap[-1][:-1], strict=True)],
                          self.energies[-1][-1] - self.shift * self.overlap[-1][-1])[0]
        if row:
            self.shifted.append(row)
        else:
            step = 0.1 * abs(guess) or 1.0
            while not self._factor(guess - step):
                step *= 2
        x = [*self.state, 0.0]
        if not any(x):
            x[-1] = 1.0
        x = _back(self.shifted, _full(self.overlap, x) if len(x) > 1 and self.state else self.overlap[-1])
        last = math.inf
        for turn in range(1, 201):
            sx = _full(self.overlap, x)
            norm = 1 / math.sqrt(_dot(x, sx))
            x = [v * norm for v in x]
            energy = _dot(x, _full(self.energies, x))
            if energy >= last - 1e-13 * abs(energy):  # It falls at every turn until rounding dominates.
                break
            last = energy
            if turn % 8 == 0:  # A close excited state slows the iteration down. A closer shift speeds it up.
                near = energy - self.shift
                if not self._factor(energy - 0.1 * near) and turn > 40:  # That may lie above the ground state.
                    self._factor(energy - 0.5 * near)
            x = _back(self.shifted, [v * norm for v in sx])
        else:
            raise ValueError("바닥상태 반복이 끝나지 않았습니다.")
        self.energy, self.state = energy, x

    def _factor(self, shift):
        rows = []
        for h, s in zip(self.energies, self.overlap, strict=True):
            row = _extend(rows, [x - shift * y for x, y in zip(h[:-1], s[:-1], strict=True)], h[-1] - shift * s[-1])[0]
            if row is None:
                return False
            rows.append(row)
        self.shifted, self.shift = rows, shift
        return True

    def observe(self):
        """Energy, root mean square distances and a first-order estimate, not a proof, of rounding errors.

        Every matrix element is given a relative error of `size` machine epsilons. Nearly dependent functions have
        large coefficients of opposite sign, and so a large estimate.
        """
        c, n = self.state, len(self.state)
        details = [self.h.details(self.functions[:i + 1], f) for i, f in enumerate(self.functions)]
        size_c, eps = [abs(v) for v in c], n * _EPS
        rough = _full([d[0] for d in details], size_c)
        plain = _full([[abs(v) for v in row] for row in self.overlap], size_c)
        noise = [eps * (r + abs(self.energy) * p) for r, p in zip(rough, plain, strict=True)]
        row = {"size": n, "energy": self.energy, "overlap_pivot_min": self.pivot, "rejected": self.rejected,
               "selection": sha256(repr(self.choices).encode()).hexdigest()[:16],
               "roundoff": {"energy": _dot(size_c, noise)}}
        sc = _full(self.overlap, c)
        for k, name in enumerate(DISTANCES):
            matrix = [d[1][k] for d in details]
            rc = _full(matrix, c)
            square = _dot(c, rc)
            if square <= 0:
                raise ValueError("제곱평균 거리가 양수가 아닙니다.")
            # First-order response of the state to an error in H, by iterating (H - E S) y = (R - <R> S) c.
            source = [r - square * s for r, s in zip(rc, sc, strict=True)]
            y, before = [0.0] * n, 0.0
            for _ in range(60):
                sy = _full(self.overlap, y)
                y = _back(self.shifted, [r + (self.energy - self.shift) * s for r, s in zip(source, sy, strict=True)])
                along = _dot(y, sc)
                y = [v - along * w for v, w in zip(y, c, strict=True)]
                now = _dot([abs(v) for v in y], noise)
                if abs(now - before) <= 0.05 * now:
                    break
                before = now
            error = 2 * now + eps * (_dot(size_c, _full(matrix, size_c)) + square * _dot(size_c, plain))
            row[name] = math.sqrt(square)
            row["roundoff"][name] = error / (2 * row[name])
        return row


def widths(rng, r_min, r_max, purpose="grow", extend=1.0):
    """Three widths, uniform in the logarithm. A range check forces at least one width into the added part."""
    low, high = math.log(r_min), math.log(r_max)
    more = math.log(extend)
    if purpose == "longer":
        added, high = (high, high + more), high + more
    elif purpose == "shorter":
        added, low = (low - more, low), low - more
    found = [math.exp(rng.uniform(low, high)) for _ in PAIRS]
    if purpose in ("longer", "shorter"):
        found[rng.randrange(3)] = math.exp(rng.uniform(*added))
    return found


def _check_range(r_min, r_max):
    if not 0 < r_min < r_max < math.inf:
        raise ValueError("폭 범위를 확인하세요.")


def solve(problem, r_min, r_max, size, seed=DEFAULTS["seed"], trials=DEFAULTS["trials"],
          cutoff=DEFAULTS["overlap_cutoff"]):
    """Ground state with `size` functions selected from random ones. The same seed gives the same basis."""
    _check_range(r_min, r_max)
    if size < 1 or trials < 1:
        raise ValueError("기저 수와 후보 수를 확인하세요.")
    basis, rng = Basis(_Hamiltonian(problem), cutoff, trials), random.Random(seed)
    while len(basis.functions) < size and basis.add(lambda: widths(rng, r_min, r_max)):
        pass
    return basis.observe()


class _Budget(Exception):
    pass


class _Runs:
    """Every calculation of one judgement, in order. Matrix elements are shared between nested bases."""

    def __init__(self, problem, settings):
        self.h, self.settings, self.rows, self.bases = _Hamiltonian(problem), settings, [], {}
        self.ladder = [settings["max_basis"]]  # Every step is a full step, also the last one.
        while round(self.ladder[0] / settings["growth"]) >= settings["start"]:
            self.ladder.insert(0, round(self.ladder[0] / settings["growth"]))

    def __call__(self, base, size, r_min, r_max, purpose, seed):
        """Extend the basis behind row `base`, or an empty one, to `size` functions."""
        cfg = self.settings
        if len(self.rows) >= cfg["max_solves"]:
            raise _Budget
        basis = self.bases[base["index"]].copy() if base else Basis(self.h, cfg["overlap_cutoff"], cfg["trials"])
        rng = random.Random(f"{seed}/{purpose}/{size}/{r_min!r}/{r_max!r}")
        extend = cfg["extend"] if purpose in ("longer", "shorter") else 1.0
        while len(basis.functions) < size and basis.add(lambda: widths(rng, r_min, r_max, purpose, extend)):
            pass
        row = {"index": len(self.rows) + 1, "purpose": purpose, "seed": seed, "extends": base["index"] if base else None,
               "r_min": r_min / extend if purpose == "shorter" else r_min,
               "r_max": r_max * extend if purpose == "longer" else r_max, "requested": size, **basis.observe()}
        self.rows.append(row)
        self.bases[row["index"]] = basis
        return row

    def cost(self):
        return {"solves": len(self.rows), "largest_basis": max(row["size"] for row in self.rows),
                "matrix_elements": self.h.elements}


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


def _simple(run, r_min, r_max, tolerance, stop):
    """Comparison rules: one change between neighboring sizes, at the first small one or at the largest basis."""
    seed, rows, first = run.settings["seed"], [], {}
    for size in run.ladder:
        rows.append(run(rows[-1] if rows else None, size, r_min, r_max, "grow", seed))
        if len(rows) > 1:
            for name in QUANTITIES:
                if abs(rows[-1][name] - rows[-2][name]) <= tolerance[name]:
                    first.setdefault(name, len(rows) - 1)
        if stop and len(first) == len(QUANTITIES):
            break
    found = {}
    for name in QUANTITIES:
        i = first.get(name, len(rows) - 1) if stop else len(rows) - 1
        change = abs(rows[i][name] - rows[i - 1][name])
        settled = change <= tolerance[name]
        found[name] = _quantity(name, rows[i], {"density": change}, {"density": rows[i - 1]["index"]}, tolerance[name],
                                "converged" if settled else "not_converged",
                                ("small_change", "직전 기저와의 차이가 허용치 이하입니다.") if settled else
                                ("changed", "최대 기저에서도 직전 값과의 차이가 허용치보다 큽니다."), run.settings["safety"])
    return found


def _verdict(name, row, others, tolerance, safety):
    """`not_converged` needs a measured change above the tolerance. Missing or weak evidence is `inconclusive`."""
    largest = {k: max(rows, key=lambda r: abs(r[name] - row[name])) for k, rows in others.items() if rows}
    changes = {k: abs(r[name] - row[name]) for k, r in largest.items()}
    noise = max(r["roundoff"][name] for r in (row, *largest.values()))
    broken = [k for k, change in changes.items() if change > tolerance]
    verdict = "inconclusive"
    if noise > tolerance:
        reason = "roundoff", "겹치는 기저 때문에 반올림 영향이 허용치보다 클 수 있습니다."
    elif broken:
        verdict = "not_converged"
        reason = "changed", f"{', '.join(CHECKS[k] for k in broken)} 검사에서 값이 허용치보다 크게 바뀌었습니다."
    elif row["size"] < row["requested"]:
        reason = "overlap", "기존 기저와 겹치지 않는 함수를 더 찾지 못했습니다."
    elif safety * math.fsum(changes.values()) + noise > tolerance:
        reason = "margin", "각 변화는 허용치 이하지만 안전 계수를 곱한 추정 오차는 허용치보다 큽니다."
    elif len(changes) < len(CHECKS) or len(others["density"]) < 2:
        reason = "budget", "계산 한도 때문에 필요한 비교를 모두 하지 못했습니다."
    else:
        verdict, reason = "converged", ("stable", "기저 수, 양쪽 폭 범위와 난수를 바꿔도 추정 오차가 허용치 이하입니다.")
    return _quantity(name, row, changes, {k: r["index"] for k, r in largest.items()}, tolerance, verdict, reason, safety)


def _strict(run, r_min, r_max, tolerance):
    """Grow one nested basis. Once two size comparisons agree, widen the range at both ends, then change the seed.

    A widened basis with a relevant change replaces the present one, and growth goes on in the wider range. The basis
    never shrinks, and at the largest size a replacement must lower the energy bound, so the search cannot cycle.
    """
    cfg, ladder = run.settings, run.ladder
    path, twin, found = [], None, None  # path[i] holds the row with ladder[i] functions.

    def judge_all(others):
        return {n: _verdict(n, path[-1], others, tolerance[n], cfg["safety"]) for n in QUANTITIES}

    def relevant(row):
        return any(cfg["safety"] * abs(row[n] - path[-1][n]) > tolerance[n] for n in QUANTITIES)

    try:
        while True:
            last = len(path) == len(ladder)
            if not last:
                path.append(run(path[-1] if path else None, ladder[len(path)], r_min, r_max, "grow", cfg["seed"]))
                last = len(path) == len(ladder)
            replaced = True
            while replaced:
                replaced, others = False, {"density": path[-3:-1][::-1]}
                found = judge_all(others)
                settled = [q["reason"]["code"] == "budget" for q in found.values()]
                if len(path) < 3 or not (any(settled) if last else all(settled)):
                    break
                base, size = (path[-2], ladder[-1]) if last else (path[-1], ladder[len(path)])
                for purpose in ("longer", "shorter"):
                    other = run(base, size, r_min, r_max, purpose, cfg["seed"])
                    others[purpose] = [other]
                    found = judge_all(others)
                    if relevant(other) and other["energy"] < path[-1]["energy"]:
                        r_min, r_max, twin, replaced = other["r_min"], other["r_max"], None, True
                        path[-1:] = [other] if last else [path[-1], other]
                        last = len(path) == len(ladder)
                        break
                if not replaced:
                    if not any(q["reason"]["code"] == "budget" for q in found.values()):
                        break
                    twin = run(twin, path[-1]["requested"], r_min, r_max, "seed", cfg["seed"] + 1)
                    others["seed"] = [twin]
                    found = judge_all(others)
                    if all(q["verdict"] == "converged" for q in found.values()):
                        return found
            if last:
                return found
    except _Budget:
        return found


def judge(problem, r_min, r_max, tolerance, method="strict", **settings):
    """Run one stopping rule. The rule receives the problem and tolerances, never a reference value."""
    check_problem(problem)
    _check_range(r_min, r_max)
    if method not in METHODS or set(settings) - set(DEFAULTS):
        raise ValueError("지원하지 않는 판정 방법이나 설정입니다.")
    if set(tolerance) != set(QUANTITIES) or not all(0 < t < math.inf for t in tolerance.values()):
        raise ValueError("에너지와 세 거리의 양수 허용치를 각각 지정하세요.")
    cfg = {**DEFAULTS, **settings}
    if (cfg["start"] < 2 or cfg["growth"] < 1.1 or cfg["max_basis"] < cfg["start"] * cfg["growth"] ** 2 + 1
            or cfg["trials"] < 1 or cfg["extend"] <= 1 or cfg["safety"] < 1
            or type(cfg["seed"]) is not int):
        raise ValueError("기저 수, 증가율, 후보 수, 확장 배율, 계산 한도 또는 난수 시드를 확인하세요.")
    run = _Runs(problem, cfg)
    if cfg["max_solves"] < len(run.ladder):
        raise ValueError("계산 한도가 기저를 키우는 데 필요한 횟수보다 적습니다.")
    if method == "strict":
        quantities = _strict(run, r_min, r_max, tolerance)
    else:
        quantities = _simple(run, r_min, r_max, tolerance, method == "first_small_change")
    return {"method": method, "problem": problem, "symmetry_images": len(run.h.group),
            "conditions": {"r_min": r_min, "r_max": r_max, "tolerance": dict(tolerance), **cfg},
            "quantities": quantities, "cost": run.cost(), "calculations": run.rows}

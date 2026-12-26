"""Paired two-cohort contrasts, transition influence and within-user selection sensitivity."""
from collections import Counter
from fractions import Fraction
import math
from random import Random
from statistics import NormalDist


CHANGES = ((0, 1), (0, 2), (0, 3), (0, 4), (1, 4), (2, 3))
DRAWS = 5000
SEED = 8675309


def table(rows):
    counts = Counter()
    for m, a, b, n in rows:
        if (any(type(x) is not int for x in (m, a, b, n)) or m not in (0, 1) or n <= 0
                or a not in range(5) or (a != b and (a, b) not in CHANGES) or (m, a, b) in counts):
            raise ValueError("Invalid or duplicate paired event state")
        counts[m, a, b] = n
    return counts


def marginal(counts, late, hold=None):
    groups = [[0] * 5 for _ in range(2)]
    for (m, a, b), count in counts.items():
        groups[m][b if late and (a, b) != hold else a] += count
    return groups


def cells(states, restrict):
    low_no, low_yes, high_no, early, moved = states
    high = early if restrict else early + moved
    low = low_yes + (moved if restrict else 0)
    return [[high, high + high_no], [low, low + low_no]]


def contrast(groups):
    rates, differences = [], []
    for restrict in (False, True):
        data = [cells(g, restrict) for g in groups]
        rates.append(data)
        gaps = [100 * (a / h - b / l) for ((a, h), (b, l)) in data]
        differences.append(gaps[1] - gaps[0])
    return dict(full=differences[0], pre=differences[1], r=differences[1] - differences[0], rates=rates)


def verify_arithmetic(counts, windows, hold=None):
    """Recount by membership. Compute the exact effect of moving buyers, without subtracting four rates."""
    effect = Fraction()
    for time, window in enumerate(windows):
        for cohort in range(2):
            h = l = nh = nl = moves = 0
            for (m, a, b), n in counts.items():
                if m != cohort:
                    continue
                s = (a, b)[time] if (a, b) != hold else a
                h += n * (s >= 2)
                l += n * (s < 2)
                nh += n * (s == 2)
                nl += n * (s == 0)
                moves += n * (s == 4)
            for pre in (0, 1):
                high, low = h - pre * moves, l + pre * moves
                if window["rates"][pre][cohort] != [[high - nh, high], [low - nl, low]]:
                    raise ValueError("Event group denominators disagree")
            change = -100 * moves * (Fraction(nh, h * (h - moves)) + Fraction(nl, l * (l + moves)))
            effect += change if cohort == time else -change
    c = windows[1]["r"] - windows[0]["r"]
    if abs(c - float(effect)) > 1e-9:
        raise ValueError("Event contrast disagrees with buyer transfer identity")
    return float(effect)


def estimate(counts, hold=None):
    windows = [contrast(marginal(counts, late, hold)) for late in (False, True)]
    return verify_arithmetic(counts, windows, hold), windows


def optional(counts, hold=None):
    try:
        return estimate(counts, hold)[0]
    except ZeroDivisionError:
        return None


def paired_interval(counts, windows, c, family):
    # One user contributes to all four contrasts in their cohort. Square AFTER summing.
    variance = 0.0
    for (m, a, b), n in counts.items():
        gradient = 0.0
        for time, s in enumerate((a, b)):
            for pre in (0, 1):
                low = int(s < 2 or (s == 4 and pre))
                y, size = windows[time]["rates"][pre][m][low]
                residual = int(s in (1, 3, 4)) - y / size
                sign = (1 if m == time else -1) * (1 if pre != low else -1)
                gradient += sign * residual / size
        variance += n * gradient**2
    margin = NormalDist().inv_cdf(1 - 0.025 / family) * 100 * math.sqrt(variance)
    return [c - margin, c + margin] if margin else None


def analyze(src, thresholds, family):
    if len(src["selected"]) != len(thresholds):
        raise ValueError("Missing threshold analysis")
    grids = [table(rows) for rows in src["selected"]]
    counts = grids[0]
    first, every = table(src["earliest"]), table(src["every"])
    if any(g.total() != counts.total() for g in [*grids[1:], first]) or counts - every or first - every:
        raise ValueError("Inconsistent user or key totals")
    try:
        c, windows = estimate(counts)
    except ZeroDivisionError as exc:
        raise ValueError("Cannot estimate a contrast with an empty high or low group") from exc
    transitions = []
    for a, b in CHANGES:
        n = [counts[m, a, b] for m in (0, 1)]
        held = optional(counts, (a, b)) if sum(n) else c
        transitions.append(dict(before=a, after=b, n=n, held=held, influence=None if held is None else c - held))
    leading = max((r for r in transitions if r["influence"] and sum(r["n"])),
                  key=lambda r: abs(r["influence"]), default=None)
    changes = [sum(row["n"][m] for row in transitions) for m in (0, 1)]
    cap = 100 * sum(changes[m] / size for mode in windows[0]["rates"] for m in range(2)
                    for _, size in mode[m])
    if abs(c) > cap + 1e-9:
        raise ValueError("Observed change exceeds the count bound")
    return dict(users=counts.total(), keys=every.total(), windows=windows, c=c, changed=changes,
                cap=cap, interval=paired_interval(counts, windows, c, family) if min(changes) >= 30 else None,
                transitions=transitions, leading=leading, first=optional(first), every=optional(every),
                thresholds=[optional(g) for g in grids])


def redraw(src):
    """Draw a key uniformly per user via grouped conditional binomials, never resampling users."""
    rng = Random(SEED)
    if not hasattr(rng, "binomialvariate"):
        raise ValueError("Event key draws require Python 3.12 or newer")
    every = Counter()
    fixed = Counter()
    random_groups = []
    users = 0
    for options, n in src["profiles"]:
        if type(n) is not int or n <= 0:
            raise ValueError("Invalid option count")
        freq = table(options)
        users += n
        for key, k in freq.items():
            every[key] += k * n
        if len(freq) == 1:
            fixed[next(iter(freq))] += n
        else:
            total = freq.total()
            steps = []
            for key, k in freq.items():
                steps.append((key, k / total))
                total -= k
            if not steps:
                raise ValueError("Missing options")
            random_groups.append((n, steps))
    if users != table(src["earliest"]).total() or every != table(src["every"]):
        raise ValueError("User options disagree with original counts")
    values = []
    for _ in range(DRAWS):
        sample = fixed.copy()
        for remaining, steps in random_groups:
            for key, probability in steps:
                take = remaining if probability == 1 else rng.binomialvariate(remaining, probability)
                sample[key] += take
                remaining -= take
                if not remaining:
                    break
        try:
            short, long = (contrast(marginal(sample, t))["r"] for t in (False, True))
            values.append(long - short)
        except ZeroDivisionError:
            continue
    values.sort()
    return dict(draws=DRAWS, seed=SEED, valid=len(values), positive=sum(v > 1e-10 for v in values),
                quantiles=[values[round((len(values)-1)*p)] for p in (0.025, 0.5, 0.975)] if values else [])

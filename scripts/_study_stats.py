"""Unit-level inference and bounded, review-selected sensitivity analyses."""
from collections import Counter
import math
from random import Random
from statistics import NormalDist

import _event_analysis as event

DRAWS = 3000
SEED = 14371


def resample(strata, statistic):
    """Resample whole observational units within a stratum, using grouped multinomial draws."""
    rng = Random(SEED)
    if not hasattr(rng, "binomialvariate"):
        raise ValueError("Study resampling requires Python 3.12 or newer")
    schemes = []
    for counts in strata:
        n = counts.total()
        remain = n
        scheme = []
        for key, k in sorted(counts.items()):
            if type(k) is not int or k <= 0:
                raise ValueError("Invalid sampling weight")
            scheme.append((key, k / remain))
            remain -= k
        if n < 2:
            raise ValueError("Each resampling stratum must have at least two units")
        schemes.append((n, scheme))
    draws = []
    for _ in range(DRAWS):
        sample = []
        for remain, scheme in schemes:
            counts = Counter()
            for key, p in scheme:
                k = remain if p == 1 else rng.binomialvariate(remain, p)
                if k:
                    counts[key] = k
                    remain -= k
                if not remain:
                    break
            sample.append(counts)
        try:
            value = statistic(sample)
        except ZeroDivisionError:
            continue
        if not math.isfinite(value):
            raise ValueError("Nonfinite bootstrap estimate")
        draws.append(value)
    draws.sort()
    # Withhold a percentile range if substantial mass falls on undefined samples.
    interval = None
    if len(draws) >= 0.95*DRAWS and draws[0] != draws[-1]:
        interval = [draws[round(p*(len(draws)-1))] for p in (0.025, 0.975)]
    return dict(seed=SEED, draws=DRAWS, valid=len(draws), interval=interval)


def moments(freq):
    n = freq.total()
    center = math.fsum(v*k for v, k in freq.items()) / n
    variance = math.fsum((v-center)**2*k for v, k in freq.items()) / (n-1)
    return center, variance/n


def mean_effect(freqs):
    means = [math.fsum(v*k for v, k in freq.items())/freq.total() for freq in freqs]
    return means[-1] - (means[0] if len(means) > 1 else 0)


def unit_samples(src, paired):
    strata = [Counter() for _ in range(1 if paired else 2)]
    if len(src["samples"]) != len(strata):
        raise ValueError("Unexpected unit structure")
    weighted = [Counter(), Counter()]
    raw = [Counter(), Counter()]
    for j, rows in enumerate(src["samples"]):
        for row in rows:
            n = row[-1]
            if len(row) != (5 if paired else 3) or type(n) is not int or n <= 0:
                raise ValueError("Invalid unit sample")
            for index in range(2 if paired else 1):
                x, times = row[2*index:2*index+2]
                if not math.isfinite(x) or type(times) is not int or times < 1:
                    raise ValueError("Invalid measurement summary")
                weighted[j+index][x] += times*n
                raw[j+index][x] += n
            strata[j][row[2]-row[0] if paired else row[0]] += n
    if sum(g.total() for g in strata) != src["units"]:
        raise ValueError("Unit totals disagree")
    return strata, raw, weighted


def analyze_units(src, paired, family):
    strata, raw, weighted = unit_samples(src, paired)
    estimate = mean_effect(strata)
    if not math.isclose(estimate, mean_effect(raw), rel_tol=1e-9, abs_tol=1e-10):
        raise ValueError("Group margin and unit calculations disagree")
    margin = NormalDist().inv_cdf(1 - 0.025/family) * math.sqrt(sum(moments(f)[1] for f in strata))
    return dict(estimate=estimate, units=src["units"], groups=[g.total() for g in raw],
                means=[moments(g)[0] for g in raw], weighted=mean_effect(weighted),
                interval=[estimate-margin, estimate+margin] if margin and min(g.total() for g in strata) >= 30 else None,
                bootstrap=resample(strata, mean_effect), repeated=src["repeated"], excluded=src["excluded"],
                missing=sum(f["missing_id"]+f["missing_value"] for f in src["files"]))


def remove_extremes(freq, trim):
    out = freq.copy()
    for reverse in (False, True):
        amount = trim
        for x in sorted(freq, reverse=reverse):
            k = min(out[x], amount)
            out[x] -= k
            amount -= k
            if not amount:
                break
    return +out


def extra_units(src, paired, choice):
    strata, _, _ = unit_samples(src, paired)
    if choice == "trim":
        trims = [g.total() // 10 for g in strata]
        return dict(trim=trims, effect=mean_effect([remove_extremes(g, k) for g, k in zip(strata, trims, strict=True)]))
    if choice == "median":
        return dict(effect=mean_effect([remove_extremes(g, (g.total()-1)//2) for g in strata]))
    if choice != "influence":
        raise ValueError("Unknown measurement experiment")
    estimates = []
    effect = mean_effect(strata)
    for j, g in enumerate(strata):
        center = moments(g)[0]
        sign = 1 if j == len(strata)-1 else -1
        estimates.extend(effect + sign*(center-x)/(g.total()-1) for x in (min(g), max(g)))
    return dict(low=min(estimates), high=max(estimates))


def cohort_strata(table):
    return [Counter({k: n for k, n in table.items() if k[0] == m}) for m in range(2)]


def fast_c(strata):
    table = strata[0] + strata[1]
    return event.contrast(event.marginal(table, True))["r"] - event.contrast(event.marginal(table, False))["r"]


def split_effect(windows):
    parts = [0., 0.]
    for time, window in enumerate(windows):
        for pre, groups in enumerate(window["rates"]):
            for cohort, cells in enumerate(groups):
                for low, (y, n) in enumerate(cells):
                    sign = (1 if cohort == time else -1) * (1 if pre != low else -1)
                    parts[low] += sign * 100 * y/n
    return parts


def episode(src, j):
    original = Counter()
    clipped = Counter()
    for m, a, b, x, y, n in src["episodes"][j]:
        original[m, a, b] += n
        clipped[m, x, y] += n
    if original != event.table(src["selected"][0]):
        raise ValueError("Inactivity restriction lost or changed users")
    event.table([[*key, n] for key, n in clipped.items()])
    return dict(estimate=event.optional(clipped),
                changed=sum(n for (_, a, b), n in clipped.items() if a != b),
                affected=sum(n for _, a, b, x, y, n in src["episodes"][j] if (a, b) != (x, y)))


def analyze_events(src, data, family):
    result = event.analyze(src, data["thresholds"], family)
    counts = event.table(src["selected"][0])
    earlier = event.marginal(counts, False)
    for movement in result["transitions"]:
        movement["risk"] = [row[movement["before"]] for row in earlier]
    parts = split_effect(result["windows"])
    if not math.isclose(sum(parts), result["c"], abs_tol=1e-9):
        raise ValueError("Rate contributions disagree")
    if src["coverage_seconds"] < data["days"][-1]*86400-1:
        raise ValueError("Follow-up too short")
    result.update(estimate=result["c"], units=result["users"], contributions=parts,
                  bootstrap=resample(cohort_strata(counts), fast_c), episode=episode(src, 0),
                  gaps=src["gaps"], multiple=src["multiple"], tied=src["tied"],
                  coverage=src["coverage_seconds"]/86400, files=src["files"])
    for key in ("missing", "missing_purchases", "rows"):
        result[key] = sum(f[key] for f in src["files"])
    return result


def extra_events(src, choice):
    if choice == "timeouts":
        return dict(episodes=[episode(src, j) for j in range(1, len(src["episodes"]))])
    counts = event.table(src["selected"][0])
    if choice == "cohorts":
        contributions = []
        for m in (0, 1):
            fixed = Counter()
            for (group, a, b), n in counts.items():
                fixed[group, a, a if group == m else b] += n
            contributions.append(event.optional(fixed))
        return dict(held=contributions)
    if choice != "paired_timeout":
        raise ValueError("Unknown event experiment")
    # The same sampled users enter the original and the restricted analysis.
    joint = Counter({tuple(r[:-1]): r[-1] for r in src["episodes"][0]})
    def delta(draw):
        a, b = Counter(), Counter()
        for (m, i, j, x, y), n in (draw[0]+draw[1]).items():
            a[m, i, j] += n
            b[m, x, y] += n
        return fast_c(cohort_strata(b)) - fast_c(cohort_strata(a))
    strata = cohort_strata(joint)
    try:
        value = delta(strata)
    except ZeroDivisionError:
        value = None
    return dict(delta=value, bootstrap=resample(strata, delta))


def analyze(observations):
    plan = observations["plan"]
    sources = observations["sources"]
    family = len(sources)
    rows = []
    for config, src in zip(plan["data"]["sources"], sources, strict=True):
        if len(src["files"]) != len(config["files"]):
            raise ValueError("Source file list changed")
        if plan["design"] == "events":
            result = analyze_events(src, plan["data"], family)
        else:
            result = analyze_units(src, plan["design"] == "paired", family)
            result["rows"] = sum(f["rows"] for f in src["files"])
        rows.append(dict(label=config["label"], **result))
    return rows


def experiments(design):
    if design == "events":
        return {"timeouts": "Repeat the contrast with the remaining inactivity thresholds.",
                "paired_timeout": "Estimate the paired difference between the first inactivity rule and original keys with a unit bootstrap.",
                "cohorts": "Hold all transitions fixed in each cohort separately and recompute the contrast."}
    return {"median": "Use medians of within-pair differences or group medians instead of means.",
            "trim": "Remove the lowest and highest ten percent of unit summaries per stratum.",
            "influence": "Compute the range of the effect after deleting any one independent unit."}


def follow_up(observations, choice):
    design = observations["plan"]["design"]
    if choice not in experiments(design):
        raise ValueError("Unsupported follow-up")
    return [extra_events(src, choice) if design == "events" else extra_units(src, design == "paired", choice)
            for src in observations["sources"]]

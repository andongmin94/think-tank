"""Exploratory subgroup checks for a fixed threshold on a retained public CSV."""

from collections import Counter
from contextlib import closing
import csv
import math
import sqlite3
from statistics import NormalDist

import _scholar_large as large


def validate(plan, table):
    fields = {"group", "score", "outcome", "positive", "negative", "groups", "thresholds", "primary",
              "question", "hypothesis", "queries", "stratum"}
    if not isinstance(plan, dict) or set(plan) != fields:
        raise ValueError("Use the classification plan fields in the README.")
    strata = plan["stratum"]
    if strata is not None and (not isinstance(strata, dict) or set(strata) != {"column", "value"}):
        raise ValueError("Specify one subgroup column and level or null.")
    cols = [plan[k] for k in ("group", "score", "outcome")] + ([strata["column"]] if strata else [])
    groups, cuts = plan["groups"], plan["thresholds"]
    if not isinstance(groups, list) or not isinstance(cuts, list):
        raise ValueError("Supply ordered arrays of group labels and thresholds.")
    labels = [plan["positive"], plan["negative"], *groups, *cols] + ([strata["value"]] if strata else [])
    if (any(not isinstance(x, str) or not x.strip() or not x.isprintable() or len(x) > 120 for x in labels)
            or len(set(cols)) != len(cols) or not set(cols) <= set(table["columns"])
            or table["column_types"][plan["score"]] not in {"INTEGER", "REAL"}
            or plan["positive"] == plan["negative"] or not 2 <= len(groups) <= 24 or len(set(groups)) != len(groups)):
        raise ValueError("Use distinct public columns, a numeric score, two labels and 2-24 distinct groups.")
    if (not 2 <= len(cuts) <= 12 or any(type(x) not in (float, int) or not math.isfinite(x)
                                       for x in [*cuts, plan["primary"]])
            or sorted(set(cuts)) != cuts or plan["primary"] not in cuts):
        raise ValueError("Specify 2-12 increasing finite cutoffs including the primary cutoff.")
    for key in ("question", "hypothesis"):
        if not isinstance(plan[key], str) or not 3 <= len(plan[key].strip()) <= 1200:
            raise ValueError("Specify the question and provisional hypothesis.")


def observations(project, table, plan):
    """Compare Python cell frequencies with an independent SQLite GROUP BY, including zeros."""
    validate(plan, table)
    large.validate(table, project, verify=True)
    path = large._path(project)
    strata = plan["stratum"]
    cols = [plan[k] for k in ("group", "score", "outcome")] + ([strata["column"]] if strata else [])
    if any(table["missing_values"][c] for c in cols):
        raise ValueError("This analysis requires complete selected columns. No implicit exclusions are allowed.")
    labels = (plan["negative"], plan["positive"])
    freq = Counter()
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            g, score, label, *extra = (row[c].strip() for c in cols)
            score = float(score)
            if not math.isfinite(score) or label not in labels or g not in plan["groups"]:
                raise ValueError("A group, score or outcome lies outside the declared domain.")
            freq[(g, score, label == labels[1], not strata or extra[0] == strata["value"])] += 1
    if len({key[0] for key in freq}) != len(plan["groups"]) or sum(freq.values()) != table["row_count"]:
        raise ValueError("Declared groups and complete input must match.")
    if strata and not any(k[3] for k in freq):
        raise ValueError("The requested subgroup is empty.")
    # Names must be real CSV headers. All user-supplied comparison values are bound, never SQL.
    with closing(sqlite3.connect("", cached_statements=0)) as db:
        large._load(db, path, table)
        db.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 2)
        db.execute("PRAGMA query_only=ON")
        g, x, y, *part = ['"' + c.replace('"', '""') + '"' for c in cols]
        subset = f"CAST({part[0]} AS TEXT) = ?" if strata else "1"
        sql = (f"SELECT CAST({g} AS TEXT), {x}, CAST({y} AS TEXT) = ?, {subset}, count(*) "
               "FROM observations GROUP BY 1,2,3,4")
        params = [labels[1]] + ([strata["value"]] if strata else [])
        check = {(a, b, bool(c), bool(d)): n for a, b, c, d, n in db.execute(sql, params)}
        if check != freq:
            raise ValueError("Python and SQLite disagree on the grouped input.")
    return freq


def cells(freq, cut, *, subset=False):
    by = Counter()
    for (g, score, outcome, included), n in freq.items():
        if not subset or included:
            by[g, score >= cut, outcome] += n
    return {g: [by[g, flag, y] for flag in (True, False) for y in (True, False)]
            for g, _, _, _ in freq}


def ratio(a, b):
    return a / b if b else None


def wilson(a, n):
    z = NormalDist().inv_cdf(.975)
    center = (a + z*z/2) / (n + z*z)
    radius = z * math.sqrt(a*(n-a)/n + z*z/4) / (n + z*z)
    return center - radius, center + radius


def contrast(counts):
    """Pointwise Newcombe hybrid score interval, without continuity correction."""
    from scipy.stats import fisher_exact

    a, b, c, d = counts
    n, m = a+b, c+d
    p, q = ratio(a, n), ratio(c, m)
    out = dict(cells=counts, n=n+m, prevalence=ratio(a+c, n+m), precision=p, recall=ratio(a, a+c),
               fpr=ratio(b, b+d), below=q, difference=None, ci=None, p=None)
    if n and m:
        lo, hi = wilson(a, n)
        lower, upper = wilson(c, m)
        out.update(difference=p-q, ci=[p-q-math.hypot(p-lo, upper-q), p-q+math.hypot(hi-p, q-lower)],
                   p=float(fisher_exact([[a, b], [c, d]], alternative="two-sided").pvalue))
    return out


def holm(rows):
    """Preserve the planned family size even when a contrast has no support."""
    adjusted = 0.
    for i, row in enumerate(sorted(rows, key=lambda x: x["p"] if x["p"] is not None else 1.)):
        if row["p"] is None:
            row["holm"] = None
        else:
            adjusted = min(1., max(adjusted, (len(rows)-i)*row["p"]))
            row["holm"] = adjusted


def heterogeneity(tables):
    """Likelihood ratio for a common log odds ratio vs one slope per informative group."""
    from scipy.optimize import brentq
    from scipy.special import expit
    from scipy.stats import chi2

    usable = {g: t for g, t in tables.items() if all((t[0]+t[1], t[2]+t[3], t[0]+t[2], t[1]+t[3]))}
    result = dict(groups=list(usable), df=max(len(usable)-1, 0), deviance=None, p=None, small_expected=None)
    if len(usable) < 2:
        return result

    def fitted(beta):
        for a, b, c, d in usable.values():
            n, m = a+b, c+d
            # The intercept score equates fitted and observed positives within each group.
            alpha = brentq(lambda x, n=n, m=m, y=a+c: n*expit(x+beta) + m*expit(x) - y, -100, 100)
            yield (n*expit(alpha+beta), n*expit(-alpha-beta), m*expit(alpha), m*expit(-alpha))

    def score(beta):
        return sum(t[0]-fit[0] for t, fit in zip(usable.values(), fitted(beta), strict=True))

    if not score(-40) > 0 > score(40):
        return result
    expected = list(fitted(brentq(score, -40, 40)))
    dev = max(0., 2*math.fsum(v*math.log(v/e) for t, fit in zip(usable.values(), expected, strict=True)
                              for v, e in zip(t, fit, strict=True) if v))
    result.update(deviance=dev, p=float(chi2.sf(dev, result["df"])),
                  small_expected=sum(int(v < 5) for t in expected for v in t))
    return result


def explore(plan, freq):
    table = cells(freq, plan["primary"])
    return {g: {"cells": table[g], "n": sum(table[g]), "distinct_scores": len({k[1] for k in freq if k[0] == g})}
            for g in plan["groups"]}


def analysis(plan, freq):
    grid = []
    for cut in plan["thresholds"]:
        table = cells(freq, cut)
        for group in plan["groups"]:
            grid.append({"group": group, "cut": cut, **contrast(table[group])})
    holm(grid)
    return {"grid": grid, "interaction": heterogeneity(cells(freq, plan["primary"]))}


def followups(plan):
    options = {"rank": "Compute within-group ROC AUC of the raw score with half credit for ties, no cutoff.",
               "omit": "Refit the common-odds heterogeneity check omitting each group once, at the primary cutoff."}
    if plan["stratum"]:
        options["subset"] = "Repeat all primary contrasts within the declared subgroup only."
    return options


def followup(plan, freq, choice):
    if choice not in followups(plan):
        raise ValueError("Unknown follow-up.")
    if choice == "subset":
        table = cells(freq, plan["primary"], subset=True)
        return {g: {"cells": table[g], "difference": contrast(table[g])["difference"]} for g in plan["groups"]}
    if choice == "omit":
        table = cells(freq, plan["primary"])
        return {g: heterogeneity({k: t for k, t in table.items() if k != g}) for g in plan["groups"]}
    return {g: ranks(freq, g)[0] for g in plan["groups"]}


def ranks(freq, group):
    """AUC and DeLong variance via placements, retaining ties and frequency weights."""
    counts = Counter()
    for (g, score, y, _), count in freq.items():
        if g == group:
            counts[score, y] += count
    pos, neg = (sum(n for (_, y), n in counts.items() if y == label) for label in (True, False))
    if not pos or not neg:
        return None, None
    wins = seen_pos = seen_neg = 0
    placements = []
    for score in sorted({s for s, _ in counts}):
        t, f = counts[score, True], counts[score, False]
        wins += t*(2*seen_neg+f)
        placements.append((t, (seen_neg+f/2)/neg, f, (pos-seen_pos-t/2)/pos))
        seen_pos, seen_neg = seen_pos+t, seen_neg+f
    auc = wins / (2*pos*neg)
    if min(pos, neg) < 2:
        return auc, None
    var = math.fsum(t*(p-auc)**2/(pos*(pos-1)) + f*(q-auc)**2/(neg*(neg-1))
                    for t, p, f, q in placements)
    return auc, var or None


def normal_ci(estimate, variance, family=1, bound=1.):
    if not variance:
        return None
    half = NormalDist().inv_cdf(1-.025/family) * math.sqrt(variance)
    return [max(-bound, estimate-half), min(bound, estimate+half)]


def compare(plan, freq, groups, other=None):
    """Post-review comparisons. The first group is shared across all direct contrasts."""
    subset = bool(plan["stratum"])
    if (len(groups) < 2 or len(set(groups)) != len(groups) or not set(groups) <= set(plan["groups"])
            or (other and not subset)):
        raise ValueError("Use distinct planned groups. Standardization needs two levels of a stratum.")
    family = (len(groups)-1)*(2+int(subset))
    summary, direct = {}, {}
    for name, data, restrict in [("full", freq, False), ("subset", freq, True), ("other", other, True)]:
        if name == "subset" and not subset or data is None:
            continue
        table = cells(data, plan["primary"], subset=restrict)
        summary[name] = {g: contrast(table[g]) for g in groups}
    for g in groups:
        auc, var = ranks(freq, g)
        ci = normal_ci(auc, var)
        if ci:
            ci[0] = max(ci[0], 0.)
        summary["full"][g].update(auc=auc, auc_variance=var, auc_ci=ci)

    def gap_variance(row):
        a, b, c, d = row["cells"]
        if min(a, b, c, d) < 5:
            return None
        return a*b/(a+b)**3 + c*d/(c+d)**3

    for name in ("full", "subset", "auc"):
        if name == "subset" and not subset:
            continue
        table = summary["full" if name == "auc" else name]
        metric = "auc" if name == "auc" else "difference"
        direct[name] = {}
        for g in groups[1:]:
            x, y = table[groups[0]], table[g]
            diff = None if None in (x[metric], y[metric]) else x[metric]-y[metric]
            var = [r["auc_variance"] if name == "auc" else gap_variance(r) for r in (x, y)]
            ci = None if None in var else normal_ci(diff, sum(var), family, 1. if name == "auc" else 2.)
            direct[name][g] = dict(estimate=diff, ci=ci)
    result = dict(summary=summary, direct=direct, family=family)
    if other:
        left, right = summary["subset"], summary["other"]
        if any(r["difference"] is None for rows in (left, right) for r in rows.values()):
            raise ValueError("Both levels need support on each side of the cutoff in every selected group.")
        n = sum(r["n"] for r in left.values())
        total = n + sum(r["n"] for r in right.values())
        weight = n / total
        gaps = {g: weight*left[g]["difference"]+(1-weight)*right[g]["difference"] for g in groups}
        result.update(weight=weight, total=total, excluded=sum(r["n"] for r in summary["full"].values())-total,
                      standardized=gaps)
    return result

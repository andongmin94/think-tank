"""Sensitivity to cohort assignment, left truncation and linkage of repeated records."""
from collections import Counter
import math

import _event_analysis as event
import _study_stats as stats


def later_groups(src):
    groups = [Counter(), Counter()]
    for m, a, b, clean, n in src["later"]:
        if clean not in (0, 1) or (m, a, b) in groups[clean]:
            raise ValueError("Invalid or duplicate history stratum")
        groups[clean][m, a, b] = n
    for cells in groups:
        event.table([[*k, n] for k, n in cells.items()])
    return groups


def describe(counts):
    return dict(estimate=event.optional(counts),
                groups=[sum(n for (j, _, _), n in counts.items() if j == m) for m in (0, 1)],
                changes=[sum(n for (j, a, b), n in counts.items() if j == m and a != b) for m in (0, 1)],
                new=[counts[m, 0, 4] for m in (0, 1)], buyers=[counts[m, 1, 4] for m in (0, 1)],
                at_risk=[sum(n for (j, a, _), n in counts.items() if j == m and a == 1) for m in (0, 1)])


def analyze(src, plan):
    base = event.table(src["selected"][0])
    first = event.table(src["earliest"])
    matrix = [[0, 0], [0, 0]]
    for start, selected, n in src["migration"]:
        if start not in (0, 1) or selected not in (0, 1) or n <= 0 or matrix[start][selected]:
            raise ValueError("Invalid cohort migration")
        matrix[start][selected] = n
    if (matrix[1][0] or [sum(r) for r in matrix] != describe(first)["groups"]
            or [sum(r) for r in zip(*matrix, strict=True)] != describe(base)["groups"]):
        raise ValueError("Cohort assignment totals disagree")
    linkage = []
    for g in src["gaps"]:
        a, b = g["before"], g["after"]
        rows = [(same, other, n) for x, y, same, other, n in src["continuity"] if (x, y) == (a, b)]
        if (sum(n for _, _, n in rows) != base[0, a, b] + base[1, a, b]
                or sum(n for _, _, n in rows) != g["n"]
                or any(s not in (-1, 0, 1) or t not in (0, 1) or n < 1 for s, t, n in rows)):
            raise ValueError("Context counts and state transitions disagree")
        linkage.append(dict(before=a, after=b, n=g["n"], known=sum(n for s, _, n in rows if s >= 0),
                            same=sum(n for s, _, n in rows if s == 1), intervening=sum(n*t for _, t, n in rows)))
    if sum(row["n"] for row in linkage) != sum(n for (_, a, b), n in base.items() if a <= 1 and b >= 2):
        raise ValueError("Missing crossing histories")
    periods = []
    for index, (minutes, rows) in enumerate(zip(plan["gaps_minutes"], src["episodes"], strict=True)):
        effect = stats.episode(src, index)
        clipped = Counter()
        for m, _, _, a, b, n in rows:
            clipped[m, a, b] += n
        detail = describe(clipped)
        if (effect["changed"] != sum(detail["changes"]) or effect["estimate"] != detail["estimate"]
                or minutes >= plan["data"]["days"][-1]*1440 and clipped != base):
            raise ValueError("Inactivity and observation windows disagree")
        periods.append(dict(minutes=minutes, affected=effect["affected"], **detail))
    active, clean = later_groups(src)
    if (active+clean).total() > base.total():
        raise ValueError("Later population exceeds all observed units")
    return dict(migration=matrix, linkage=linkage, periods=periods,
                restarted=describe(active + clean), screened=describe(clean))


def screening_effect(src):
    """Preserve dependence between the nested cohorts in each resampling draw."""
    active, clean = later_groups(src)
    strata = stats.cohort_strata(Counter({tuple(r[:-1]): r[-1] for r in src["later"]}))

    def paired(draw):
        all_units, retained = [], []
        for sample in draw:
            total, selected = Counter(), Counter()
            for (m, a, b, passed), n in sample.items():
                total[m, a, b] += n
                if passed:
                    selected[m, a, b] += n
            all_units.append(total)
            retained.append(selected)
        return stats.fast_c(retained) - stats.fast_c(all_units)

    result = dict(active=describe(active), delta=None, bootstrap=None)
    with_history, without = event.optional(clean), event.optional(active + clean)
    if with_history is not None and without is not None:
        result["delta"] = with_history - without
        if not math.isclose(paired(strata), result["delta"], abs_tol=1e-9):
            raise ValueError("Paired history comparison disagrees with grouped counts")
        if min(s.total() for s in strata) >= 2:
            result["bootstrap"] = stats.resample(strata, paired)
    return result

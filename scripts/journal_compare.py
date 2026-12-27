"""Small, deterministic checks for comparisons that change eligibility or weighting."""
from collections import defaultdict
from statistics import fmean
from journal_values import require


def balanced(rows, keys, measure):
    """Give each unit equal weight, even when units contribute different numbers of observations."""
    if not keys:
        return fmean(map(measure,rows))
    groups = defaultdict(list)
    for row in rows:
        groups[row[keys[0]]].append(row)
    return fmean(balanced(group,keys[1:],measure) for group in groups.values())


def omitted(rows, key, calculate):
    groups = sorted({row[key] for row in rows})
    require(len(groups) >= 2, "At least two units for a leave-one-unit-out comparison")
    return {x:calculate([row for row in rows if row[key] != x]) for x in groups}


def matched(rows, reference, scores, tolerance, *, strata=None):
    """Give every ordering the coverage of a fixed screen. Ties follow original input order."""
    groups = defaultdict(list)
    for i,row in enumerate(rows):
        groups[row[strata] if strata else None].append(i)
    selected = {key:set() for key in scores}
    for group in groups.values():
        keep = [j for j in group if rows[j][reference] <= tolerance]
        for key in scores:
            order = sorted(group,key=lambda i,k=key:rows[i][k])
            selected[key].update(order[:len(keep)])
    require(selected[reference] == {i for i,x in enumerate(rows) if x[reference] <= tolerance},
            "Coverage mismatch")
    return selected


def direction(x, eps=1e-10):
    return (x>eps)-(x<-eps)

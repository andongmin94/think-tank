"""Exact small-budget averages plus nested uniform permutations for intermediate budgets."""
from itertools import combinations
from math import comb

import numpy as np

from journal_values import require


def winners(values, test):
    ties = values == values.max(axis=1,keepdims=True)
    return np.where(ties, test, 0).astype(float).sum(axis=1) / ties.sum(axis=1)


def curve(matrix, units, rng, n, outer=None):
    """Integer scores prevent rounding from silently breaking exact policy ties."""
    m = len(matrix)
    r = len(matrix[0])
    require(r > 5 and m >= 2 and units*r < 2**63 and 0 < units
            and all(len(s)==r and all(0 <= x <= units for x in s) for s in matrix),
            "Unequal repeat counts or score resolution exceeds exact integer range")
    entries = np.asarray(matrix,dtype=np.int64).T.copy()
    total = entries.sum(axis=0)
    final = None
    if outer is not None:
        hits, count = outer
        require(count > 0 and len(hits)==m and min(hits)>=0 and max(hits)<=count, "Invalid outer scores")
        final = np.asarray(hits,dtype=float)/count
    def evaluate(selected,k,keep):
        # Columns outside the selected subset are test columns only for the archival analysis.
        held = ((total-selected)/((r-k)*units)) if final is None else final
        return winners(selected[:,keep],held[...,keep])*100
    exact = {}
    all_models = np.arange(m)
    omit = []
    for k in range(1,4):
        idx = np.array(list(combinations(range(r),k)))
        sums = entries[idx].sum(axis=1)
        for size,sel in ((k,sums),(r-k,total-sums)):
            exact[size] = float(evaluate(sel,size,all_models).mean())
        if k == 1:
            for j in range(m):
                keep = np.delete(all_models,j)
                omit.append([float(evaluate(sel,size,keep).mean()) for size,sel in ((1,sums),(r-1,total-sums))])
    random = rng.permuted(np.tile(np.arange(r),(n,1)),axis=1)
    trial = entries[random].cumsum(axis=1)
    result = []
    for k in range(1,r):
        if k in exact:
            result.append([exact[k],comb(r,k),0])
        else:
            scores = evaluate(trial[:,k-1,:],k,all_models)
            result.append([float(scores.mean()),n,float(scores.std(ddof=1)/n**.5)])
    return dict(curve=result,omit=omit)

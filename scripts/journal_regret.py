"""Refit decision policies under fractional and additive loss. Held-out labels enter only evaluation."""
import math

import journal_frontier as check
import journal_thresholds as alg
import journal_transfer
from journal_values import require


def inputs(cfg, previous):
    require(cfg["comparators"] == ["Midpoint","Absolute"]
            and all(0 < lo < hi < 1 for lo,hi in cfg["ranges"])
            and cfg["ranges"][0] == previous["config"]["ranges"][0],
            "Keep the comparator definitions and reference interval")
    files = dict(previous["inputs_sha256"])
    for spec, ref in zip(cfg["additional"], previous["followup_files"], strict=True):
        require(spec["name"] == ref["dataset"] and spec["member"] == ref["member"],
                "Match the reference datasets")
        files[spec["file"]] = ref["sha256"]
    return files


def envelope(points):
    """Upper ROC hull of increasing (FP,TP) pairs. Fixed-F1 contours are lines."""
    hull = []
    for _, cell in points:
        y,x = cell[:2]
        if hull and y == hull[-1][0]:
            continue
        if hull and x == hull[-1][1]:
            hull.pop()
        while len(hull) > 1:
            b,a = hull[-2][:2]
            d,c = hull[-1][:2]
            if (d-b)*(x-c) > (y-d)*(c-a):
                break
            hull.pop()
        hull.append(cell)
    return hull


def inverse(c):
    tp,fp,p,n = c
    return (p+tp)/(2*tp), fp*p/(2*tp*n)


def continuous(cell, refs, limits):
    """Return maximum additive regret, odds attaining it and one oracle at that point."""
    if not cell[0]:
        return max((alg.f1(c,limits[1]), 1/limits[1]-1, c) for c in refs)
    u,v = inverse(cell)
    a,b = 1/limits[1]-1,1/limits[0]-1
    best, at, winner = -1, None, None
    for c in refs:
        w,s = inverse(c)
        # The difference 1/(w+s*x)-1/(u+v*x) may have an interior maximum.
        candidates = [a,b]
        if 0 < s < v:
            ratio = math.sqrt(s/v)
            root = (w-ratio*u)/(ratio*v-s)
            if a < root < b:
                candidates.append(root)
        for x in candidates:
            gap = 1/(w+s*x)-1/(u+v*x)
            if gap > best:
                best,at,winner = gap,x,c
    return best,at,list(winner)


def decide(points, limits):
    selected = alg.select(points,limits)
    refs = alg.endpoints(points,limits)
    opt = [alg.f1(c,q) for c,q in zip(refs,limits,strict=True)]
    def regret(pair):
        c = pair[1]
        return max(opt[0]-alg.f1(c,limits[0]), opt[1]-alg.f1(c,limits[1]))
    hull = envelope(points)
    return [selected["Relative"],selected["Midpoint"],min(points,key=regret)[0],
            min(points,key=lambda t:continuous(t[1],hull,limits)[0])[0]]


def collect(cfg, previous, files):
    source = previous["config"], previous["followup"]["settings"]
    recorded = previous["observations"]["panels"], previous["followup"]["observations"]
    rows = []
    for phase,datasets in enumerate((source[0]["datasets"],cfg["additional"])):
        for spec,old in zip(datasets,recorded[phase],strict=True):
            loader = journal_transfer.dataset if phase else alg.read_dataset
            raw, sample = loader(files[spec["file"]].parent,spec)
            require(sample == old["sample"] and spec["name"] == old["name"], "The cohort changed")
            for seed,train,valid,test in alg.partitions(raw,spec["block"],source[phase]["seeds"]):
                for scorer in alg.SCORERS:
                    fit = alg.fit(train,scorer)
                    sample_v = [(fit(x),y) for x,y in valid]
                    points = alg.sweep(sample_v)
                    require(check.candidates(check.by_class(valid,fit)) == points,
                            "Validation thresholds failed independent rank enumeration")
                    decisions = [decide(points,limits) for limits in cfg["ranges"]]
                    held = [(fit(x),y) for x,y in test]
                    options = alg.sweep(held)
                    require(check.candidates(check.by_class(test,fit)) == options,
                            "Test thresholds failed independent rank enumeration")
                    hull = envelope(options)
                    for j,(cuts,limits) in enumerate(zip(decisions,cfg["ranges"],strict=True)):
                        cells = [alg.classify(held,t) for t in cuts]
                        oracle = [list(c) for c in alg.endpoints(options,limits)]
                        if limits in source[0]["ranges"] and (not phase or j == 0):
                            idx = source[0]["ranges"].index(limits)
                            r = next(r for r in old["records"] if r.get("seed",r.get("split")) == seed
                                     and r["scorer"] == scorer and r.get("interval",0) == idx)
                            prior = ([pair[2] for pair in r["cells"][0]] if phase else
                                     [r["selected"][s]["test"] for s in ("Relative","Midpoint")])
                            require(cells[:2] == prior and oracle == r["oracle"], "Reference decision changed")
                        worst = [list(continuous(cell,hull,limits)) for cell in cells]
                        rows.append(dict(panel=phase,name=spec["name"],split=seed,scorer=scorer,interval=j,
                                         test=cells,oracle=oracle,loss=worst,candidates=len(points),
                                         validation=[alg.classify(sample_v,t) for t in cuts]))
    return dict(rows=rows)

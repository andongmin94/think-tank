"""Reconstruct operating points from class ranks. No use of the threshold solver's sweep or selectors."""
from bisect import bisect_left
import math

from journal_values import require
import journal_thresholds as primary
import journal_transfer as transfer


def by_class(rows,score):
    return tuple([score(x) for x,t in rows if t==label] for label in (0,1))


def candidates(groups):
    neg,pos=map(sorted,groups)
    n,p=len(neg),len(pos)
    require(n and p,"A validation or test class was lost")
    cuts=sorted(set(neg).union(pos),reverse=True)
    # Score ties are indivisible. Count inclusively by two binary searches at each distinct score.
    points=[]
    for cut in cuts[:-1]:
        tp=p-bisect_left(pos,cut)
        if tp:
            points.append((cut,(tp,n-bisect_left(neg,cut),p,n)))
    points.append((None,(p,n,p,n)))
    return points


def cell(groups,cut):
    n,p=map(len,groups)
    fp,tp=(sum(cut is None or x>=cut for x in group) for group in groups)
    return [tp,fp,p,n]


def reciprocal(counts,odds):
    tp,fp,p,n=counts
    # 2 / F1 via the false-negative and false-positive costs per detected positive.
    return 2+((p-tp)+odds*fp*p/n)/tp


def endpoints(points,limits,reported):
    best=[]
    for q,observed in zip(limits,reported,strict=True):
        odds=1/q-1
        value=min(reciprocal(c,odds) for _,c in points)
        require(any(tuple(observed)==c for _,c in points) and
                math.isclose(reciprocal(observed,odds),value,rel_tol=2e-13),
                "An endpoint optimum is not attained or is dominated")
        best.append((odds,value))
    return best


def verify_selected(points,testing,pair,limits,known=None):
    odds=[1/q-1 for q in limits]
    refs=(endpoints(points,limits,known) if known is not None else
          [(w,min(reciprocal(c,w) for _,c in points)) for w in odds])
    midpoint=math.sqrt(math.prod(odds))
    relative,mid=pair
    lookup=dict(points)
    for cut,valid,test in pair:
        require(lookup.get(cut)==tuple(valid) and cell(testing,cut)==list(test),
                "The reported cutoff and observed confusion counts differ")
    def costs(c):
        return (max(reciprocal(c,w)/best for w,best in refs),reciprocal(c,midpoint))
    r=costs(relative[1])[0]
    m=costs(mid[1])[1]
    for _,counts in points:
        a,b=costs(counts)
        require(r<=a*(1+2e-13) and m<=b*(1+2e-13),
                "A validation threshold strictly improves the chosen rule")
    return len(points)


def check_inputs(cfg,panels,root,*,primary_interval=None):
    """Reuse the declared partitions and fitted score functions, independently enumerate decisions."""
    extra=primary_interval is not None
    choices=candidate_count=curves=0
    for spec,panel in zip(cfg["datasets"],panels,strict=True):
        rows,description=(transfer.dataset if extra else primary.read_dataset)(root,spec)
        require(panel["name"]==spec["name"] and description==panel["sample"],"Different dataset or preprocessing")
        records=iter(panel["records"])
        for split,training,validation,testing in primary.partitions(rows,spec["block"],cfg["seeds"]):
            for name in primary.SCORERS:
                fit=primary.fit(training,name)
                val=by_class(validation,fit)
                test=by_class(testing,fit)
                oracle=candidates(test)
                points=None if extra else candidates(val)
                for limits in ([primary_interval] if extra else cfg["ranges"]):
                    row=next(records,None)
                    require(row and row["scorer"]==name and row["seed" if extra else "split"]==split,
                            "Split or scorer mismatch in the independent check")
                    endpoints(oracle,limits,row["oracle"])
                    if extra:
                        for divisor,pair in zip(cfg["divisors"],row["cells"],strict=True):
                            subset=tuple(g[:len(g)//divisor] for g in val)
                            candidate_count+=verify_selected(candidates(subset),test,pair,limits)
                            choices+=2
                    else:
                        pair=[]
                        for rule in ("Relative","Midpoint"):
                            item=row["selected"][rule]
                            pair.append((item["cutoff"],item["validation"],item["test"]))
                        candidate_count+=verify_selected(points,test,pair,limits,row["validation"])
                        choices+=2
                    curves+=1
        require(next(records,None) is None,"Extra scoring splits")
    return dict(decisions=choices,validation_candidates=candidate_count,test_curves=curves)

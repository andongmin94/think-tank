"""One diagnostic requested by the technical audit. No model-provided code or file paths."""
from collections import Counter
from statistics import fmean

from journal_values import number, require, table

CHOICES = {
    "oscillators":{"system":"Resolve false passes by Hamiltonian and test whether errors cluster.",
                   "seed":"Resolve three-body errors by seed, keeping repeated Hamiltonians together."},
    "thresholds":{"deletion":"Omit each whole dataset and recompute the macro comparison.",
                  "tail":"Check how often the limiting prevalence changes from validation to test."},
    "linkage":{"leverage":"Trace sign reversals to the states of single omitted IDs in the holdout.",
               "high_low":"Split the signed change by high and low group rate terms."},
    "measurements":{"sign":"Count directions of individual differences or pairwise superiority.",
                    "weights":"Check sign and magnitude changes under row weighting."}
}


def physics(plan,values,choice):
    import journal_oscillators as osc
    groups = {}
    for i,_,seed,early,late in values["rows"]:
        s=plan["systems"][i]
        if len(s["masses"])!=3:
            continue
        name=i+1 if choice=="system" else seed
        groups.setdefault(name,[]).append(osc.score(s,early,late))
    rows=[]
    for name,cases in sorted(groups.items()):
        a,b,_,d=osc.counts(cases,plan["tolerance"])
        rows.append([name,len(cases),a["pass_n"],a["errors"],b["pass_n"],b["errors"],d["errors"]])
    return table("Three-body checks across both window sets",
                 ["System" if choice=="system" else "Seed","Tests","E pass","E false","V pass","V false","All false"],
                 rows,"E uses the energy step. V adds virial balance. The last column counts errors after all screens.")


def thresholds(plan,values,choice):
    import journal_thresholds as th
    limits=plan["ranges"][0]
    results=[]
    means={}
    for panel in values["panels"]:
        gaps=[]
        for model in th.SCORERS:
            changes=[]
            deltas=[]
            for r in panel["records"]:
                if r["scorer"]!=model or r["interval"]!=0:
                    continue
                def points(key,field,reference,record=r):
                    return [th.normalized(record["selected"][key][field],c,q)
                            for c,q in zip(record[reference],limits,strict=True)]
                val=points("Relative","validation","validation")
                fitted=points("Relative","test","oracle")
                if abs(val[0]-val[1])<=1e-12 or abs(fitted[0]-fitted[1])<=1e-12:
                    changes.append("tie")
                else:
                    changes.append("flip" if (val[0]-val[1])*(fitted[0]-fitted[1])<0 else "stable")
                deltas.append(min(fitted)-min(points("Midpoint","test","oracle")))
            gaps.append(fmean(deltas))
            results.append([panel["name"],model,*[changes.count(s) for s in ("flip","stable","tie")]])
        means[panel["name"]]=fmean(gaps)
    if choice=="tail":
        return table("Changes in the limiting endpoint",["Data","Score","Switched","Same","Tied"],
                     results,"We compared the worse endpoint of Relative between validation and test. "
                     "Tied denotes a difference within 1e-12 at either stage.")
    rows=[[label,number(v),number(fmean(w for name,w in means.items() if name!=label))]
          for label,v in means.items()]
    return table("Sensitivity to removing a whole dataset",["Omitted","Within","Remaining"],rows,
                 "Within is the primary difference between Relative and Midpoint averaged over scores for "
                 "the named dataset. Remaining is its equal-weight counterpart after excluding that dataset.")


def linkage(values,choice):
    import study_linkage as rules
    import study_opportunities as op
    rows=[]
    if choice=="high_low":
        for sample in values["samples"]:
            cells=op.margins(sample["pairs"])
            terms=[0.,0.]
            for index,row in enumerate(cells):
                for j in (0,1):
                    a,b=row["cells"][j]
                    c,d=row["cells"][j+2]
                    if not b or not d or terms[j] is None:
                        terms[j]=None
                    else:
                        sign=(-1)**(index.bit_count()+j+1)
                        terms[j]+=100*sign*(c/d-a/b)
            rows.append([sample["name"]+" "+sample["period"],*[number(v) for v in terms]])
        return table("Rate terms of the signed change",["Source","High","Low"],rows,
                     "We applied the signed subtractions to high and low rates separately, "
                     "including the minus sign on low rates. The sum is J before rounding.")
    holdout=next(x for x in values["samples"] if x["period"]=="Holdout")
    def estimate(data):
        full,limited=Counter(),Counter()
        for m,a,b,c,d,n in data:
            full[m,a,b]+=n
            limited[m,c,d]+=n
        return rules.compare(data,full,limited,bootstrap=False)["delta"]
    before = estimate(holdout["pairs"])
    for index,cell in enumerate(holdout["pairs"]):
        reduced=[[*r[:-1],r[-1]-(i==index)] for i,r in enumerate(holdout["pairs"]) if r[-1]>(i==index)]
        delta=estimate(reduced)
        if delta is not None and (delta>0)-(delta<0)!=(before>0)-(before<0):
            rows.append(["AB"[cell[0]],*cell[1:],number(delta)])
    if not rows:
        rows=[["None","NA","NA","NA","NA",0,"NA"]]
    return table("Holdout cells changing the sign under one omission",
                 ["Group","U short","U long","G short","G long","Count","New J"],rows,
                 "We removed a single observation at a time. Count gives the number of equivalent omissions "
                 "in the cell. State numbers follow S1 File. Undefined results are excluded.")


def measurements(plan,values,choice):
    import _study_stats as stats
    paired=plan["design"]=="paired"
    rows=[]
    for src,spec in zip(values["sources"],plan["data"]["sources"],strict=True):
        strata,_,weighted=stats.unit_samples(src,paired)
        if choice=="weights":
            a,b=stats.mean_effect(strata),stats.mean_effect(weighted)
            rows.append([spec["label"],number(a),number(b),number(b-a)])
        else:
            import bisect
            ref=Counter({0:1}) if paired else strata[0]
            keys=sorted(ref)
            counts=[0]
            for k in keys:
                counts.append(counts[-1]+ref[k])
            g=strata[-1]
            positive=sum(n*counts[bisect.bisect_left(keys,x)] for x,n in g.items())
            ties=sum(n*ref[x] for x,n in g.items())
            rows.append([spec["label"],positive,ties,ref.total()*g.total()-positive-ties])
    if choice=="weights":
        return table("Dependence on weighting",["Source","Unit","Row","Change"],rows,
                     "Change is the row-weighted estimate minus the unit-weighted estimate.")
    return table("Signs of differences",["Source","Positive","Tie","Negative"],rows,
                 "We compared complete pairs." if paired else
                 "All cross-group pairs are counted. They share units and are dependent.")


def evaluate(plan,values,choice):
    kind=plan["kind"]
    require(choice in CHOICES[kind],"Unknown diagnostic")
    if kind=="linkage":
        return linkage(values,choice)
    return {"oscillators":physics,"thresholds":thresholds,"measurements":measurements}[kind](
            plan["config"],values,choice)

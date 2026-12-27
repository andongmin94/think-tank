"""Recalculate main contrasts in S1 with separate arithmetic. Needs only the Python standard library."""
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
import json
import math
from pathlib import Path
import statistics
import sys


def check(condition,text):
    if not condition:
        raise ValueError(text)


def matches(text,x,digits=4):
    if x is None:
        return text=="NA"
    # Tiny, nonzero values are printed to three significant digits rather than as zeros.
    if str(text)=="0":
        return abs(x)<1e-13
    unit=10**-digits
    error=abs(x)*.005 if abs(x)<.5*unit else .500001*unit
    return abs(float(text)-float(x))<=error


def oscillator_reference(s):
    """Use the energy derivative of the normal-mode trace for every pair."""
    m=s["masses"]
    a=[1/m[i]+1/m[j] for i,j in combinations(range(len(m)),2)]
    k=s["springs"]
    product=0
    if len(m)==3:
        g=sum(1/(x*y) for x,y in combinations(m,2))
        product=math.sqrt(g*sum(x*y for x,y in combinations(k,2)))
        a=[x+g*(sum(k)-y)/product for x,y in zip(a,k,strict=True)]
    trace=sum(2*x*(1/m[i]+1/m[j]) for x,(i,j) in zip(k,combinations(range(len(m)),2),strict=True))
    root=math.sqrt(trace+4*product)
    return [math.sqrt(1.5*v/root) for v in a]


def physics(s1):
    cfg=s1["config"]
    tau=cfg["tolerance"]
    by_group=defaultdict(list)
    expected={(i,j,t) for i,s in enumerate(cfg["systems"]) for j in range(len(cfg["windows"]))
              for t in ([0] if len(s["masses"])==2 else cfg["seeds"])}
    rows=s1["observations"]["rows"]
    for i,j,seed,first,last in rows:
        key=i,j,seed
        check(key in expected,"Missing, repeated or extra condition")
        expected.remove(key)
        system=cfg["systems"][i]
        ref=oscillator_reference(system)
        v=sum(k*x*x for k,x in zip(system["springs"],last[1:-1],strict=True))
        good=last[-1]>first[-1] and abs(first[0]-last[0])<=tau*last[0]
        balanced=abs((last[0]-v)-v)<=tau*last[0]
        length=all(abs(a-b)<=tau*b for a,b in zip(first[1:-1],last[1:-1],strict=True))
        error=max(abs(x-t)/t for x,t in zip(last[1:-1],ref,strict=True))
        label=cfg["windows"][j][0].capitalize()+" "+str(len(system["masses"]))
        by_group[label].append((error,[good,good and balanced,good and length,good and balanced and length]))
    check(not expected,"Incomplete sweep")
    report=s1["measurements"][1]["rows"]
    names=["Energy","Energy + virial","Energy + lengths","All three"]
    seen=set()
    for label,rule,n,bad,lost,worst in report:
        records=by_group[label]
        index=names.index(rule)
        accepted=[e for e,ok in records if ok[index]]
        rejected=sum(e<=tau and not ok[index] for e,ok in records)
        check((int(n),int(bad),int(lost))==(len(accepted),sum(e>tau for e in accepted),rejected)
              and matches(worst,max(accepted,default=None),5),"Incorrect screen count or largest error")
        seen.add((label,rule))
    check(len(seen)==len(report)==4*len(by_group),"Missing screening results")
    return dict(pairs=len(rows),rules=len(report))


def score(cell,q):
    tp,fp,p,n=cell
    check(0<=tp<=p and 0<=fp<=n and p*n>0,"Invalid decision count")
    if not tp:
        return Fraction(0)
    odds=(1-q)/q
    recall=Fraction(tp,p)
    precision=recall/(recall+odds*Fraction(fp,n))
    return 2/(1/precision+1/recall)


def classification(s1):
    c=s1["config"]
    by_group=defaultdict(lambda:defaultdict(list))
    checks=0
    policies=("Relative","Midpoint","Observed","Low","Youden","Smoothed")
    for panel in s1["observations"]["panels"]:
        seen=set()
        for x in panel["records"]:
            key=(x["scorer"],x["interval"],x["split"])
            check(key not in seen,"Duplicate scoring split")
            seen.add(key)
            limits=[Fraction(str(q)) for q in c["ranges"][x["interval"]]]
            val={}
            for method in policies:
                chosen=x["selected"][method]
                def ratios(field,ref,r=chosen,entry=x,endpoints=limits):
                    observed=r[field]
                    if r["cutoff"] is None:
                        check(observed[:2]==observed[2:],"Invalid constant classifier")
                    values=[]
                    for optimum,q in zip(entry[ref],endpoints,strict=True):
                        check(observed[2:]==optimum[2:],"Class totals changed")
                        value=score(observed,q)/score(optimum,q)
                        check(0<=value<=1,"Endpoint comparator is dominated")
                        values.append(value)
                    return min(values)
                val[method]=ratios("validation","validation")
                held=ratios("test","oracle")
                by_group[panel["name"],x["scorer"],x["interval"]][method].append(held)
                checks+=1
            check(max(val.values())==val["Relative"],"Another recorded threshold improves validation retention")
    estimates={key:{name:statistics.mean(scores) for name,scores in items.items()} for key,items in by_group.items()}
    tables=s1["measurements"]
    names=policies[:-1]
    targets=[x for key,x in estimates.items() if key[2]==0]
    check(len(targets)==len(c["datasets"])*2==len(tables[1]["rows"]),"Missing primary comparisons")
    for data,model,*scores in tables[1]["rows"]:
        row=estimates[data,model,0]
        check(all(matches(x,row[name]) for name,x in zip(names,scores,strict=True)),"Incorrect panel retention")
    check(len(tables[2]["rows"])==len(policies),"Missing policy comparison")
    for method,row in zip(policies,tables[2]["rows"],strict=True):
        key,mean,diff,w,t,l,minimum,maximum=row
        differences=[x["Relative"]-x[method] for x in targets]
        win=sum(d>1e-12 for d in differences)
        loss=sum(d< -1e-12 for d in differences)
        check(key==method and (int(w),int(t),int(l))==(win,len(targets)-win-loss,loss)
              and matches(mean,statistics.mean(x[key] for x in targets))
              and matches(diff,statistics.mean(differences)) and matches(minimum,min(differences))
              and matches(maximum,max(differences)),"Incorrect macro result")
    ranges=[f"{lo:g}-{hi:g}" for lo,hi in c["ranges"]]
    check(len(tables[3]["rows"])==len(by_group)==len(targets)*len(ranges),"Missing interval results")
    for ds,scorer,span,a,b,z,d,low,high in tables[3]["rows"]:
        stats=by_group[ds,scorer,ranges.index(span)]
        differences=[i-j for i,j in zip(stats["Relative"],stats["Midpoint"],strict=True)]
        check(all(matches(x,statistics.mean(stats[k])) for x,k in zip(
            (a,b,z),("Relative","Midpoint","Smoothed"),strict=True))
            and matches(d,statistics.mean(differences)) and matches(low,min(differences))
            and matches(high,max(differences)),"Incorrect interval comparison")
    return dict(operating_points=checks,panels=len(targets))


def linkage(s1):
    # Recreate the four membership/outcome indicators directly, without using the analysis state converter.
    samples=s1["observations"]["samples"]
    gaps,allocations,moves=s1["measurements"][:3]
    def contrast(rows,exposure,outcome):
        total=Fraction(0)
        for group in (0,1):
            for time in (0,1):
                for pre in (0,1):
                    cases=Counter()
                    counts=Counter()
                    for g,a,b,c,d,n in rows:
                        if g!=group:
                            continue
                        states=(a,b,c,d)
                        high=states[time+2*exposure]>=2
                        purchased=states[time+2*outcome] in (1,3,4)
                        if pre and purchased and states[time]==4:
                            high=False
                        counts[high]+=n
                        cases[high]+=n*purchased
                    if 0 in (counts[False],counts[True]):
                        return None
                    rate=Fraction(cases[True],counts[True])-Fraction(cases[False],counts[False])
                    total+=rate*(-1)**(1+group+time+pre)
        return total*100
    for sample,gap,allocation,move in zip(samples,gaps["rows"],allocations["rows"],moves["rows"],strict=True):
        cells=sample["pairs"]
        u,e,o,g=[contrast(cells,a,b) for a,b in ((0,0),(1,0),(0,1),(1,1))]
        complete=None not in (u,e,o,g)
        j=None if None in (u,g) else g-u
        exposure=(e-u+g-o)/2 if complete else None
        outcome=(o-u+g-e)/2 if complete else None
        check(move[0]==gap[0]==allocation[0] and move[0].startswith(sample["name"])
              and matches(move[1],u) and matches(move[2],g) and matches(gap[5],j)
              and matches(allocation[1],exposure) and matches(allocation[2],outcome)
              and matches(allocation[3],e-o if complete else None),"Incorrect paired contrast or allocation")
        check(int(gap[2])==sum(row[-1] for row in cells) and int(gap[3])==sample["gaps"]
              and int(gap[4])==sum(n for _,a,b,c,d,n in cells if (a,b)!=(c,d)),"Incorrect unit counts")
        if j is not None:
            check(abs(float(j)-float(move[3])-float(move[4]))<=.000101,"Mover terms do not reconcile")
    info=dict(samples=len(samples),paired_cells=sum(len(x["pairs"]) for x in samples))
    if "followup" in s1:
        info["followup"]=extra_selection(s1,s1["followup"],contrast)
    return info


def continuous(s1):
    rows=s1["measurements"][0]["rows"]
    stats=s1["moments"]
    for item,(label,na,nb,mean_a,mean_b,change,limits,_) in zip(stats,rows,strict=True):
        a,b=item["means"]
        check(item["source"]==label and item["sizes"]==[int(na),int(nb)]
              and matches(mean_a,a) and matches(mean_b,b) and matches(change,b-a),"Incorrect means")
        se=math.sqrt(sum(item["variance_of_means"]))
        if min(int(na),int(nb))<30 or not se:
            check(limits=="withheld","Unexpected normal interval")
        else:
            left,right=limits.split(" to ")
            d=se*statistics.NormalDist().inv_cdf(1-.025/len(rows))
            check(matches(left,b-a-d) and matches(right,b-a+d),"Incorrect interval")
    return dict(sources=len(rows))


def extra_physics(s1,extra):
    cfg=extra["settings"]
    tolerance=s1["config"]["tolerance"]
    rows=s1["measurements"][-1]["rows"]
    by_case=[[0]*6 for _ in cfg["systems"]]
    observed=set()
    for i,j,seed,first,last in extra["observations"]:
        key=i,j,seed
        check(key not in observed and 0<=j<len(cfg["windows"]) and seed in cfg["seeds"],"Repeated shape check")
        observed.add(key)
        by_case[i][0]+=1
        system=cfg["systems"][i]
        v=sum(k*x*x for k,x in zip(system["springs"],last[1:-1],strict=True))
        if not (last[-1]>first[-1] and abs(first[0]-last[0])<=tolerance*last[0]
                and abs(last[0]-2*v)<=tolerance*last[0]):
            continue
        by_case[i][1]+=1
        target=oscillator_reference(system)
        pairs=list(zip(last[1:-1],target,strict=True))
        if all(abs(a-b)<=tolerance*b for a,b in pairs):
            continue
        # Intersect the per-pair acceptable scale intervals independently of the optimum-scale formula.
        impossible=max((1-tolerance)*b/a for a,b in pairs)>min((1+tolerance)*b/a for a,b in pairs)
        lengths=all(abs(a-b)<=tolerance*b for a,b in zip(first[1:-1],last[1:-1],strict=True))
        by_case[i][2]+=1
        by_case[i][3]+=impossible
        by_case[i][4]+=lengths
        by_case[i][5]+=impossible and lengths
    for i,(counts,row) in enumerate(zip(by_case,rows,strict=True),1):
        check(len(cfg["windows"])*len(cfg["seeds"])==counts[0] and [i,*counts]==list(map(int,row[:7])),
              "Error in the added scale analysis")
    return dict(pairs=len(observed),irreducible=sum(row[3] for row in by_case))


def extra_classification(s1,extra):
    qs=list(map(lambda v:Fraction(str(v)),s1["config"]["ranges"][0]))
    policies=s1["measurements"][-1]["rows"]
    sizes=extra["settings"]["divisors"]
    records={}
    for source in extra["observations"]:
        for record in source["records"]:
            for d,cells in zip(sizes,record["cells"],strict=True):
                numbers=[]
                for _,_,counts in cells:
                    numbers.append(min(score(counts,q)/score(oracle,q) for q,oracle in
                                       zip(qs,record["oracle"],strict=True)))
                a,b=numbers
                check(0<=min(a,b)<=max(a,b)<=1,"Invalid relative amount")
                key=source["name"],record["scorer"],d
                records.setdefault(key,[]).append((a,b,a-b,cells[0][1][1]==0))
    def test(items,values):
        a,b,diff,loss,tie,zero=values
        left,right,deltas,free=zip(*items,strict=True)
        check(matches(a,statistics.mean(left)) and matches(b,statistics.mean(right))
              and matches(diff,statistics.mean(deltas)) and int(loss)==sum(x< -1e-12 for x in deltas)
              and int(tie)==sum(abs(x)<=1e-12 for x in deltas) and int(zero)==sum(free),
              "External validation result mismatch")
    for name,scorer,*entries in policies:
        test(records[name,scorer,1],entries)
    details=next(t for t in s1["support"] if t["title"]=="Transfer results by nested validation size")
    for name,scorer,size,*entries in details["rows"]:
        test(records[name,scorer,int(size)],entries)
    check(len(records)==len(policies)*len(sizes)==len(details["rows"]),"Incomplete test set")
    return dict(panels=len(policies),paired_conditions=sum(map(len,records.values())))


def extra_selection(s1,extra,contrast):
    cells=0
    for sample,estimate in zip(extra["observations"],s1["measurements"][-1]["rows"],strict=True):
        name,changed,moved,a,b,diff,_=estimate
        check(name==sample["name"] and int(changed)==sample["switched"],"Wrong selection sample")
        counts=sample["cells"]
        cells+=len(counts)
        check(int(moved)==sum(r[-1] for r in counts if r[0]!=r[5]),"Incorrect reassignment count")
        baseline=next(d for d in s1["observations"]["samples"] if d["name"]==name and d["period"]==sample["period"])
        original=Counter()
        for r in counts:
            original[tuple(r[:5])]+=r[-1]
        check(original==Counter({tuple(r[:5]):r[-1] for r in baseline["pairs"]}),"Different original IDs or cells")
        estimates=[]
        for offset in (0,5):
            rows=[[*r[offset:offset+5],r[-1]] for r in counts]
            x,y=contrast(rows,0,0),contrast(rows,1,1)
            estimates.append(y-x if None not in (x,y) else None)
        x,y=estimates
        check(matches(a,x) and matches(b,y) and matches(diff,y-x if None not in estimates else None),
              "Incorrect chronology comparison")
    return dict(paired_cells=cells)


def validate_crossings(s1):
    amended=next((t for t in s1["support"] if t["title"]=="Reclassification by key selection and cohort"),None)
    if not amended:
        return 0
    expected={}
    for sample in s1["followup"]["observations"]:
        for key,offset in (("Original",0),("First",5)):
            for rule,index in (("U",1),("G",3)):
                for g in (0,1):
                    frequencies=Counter()
                    for cell in sample["cells"]:
                        if cell[offset]==g:
                            i=offset+index
                            frequencies[cell[i],cell[i+1]]+=cell[-1]
                    m=sum(v for (a,b),v in frequencies.items() if a==4)
                    added=sum(v for (a,b),v in frequencies.items() if a!=4 and b==4)
                    expected[sample["name"],key,rule,"AB"[g]]=[m,m+added,frequencies[1,4]]
    for *labels,m,n,late in amended["rows"]:
        check(expected.pop(tuple(labels),None)==[int(m),int(n),int(late)],"Reclassification counts disagree")
    check(not expected,"Incomplete cohort-by-rule totals")
    return len(amended["rows"])


def resampled_effect(cells,weights,offset,exposure,outcome):
    # Compute both purchase-rate differences from a contingency table, without the mover-weight formula.
    groups=[[0]*8 for _ in range(4)]
    for row,n in zip(cells,weights,strict=True):
        g=row[offset]
        for h in (0,1):
            at=offset+h+1
            hit=row[at+2*outcome] in (1,3,4)
            high=row[at+2*exposure]>=2
            pre=high and not (hit and row[at]==4)
            tab=groups[2*g+h]
            tab[2*high+hit]+=n
            tab[4+2*pre+hit]+=n
    effects=[]
    for tab in groups:
        shifts=[]
        for i in (0,4):
            a,b,c,d=tab[i:i+4]
            if not (a+b and c+d):
                return None
            shifts.append(((a*d-b*c),(a+b)*(c+d)))
        (x,y),(z,w)=shifts
        effects.append((z*y-x*w)/(w*y))
    return 100*math.fsum([effects[0],-effects[1],-effects[2],effects[3]])


def resample_linkage(s1,draws=3000):
    """Repeat the paired uncertainty analysis, with a fresh computation of each estimand."""
    from random import Random
    if not hasattr(Random, "binomialvariate"):
        from _binomial import Random
    def weights(rows,joint):
        rng=Random(14371)
        totals=[]
        for g in ([None] if joint else [0,1]):
            counts=[c[-1] for c in rows if g is None or c[0]==g]
            n=sum(counts)
            remaining=n
            probabilities=[]
            for k in counts:
                probabilities.append(k/remaining)
                remaining-=k
            totals.append((n,probabilities))
        for _ in range(draws):
            sample=[]
            for rest,probabilities in totals:
                for p in probabilities:
                    size=rest if p==1 else rng.binomialvariate(rest,p) if rest else 0
                    sample.append(size)
                    rest-=size
            yield sample
    def verify_range(values,expected,valid=None):
        if valid is not None:
            check(int(valid)==len(values),"Different number of valid draws")
        values.sort()
        if len(values)<draws*.95 or values[0]==values[-1]:
            check(expected=="withheld","Expected a withheld range")
        else:
            endpoints=expected.split(" to ")
            check(len(endpoints)==2 and all(matches(x,values[round(q*(len(values)-1))])
                  for q,x in zip((.025,.975),endpoints,strict=True)),"Different paired range: "+expected)
    check(s1["protocol"]["kind"]=="linkage","Resampling requires paired linkage counts")
    def support(title):
        return next(t["rows"] for t in s1["support"] if t["title"]==title)
    original=s1["observations"]["samples"]
    intervals=0
    for sample,t1,t2,details in zip(original,s1["measurements"][0]["rows"],s1["measurements"][1]["rows"],
                                     support("Paired component ranges and single cutoff contrasts"),strict=True):
        rows=sorted(sample["pairs"])
        changes,exp,out,diff=[],[],[],[]
        for n in weights(rows,False):
            u,g,e,o=[resampled_effect(rows,n,0,i,j) for i,j in ((0,0),(1,1),(1,0),(0,1))]
            if u is not None and g is not None:
                changes.append(g-u)
                if e is not None and o is not None:
                    exp.append(((g-u)+(e-o))/2)
                    out.append(((g-u)-(e-o))/2)
                    diff.append(e-o)
        verify_range(changes,t1[6],details[5])
        verify_range(diff,t2[4],details[6])
        verify_range(exp,details[1])
        verify_range(out,details[2])
        intervals+=4
    if "followup" in s1:
        for sample,est,detail in zip(s1["followup"]["observations"],s1["measurements"][-1]["rows"],
                                     support("Selection sensitivity counts"),strict=True):
            changes=[]
            rows=sorted(sample["cells"])
            for n in weights(rows,True):
                a,b,c,d=[resampled_effect(rows,n,k,j,j) for k in (0,5) for j in (0,1)]
                if None not in (a,b,c,d):
                    changes.append((d-c)-(b-a))
            verify_range(changes,est[-1],detail[-1])
            intervals+=1
    return dict(draws=draws,intervals=intervals)


def selection_losses(s1,extra):
    """Check the rounded decomposition against mean scores, independently of the source matrices."""
    loss=s1["measurements"][-3]["rows"]
    controls=next(t["rows"] for t in s1["support"] if t["title"]=="Checks on both score panels")
    check(len(loss)==4 and len(controls)==2,"Missing panels for selection loss")
    summaries=(s1["moments"],extra["observations"])
    for j,(panel,stats) in enumerate(zip(("Original","Additional"),summaries,strict=True)):
        [stats]=stats
        check(controls[j][0]==panel and sum(map(int,controls[j][-3:]))==stats["sizes"][0],
              "Different numbers of selection tasks")
        for i,rule in enumerate(("Single","Pooled")):
            name,method,best,shortfall,deficit,edge=loss[2*j+i]
            check((name,method)==(panel,rule) and best==loss[2*j][-4],"Wrong reference for selection")
            ref,gap,d,e=map(float,(best,shortfall,deficit,edge))
            check(all(math.isfinite(x) and x>=0 for x in (ref,gap,d,e)) and ref<=100
                  and abs(gap-d-e)<=.000151 and abs(ref-stats["means"][i]-gap)<=.000101,
                  "Loss does not equal the deficit plus edge or the difference to the reference")
    return len(loss)


def exhibits(data):
    """Check table coordinates without importing the study code or plotting libraries."""
    spec=data["protocol"]["exhibits"]["figure"]
    fig=data["figure"]
    tables=data["measurements"]
    n=spec["table"]
    check(1<=n<=len(tables) and fig["table"]==n and fig["source"]==tables[n-1]["title"]
          and all(fig[k]==spec[k] for k in ("series","axis","caption")),"Different figure definition")
    for (label,row),point in zip(spec["rows"],fig["points"],strict=True):
        cells=tables[n-1]["rows"][row]
        check(row>=0 and point==dict(label=label,row=row,values=[float(cells[i]) for _,i in fig["series"]]),
              "Figure and table differ")
    count=0
    for i,(link,t) in enumerate(zip(data["claims"],tables,strict=True),1):
        check(link["table"]==i and link["title"]==t["title"] and link["cells"],"Missing linked claim")
        for cell in link["cells"]:
            row,col=cell["row"]-1,cell["column"]-1
            check(min(row,col)>=0 and t["columns"][col]==cell["field"] and t["rows"][row][col]==cell["value"],
                  "Claim and table differ")
            count+=1
    return dict(points=len(fig["points"]),linked_cells=count)


def omission_checks(validation,support):
    """For disjoint group omissions each case disappears exactly once, in every count column."""
    a,b=validation["parameters"]["pair"]
    evidence={s["sample"]:s["risk"] for s in validation["evidence"]}
    samples={s["sample"]:s["events"] for s in validation["samples"]}
    summaries=[r for t in support if t["columns"]==["Sample","Omitted","Groups","Persist","Min","Max"]
               for r in t["rows"]]
    checks=[]
    for t in support:
        cols=t["columns"]
        if not (len(cols)>=6 and cols[0]=="Sample" and cols[1].endswith(" removed")
                and cols[2:5]==["Remaining","Mean first",b]):
            continue
        group=cols[1].removesuffix(" removed")
        bins=defaultdict(dict)
        for label,name,*values in t["rows"]:
            check(label in samples and name not in bins[label],"Duplicate or unknown omission")
            bins[label][name]=list(map(int,values))
        for label,entries in bins.items():
            risk=evidence[label]
            check(samples[label]>0 and risk[a] and risk[b],"Omissions without eligible events")
            full=[samples[label],risk[a]["averaged"],risk[b]["averaged"],*risk[a]["fixed"]]
            rows=list(entries.values())
            check(all(len(v)==len(full) and 0<=v[0]<full[0] and all(
                0<=x<=v[0] and 0<=y-x<=full[0]-v[0] for x,y in zip(v[1:],full[1:],strict=True))
                for v in rows),"Invalid omission counts")
            totals=[sum(y-x for x in col) for y,col in zip(full,zip(*rows,strict=True),strict=True)]
            check(totals==full,"Omitted contributions do not sum to full counts")
            margins=[min(v[2]-v[1],min(v[3:])-v[2]) for v in rows]
            row=[label,group,*map(str,[len(rows),sum(m>0 for m in margins),min(margins),max(margins)])]
            check(not summaries or row in summaries,"Omission summary and detail disagree")
            checks.append(row)
    return checks


def check_validation(s1):
    """Recheck decisions from the portable, unrounded summaries, without unit records."""
    v=s1["validation"]
    entries=v["samples"]
    cfg=v["parameters"]
    a,b=cfg["pair"]
    check(s1["validation_locked"]<=s1["local_record"] and s1["validation_rules"],
          "Missing earlier comparison rules")
    def report(title):
        return next(t["rows"] for t in s1["support"]+s1["measurements"] if t["title"]==title)
    main={row[0]:row for row in s1["measurements"][0]["rows"]}
    events={row[0]:row for row in report("Large errors after averaging and at fixed settings")}
    decisions={row[0]:row[1:4] if "reporting" in s1 else row[1:] for row in report("Decisions under the locked rules")}
    setting_rows=report("Mean absolute errors by fixed setting")
    setting_table={(r[0],r[1],int(r[2])):r[3:] for r in setting_rows}
    minima={r[0]:r for r in report("Best single setting among alternatives")} if cfg["budget"] else {}
    check(len(setting_table)==len(setting_rows)==len(entries)*sum(cfg["methods"].values()),
          "Different number of fixed settings")
    costs={row[0]:row for row in report("Strongest alternative within the declared budget")} if cfg["budget"] else {}
    bounds={row[0]:row for row in report("Coverage and accuracy on common cases")} if cfg["intervals"] else {}
    sources={r["doi"].lower():r["located_pages"] for r in s1["sources"] if r["doi"]}
    citations={r["doi"].lower():r["pages"] for r in s1["comparisons"]}
    check(set(citations)=={s.lower() for s in v["prior_work"]} and all(
        len(set(pages))>=2 and min(pages)>1 and set(pages)<=set(sources.get(k,[]))
        for k,pages in citations.items()),"A planned prior comparison lacks located full-text support")
    def status(ok,passed):
        return ("met" if passed else "failed") if ok else "untested"
    check(set(main)==set(events)==set(decisions)=={s["sample"] for s in entries}
          and any(s["role"]=="external" for s in entries),"Validation sample mismatch")
    flips=0
    for row,raw in zip(entries,v["evidence"],strict=True):
        label=raw["sample"]
        risk,mae=raw["risk"],raw["mae"]
        n=row["events"]
        check(row["sample"]==label and row["units"]==int(main[label][1]) and 0<=n<=row["cases"]
              and [row[k] for k in ("reversal","budget","interval")]==decisions[label]
              and set(mae)==set(risk)==set(cfg["methods"]) and all(math.isfinite(x) and x>=0 for x in mae.values())
              and matches(main[label][3],mae[a]) and matches(main[label][4],mae[b]),
              "Different primary error or validation result")
        supported=row["units"]>=raw["minimum"] and n>=cfg["minimum_events"]
        for method,count in cfg["methods"].items():
            values=raw["setting_errors"][method]
            check(len(values)==count and math.isclose(statistics.fmean(x[0] for x in values),mae[method],
                                                      rel_tol=1e-12,abs_tol=1e-12),"Inconsistent setting means")
            for i,(overall,events_mean) in enumerate(values,1):
                cell=setting_table.get((label,method,i))
                check(cell and overall>=0 and (events_mean is not None)==bool(n) and
                      (events_mean is None or events_mean>=0) and matches(cell[0],overall)
                      and matches(cell[1],events_mean),"Changed fixed setting error")
        outcome=False
        expected=["NA"]*4
        if n:
            for key,r in risk.items():
                check(len(r["fixed"])==cfg["methods"][key] and all(
                    type(v) is int and 0<=v<=n for v in [r["averaged"],*r["fixed"]]),"Invalid risk denominator")
            x,y=risk[a],risk[b]
            low,high=min(x["fixed"]),max(x["fixed"])
            outcome=x["averaged"]<y["averaged"]<low
            expected=list(map(str,[x["averaged"],low,high,y["averaged"]]))
            flips+=sum(left["averaged"]<right["averaged"] and min(left["fixed"])>max(right["fixed"])
                       for left in risk.values() for right in risk.values())
        check(events[label][1:]==[str(n),*expected] and row["reversal"]==status(supported,outcome),
              "Fixed setting risk differs from the reported result")
        if cost:=cfg["budget"]:
            m=cost["candidate"]
            floor,method,index=min((v[0],key,i) for key in mae if key!=m
                                   for i,v in enumerate(raw["setting_errors"][key],1))
            trial=minima[label]
            check(trial[1:3]==[method,str(index)] and matches(trial[3],floor) and matches(trial[4],mae[m])
                  and matches(trial[5],mae[m]-floor),"Different best fixed competitor")
            best=min(x for k,x in mae.items() if k!=m)
            gain=1-mae[m]/best if best else None
            cr=costs[label]
            check(set(raw["costs"])==set(mae) and all(0<x<=cost["limit"] for x in raw["costs"].values())
                  and cr[1]!=m and mae[cr[1]]==best and matches(cr[2],best) and matches(cr[3],mae[m])
                  and matches(cr[4],100*gain if gain is not None else None)
                  and row["budget"]==status(supported and best>0, best>mae[m] and gain>=cost["reduction"]),
                  "Cost comparison does not use the strongest eligible rival")
        if c:=raw["comparison"]:
            misses,errors,widths=c["missed"],c["errors"],c["widths"]
            br=bounds[label]
            met=bool(c["used"] and misses[1]<misses[0] and errors[1]<errors[0] and
                     widths[1]-widths[0]<=cfg["intervals"]["width_allowance"])
            check(0<=c["units"]<=row["units"] and 0<=c["used"]<=row["cases"]
                  and all(0<=x<=c["used"] for x in misses)
                  and br[1:4]==list(map(str,[c["used"],*misses])) and all(
                      matches(t,x) for t,x in zip(br[4:],errors+widths,strict=True))
                  and row["interval"]==status(supported and c["units"]>=raw["minimum"],met),
                  "Coverage, width or error criterion changed")
    check(flips==v["reversals"],"Changed reversal count")
    if extra:=s1.get("exploratory"):
        diagnoses={t["title"]:sha256(json.dumps(t,sort_keys=True,separators=(",",":")).encode("ascii")).hexdigest()
                   for t in s1["support"] if t["title"] in extra["tables"]}
        check(diagnoses and diagnoses==extra["tables"] and extra["artifacts"]
              and extra["profiles"]==s1["protocol"]["validation"]["files"]["profiles"],
              "Different exploratory tables or cases")
    omissions=omission_checks(v,s1["support"])
    return dict(panels=len(entries),reversals=flips,prior_comparisons=len(citations),
                omission_rows=sum(int(r[2]) for r in omissions))


def verify(data):
    check(data["format"]=="Think Tank S1","Unexpected supplement format")
    kind=data["protocol"]["kind"]
    method={"oscillators":physics,"thresholds":classification,"linkage":linkage,"measurements":continuous}[kind]
    result={"study":kind, "primary_arithmetic":method(data)}
    located={s["doi"]:s for s in data.get("sources",[]) if "located_sections" in s}
    if located or "venue_search" in data:
        search=data.get("venue_search",{})
        records=search.get("comparisons",[])
        check(bool(located) and len(records)==len(located) and {c["doi"] for c in records}==set(located)
              and len(records)<=search["records"]<=25 and
              search["url"].startswith("https://api.crossref.org/journals/"+search["issn"]+"/works?")
              and all(len(set(r["sections"]))>=2 and r["sections"]==located[r["doi"]]["located_sections"]
                      and not located[r["doi"]]["located_pages"] and all(r[k].strip() for k in ("overlap","difference","limit"))
                      for r in records), "Check the additional journal sources and section locations")
        result["journal_comparisons"]=len(records)
    if "validation" in data["protocol"]:
        result["validation"]=check_validation(data)
        if "reporting" in data or "report_view" in data or any(
                t["title"]=="Directional decisions within matched cells" for t in data["support"]):
            import journal_reporting
            result["reporting"]=journal_reporting.verify(data)
    if "exhibits" in data["protocol"]:
        result["exhibits"]=exhibits(data)
    if extra:=data.get("followup"):
        if kind=="linkage":
            result["followup"]=result["primary_arithmetic"].pop("followup")
            if n:=validate_crossings(data):
                result["followup"]["cohort_comparisons"]=n
        elif kind=="measurements":
            # The last two displays use the same measurement layout as the first study.
            result["followup"]=continuous(dict(measurements=data["measurements"][-2:],moments=extra["observations"]))
            if "selection_code_sha256" in extra["settings"]:
                result["followup"]["loss_rows"]=selection_losses(data,extra)
        else:
            result["followup"]=(extra_physics if kind=="oscillators" else extra_classification)(data,extra)
    return result


def main(path,*,resample=False):
    obj=json.loads(path.read_text(encoding="utf-8"))
    result=verify(obj)
    if resample:
        result["uncertainty"]=resample_linkage(obj)
    paper=path.with_name("paper.md")
    result["paper_checked"]=paper.is_file()
    if paper.is_file():
        check(sha256(paper.read_bytes()).hexdigest()==obj["article_sha256"],"Different manuscript")
    print(json.dumps(result,allow_nan=False))


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("supplement",type=Path)
    parser.add_argument("--resample",action="store_true",help="Also check the paired linkage ranges")
    args=parser.parse_args()
    try:
        main(args.supplement,resample=args.resample)
    except (ValueError,KeyError,IndexError,OSError,TypeError,ArithmeticError,StopIteration) as e:
        sys.exit("Verification failed. "+str(e))

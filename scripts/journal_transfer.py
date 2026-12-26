"""External threshold comparison with nested validation samples, fixed training and test rows."""
import csv
import math
from statistics import fmean
from zipfile import ZipFile
import re

from journal_values import number, require, table
import journal_followup
import journal_thresholds as alg
from study_replication import resolve_source


def validate(cfg,reg,source,root):
    require(set(cfg)=={"datasets","seeds","divisors","citations"},"Specify transfer datasets, cut-down validation sizes and seeds")
    base=reg["plan"]["config"]
    original={item["name"] for item in base["datasets"]}
    reduced=[{k:v for k,v in spec.items() if k not in ("trailing","counted","sentinel")} for spec in cfg["datasets"]]
    alg.validate(dict(datasets=reduced,seeds=cfg["seeds"],ranges=base["ranges"]))
    for item in cfg["datasets"]:
        require(item["name"] not in original and not item["block"] and not item["skip"]
                and isinstance(item["member"],str) and type(item["trailing"]) is int and item["trailing"]>=0
                and type(item["counted"]) is bool and
                (not item["counted"] or (item["header"] and item["separator"]=="space" and not item["trailing"]))
                and (item["sentinel"] is None or math.isfinite(item["sentinel"])),
                "Use a distinct finite, unblocked classification panel")
    stages=cfg["divisors"]
    require(2<=len(stages)<=5 and stages[0]==1 and stages==sorted(set(stages))
            and all(type(s) is int and 1<=s<=16 for s in stages),"Use increasing validation divisors starting at 1")
    require(len(cfg["datasets"])==len(cfg["citations"]),"Provide one citation per source")
    for ref in cfg["citations"]:
        require(set(ref)=={"authors","title","repository","year","doi"} and
                all(isinstance(ref[k],str) and ref[k].strip() and ref[k].isprintable() and len(ref[k])<400
                    for k in ("authors","title","repository")) and type(ref["year"]) is int and
                re.fullmatch(r"10\.\d{4,9}/[-._();/:A-Za-z0-9]+",ref["doi"]),"Provide the data citation for each archive")
    return journal_followup.file_map(root,[spec["file"] for spec in cfg["datasets"]])


def dataset(root,item):
    if not (item["trailing"] or item["counted"] or item["sentinel"] is not None):
        rows,meta=alg.read_dataset(root,item)
        return rows,dict(meta,removed=0)
    with ZipFile(resolve_source(root,item["file"])) as archive:
        data=archive.read(item["member"]).decode("utf-8-sig").splitlines()
    counted=item["counted"]
    if counted:
        n,m=map(int,data[0].split())
        require(n+m==len(data)-1,"Signal and background counts disagree with the file")
    units={}
    removed=total=0
    size=None
    for j,line in enumerate(data[int(item["header"]):]):
        fields=line.split() if item["separator"]=="space" else next(csv.reader([line],strict=True))
        if counted:
            y=int(j<n)
        else:
            tag=fields.pop().strip()
            require(tag in (item["positive"],item["negative"]),"Unknown class")
            y=int(tag==item["positive"])
        cut=len(fields)-item["trailing"]
        require(cut>0,"No remaining predictors")
        v=tuple(float(t) for t in fields[:cut])
        require(all(math.isfinite(x) for x in v) and (size is None or len(v)==size),"Nonfinite or ragged predictors")
        size=len(v)
        total+=1
        if item["sentinel"] is not None and all(t==item["sentinel"] for t in v):
            removed+=1
        else:
            require(units.setdefault(v,y)==y,"A retained feature vector has conflicting labels")
    rows=[(x,y,None) for x,y in units.items()]
    return rows,dict(rows=total,removed=removed,distinct=len(rows),features=size,positives=sum(units.values()))


def settings(cfg):
    return dict(divisors=cfg["divisors"],seeds=cfg["seeds"],
                datasets=[{k:v for k,v in d.items() if k not in ("member","file")} for d in cfg["datasets"]])


def measure(cfg,reg,source,root):
    limits=reg["plan"]["config"]["ranges"][0]
    out=[]
    for spec in cfg["datasets"]:
        rows,details=dataset(root,spec)
        records=[]
        for seed,train,valid,test in alg.partitions(rows,False,cfg["seeds"]):
            for scorer in alg.SCORERS:
                score=alg.fit(train,scorer)
                groups=[[(score(x),y) for x,y in valid if y==c] for c in (0,1)]
                selected=[]
                for divisor in cfg["divisors"]:
                    sizes=[len(g)//divisor for g in groups]
                    require(min(sizes)>=2,"Fewer than two validation examples in a class")
                    inputs=[pair for n,group in zip(sizes,groups,strict=True) for pair in group[:n]]
                    points=alg.sweep(inputs)
                    chosen=alg.select(points,limits)
                    selected.append([(chosen[key],alg.classify(inputs,chosen[key])) for key in ("Relative","Midpoint")])
                untouched=[(score(x),y) for x,y in test]
                oracle=alg.endpoints(alg.sweep(untouched),limits)
                cells=[[[t,c,alg.classify(untouched,t)] for t,c in pair] for pair in selected]
                records.append(dict(seed=seed,scorer=scorer,oracle=oracle,cells=cells))
        out.append(dict(name=spec["name"],sample=details,records=records))
    return out


def analyze(cfg,reg,source,values):
    limits=reg["plan"]["config"]["ranges"][0]
    summary,main,size_rows,labels=[],[],[],[]
    divisors=cfg["divisors"]
    results={b:[] for b in divisors}
    for spec,data in zip(cfg["datasets"],values,strict=True):
        name=data["name"]
        require(name==spec["name"],"Transfer data label changed")
        d=data["sample"]
        summary.append([name,d["rows"],d["removed"],d["distinct"],d["features"],spec["positive"],d["positives"]])
        if spec["counted"]:
            labels.append(f"In {name}, the first line gives class sizes. We assigned the stated number of initial "
                          "records to the positive class and all remaining records to the negative class.")
        if spec["trailing"]:
            fields="the field immediately" if spec["trailing"]==1 else f"the last {spec['trailing']} fields"
            labels.append(f"In {name} we excluded {fields} before the class label to prevent outcome leakage.")
        if spec["sentinel"] is not None:
            labels.append(f"In {name} we removed {d['removed']} records in which every predictor equaled "
                          f"{spec['sentinel']}.")
        for scorer in alg.SCORERS:
            trials=[r for r in data["records"] if r["scorer"]==scorer]
            require([r["seed"] for r in trials]==list(map(str,cfg["seeds"])),"Missing or repeated transfer split")
            for j,div in enumerate(divisors):
                a,b,zeros=[],[],0
                for r in trials:
                    first,second=r["cells"][j]
                    zeros+=first[1][1]==0
                    for group,(_,_,held) in ((a,first),(b,second)):
                        group.append(min(alg.normalized(held,c,q) for c,q in zip(r["oracle"],limits,strict=True)))
                diff=[x-y for x,y in zip(a,b,strict=True)]
                stats=(fmean(a),fmean(b),fmean(diff),sum(x< -1e-12 for x in diff),
                       sum(abs(x)<=1e-12 for x in diff),zeros)
                results[div].append(stats)
                line=[name,scorer,*map(number,stats[:3]),*stats[3:]]
                if div==1:
                    main.append(line)
                size_rows.append([*line[:2],div,*line[2:]])
    primary=results[1]
    a,b,delta=[fmean(x) for x in list(zip(*primary,strict=True))[:3]]
    pos=sum(x[2]>1e-12 for x in primary)
    losses=[sum(x[3] for x in group) for group in results.values()]
    total=len(primary)*len(cfg["seeds"])
    summary_rows=[[div,number(fmean(x[2] for x in rows)),sum(x[3] for x in rows),
                   sum(x[4] for x in rows),sum(x[5] for x in rows)] for div,rows in results.items()]
    return dict(public=values,datasets=cfg["citations"],
        abstract=f"On {len(values)} additional data sets, mean retention was {number(a)} for the endpoint rule "
                 f"and {number(b)} for midpoint tuning.",
        methods=[
            "We kept the primary interval, scoring rules and stratified split algorithm. Both methods shared "
            "the same training and test partitions. The added data sets were unblocked. Table entries in S1 "
            "File identify the positive classes, exclusions and field counts. "+" ".join(labels),
            "We used the recorded order within each validation class, taking the first floor of its size "
            "divided by each divisor in S1 File. A divisor of one preserved the entire validation set. "
            "The training scores and test reference curve were fixed within each split. We selected each "
            "cutoff again at each size. We counted a loss when Relative fell below Midpoint by more than "
            "1e-12 on the test set. We counted ties within this tolerance and retained them in the denominator."],
        tables=[table("Retention on additional data sets using the full validation partitions",
            ["Data","Score","Relative","Midpoint","Diff.","Loss","Tie","Zero"],main,
            "Diff. is Relative minus Midpoint. Loss and Tie refer to test comparisons. Zero counts splits "
            "with no validation false positives at the Relative cutoff. These counts can overlap.")],
        results=[f"The mean difference was {number(delta)} in the additional panel. Relative had a higher "
                 f"mean in {pos} of {len(primary)} comparisons. With the smallest validation size, it lost "
                 f"in {losses[-1]} of {total} splits across data sets and scores, compared with {losses[0]} "
                 "of the same splits at full size. These are paired descriptive counts."],
        supplement=[table("Transfer input checks",["Data","Rows","Removed","Distinct","Fields","Positive","Cases"],
                          summary,"Rows precede exclusions. The count-header source uses the positive block first."),
                    table("Transfer results by nested validation size",
                          ["Data","Score","Divisor","Relative","Midpoint","Diff.","Loss","Tie","Zero"],size_rows,
                          "Arrays in observations are in divisor order, then Relative and Midpoint order. "
                          "Each entry contains a cutoff, validation counts and test counts. Oracle gives test "
                          "endpoint optima. Use the same count order as in the primary study."),
                    table("Transfer averages and totals",["Divisor","Mean diff.","Loss","Tie","Zero"],summary_rows,
                          "The number of comparisons is the product of source, score and seed counts.")],
        checks=[f"Recomputed all endpoint ratios on {total} transferred test comparisons at {len(divisors)} sizes."],
        audit=[f"추가 자료 {len(values)}개 · 점수별 비교 {len(primary)}개 · 평균 차이 {number(delta)}"])

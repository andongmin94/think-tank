"""Locked threshold rules for binary classification under a range of positive prevalences."""
import csv
from hashlib import sha256
import math
from statistics import fmean
from zipfile import ZipFile

from journal_values import number, positive, require, table
from study_replication import resolve_source

SCORERS = ("Linear","Gaussian")
RULES = ("Relative","Midpoint","Observed","Low","Youden")
SMOOTH = "Smoothed"


def validate(plan):
    require(set(plan)=={"datasets","seeds","ranges"} and 2<=len(plan["datasets"])<=20,
            "Specify datasets, seeds and prevalence intervals")
    for s in plan["datasets"]:
        require(set(s)=={"name","file","member","positive","negative","header","skip","block","separator"}
                and s["separator"] in (",","space") and type(s["header"]) is type(s["block"]) is bool
                and type(s["skip"]) is int and 0<=s["skip"]<=100 and (not s["block"] or s["skip"]>=1)
                and all(isinstance(s[k],str) and s[k].isprintable() and 1<=len(s[k])<=120
                        for k in ("file","name","positive","negative"))
                and s["positive"] != s["negative"],"Check binary data input, columns and labels")
    for key in ("name","file"):
        require(len({s[key] for s in plan["datasets"]})==len(plan["datasets"]),"Repeated input")
    seeds = plan["seeds"]
    require(2<=len(seeds)<=50 and len(set(seeds))==len(seeds) and all(type(s) is int and s>0 for s in seeds),
            "Separate split seeds required")
    require(2<=len(plan["ranges"])<=5 and len(set(map(tuple,plan["ranges"])))==len(plan["ranges"]) and
            all(positive(lo) and positive(hi) and lo<hi<1 for lo,hi in plan["ranges"]),
            "Declare interior prevalence intervals including a sensitivity interval")


def read_dataset(root, cfg):
    file = resolve_source(root,cfg["file"])
    if cfg["member"] is not None:
        with ZipFile(file) as archive:
            data = archive.read(cfg["member"])
    else:
        data = file.read_bytes()
    lines = data.decode("utf-8-sig").splitlines()[int(cfg["header"]):]
    units = {}
    n, p = 0, None
    for line in lines:
        if not line.strip():
            continue
        values = line.split() if cfg["separator"]=="space" else next(csv.reader([line],strict=True))
        x = tuple(float(v) for v in values[cfg["skip"]:-1])
        y = values[-1].strip()
        require(y in (cfg["positive"],cfg["negative"]) and x and (p is None or len(x)==p)
                and all(math.isfinite(v) for v in x),"Need rectangular, finite numeric features and two labels")
        block = values[0] if cfg["block"] else None
        unit = (int(y==cfg["positive"]),block)
        require(units.setdefault(x,unit)==unit,"Identical predictors have conflicting labels or cross blocks")
        n,p = n+1,len(x)
    rows = [(x,y,b) for x,(y,b) in units.items()]
    positives = sum(y for _,y,_ in rows)
    require(min(positives,len(rows)-positives)>=8,"Too few examples of one class")
    return rows,dict(rows=n,distinct=len(rows),features=p,positives=positives)


def partitions(rows, blocked, seeds):
    if blocked:
        labels = sorted({b for _,_,b in rows})
        require(len(labels)==3,"Use three distinct blocks for cyclic train, validation and test")
        parts = [[(x,y) for x,y,b in rows if b==label] for label in labels]
        for i in range(3):
            yield str(i+1), *(parts[(i+j)%3] for j in range(3))
    else:
        for seed in seeds:
            parts = [[],[],[]]
            for y in (0,1):
                xs = [x for x,t,_ in rows if t==y]
                xs.sort(key=lambda v:sha256(f"{seed}|{v}".encode("ascii")).digest())
                k = len(xs)//4
                for dst,part in zip(parts,[xs[2*k:],xs[k:2*k],xs[:k]],strict=True):
                    dst.extend((x,y) for x in part)
            yield str(seed),*parts


def fit(train, name):
    classes = [[x for x,t in train if t==y] for y in (0,1)]
    require(min(map(len,classes))>=2,"Need both classes in training")
    coeff = []
    for columns in zip(*(zip(*rows,strict=True) for rows in classes),strict=True):
        m,n = map(fmean,columns)
        v,w = (fmean((x-mu)**2 for x in xs) for xs,mu in zip(columns,(m,n),strict=True))
        floor = 1e-6*max(v,w,(m-n)**2)
        if floor==0:
            coeff.append((0.,0.))
        elif name=="Linear":
            coeff.append((0.,(n-m)/max((v+w)/2,floor)))
        else:
            v,w = max(v,floor),max(w,floor)
            coeff.append((.5/v-.5/w,n/w-m/v))
    # The intercept is constant across examples and is immaterial for a threshold sweep.
    def score(xs):
        val = math.fsum(x*(a*x+b) for x,(a,b) in zip(xs,coeff,strict=True))
        require(math.isfinite(val),"Non-finite discriminant")
        return val
    return score


def sweep(samples):
    """Descending cutoffs, including a distinct always-positive policy. Never split a score tie."""
    bins = {}
    for score,y in samples:
        bins.setdefault(score,[0,0])[y]+=1
    p = sum(y for _,y in samples)
    n = len(samples)-p
    require(p and n,"Both classes must occur in validation and test")
    tp,fp = 0,0
    points = []
    for cutoff in sorted(bins,reverse=True):
        a,b = bins[cutoff]
        tp,fp = tp+b,fp+a
        if tp and (tp,fp)!=(p,n):
            points.append((cutoff,(tp,fp,p,n)))
    points.append((None,(p,n,p,n)))
    return points


def f1(cell,q):
    tp,fp,p,n = cell
    return 2*q*tp*n / (q*(p+tp)*n+(1-q)*fp*p)


def endpoints(points, limits):
    best = [max(points,key=lambda t:f1(t[1],q)) for q in limits]
    return [cells for _,cells in best]


def select(points,limits):
    lo,hi = limits
    p,n = points[0][1][2:]
    h = math.sqrt(lo*hi/((1-lo)*(1-hi)))
    def relative(options):
        left,right = endpoints(options,limits)
        a,b = f1(left,lo),f1(right,hi)
        return max(options,key=lambda t:min(f1(t[1],lo)/a,f1(t[1],hi)/b))[0]
    smooth = [(x,(a+.5,b+.5,p+1,n+1)) if x is not None else (x,cell)
              for x,cell in points for a,b,_,_ in [cell]]
    cuts = [relative(points)]
    for q in (h/(1+h),p/(p+n),lo):
        cuts.append(max(points,key=lambda t,prev=q:f1(t[1],prev))[0])
    cuts.extend([max(points,key=lambda t:t[1][0]*n-t[1][1]*p)[0],relative(smooth)])
    return dict(zip((*RULES,SMOOTH),cuts,strict=True))


def classify(examples, t):
    tp = fp = 0
    p = sum(y for _,y in examples)
    for value,y in examples:
        if t is None or value>=t:
            tp += y
            fp += 1-y
    return [tp,fp,p,len(examples)-p]


def measure(plan,root):
    validate(plan)
    result = []
    for ds in plan["datasets"]:
        rows,details = read_dataset(root,ds)
        trials=[]
        for split,train,valid,test in partitions(rows,ds["block"],plan["seeds"]):
            for name in SCORERS:
                score = fit(train,name)
                v = [(score(x),y) for x,y in valid]
                val = sweep(v)
                policies = [select(val,limits) for limits in plan["ranges"]]
                # Fit and lock every operating point before evaluating labels on the held-out partition.
                out = [(score(x),y) for x,y in test]
                candidate = sweep(out)
                for idx,(limits,cuts) in enumerate(zip(plan["ranges"],policies,strict=True)):
                    tests = {k:dict(cutoff=t,validation=classify(v,t),test=classify(out,t)) for k,t in cuts.items()}
                    trials.append(dict(split=split,scorer=name,interval=idx,selected=tests,
                                       oracle=[list(c) for c in endpoints(candidate,limits)],
                                       validation=[list(c) for c in endpoints(val,limits)]))
        result.append(dict(name=ds["name"],sample=details,records=trials))
    return dict(panels=result)


def normalized(cell, optimum, q):
    for a,b,p,n in (cell,optimum):
        require(p>0 and n>0 and 0<=a<=p and 0<=b<=n,"Impossible classification counts")
        # Reconstruct F1 through weighted TP, FN and FP masses, independently of the count formula.
        tp,fn,fp = q*a/p, q*(p-a)/p, (1-q)*b/n
        require(math.isclose(f1((a,b,p,n),q),2*tp/(2*tp+fn+fp),abs_tol=1e-13),"F1 mismatch")
    require(cell[2:]==optimum[2:] and optimum[0]>0,"Changing test denominators")
    value = f1(cell,q)/f1(optimum,q)
    require(0<=value<=1+1e-12,"Oracle is dominated at an endpoint")
    return value


def analyze(plan,measurements):
    validate(plan)
    metrics, panels, sensitivity, observations, oracle_rows = [],[],[],[],[]
    primary = {k:[] for k in (*RULES,SMOOTH)}
    for spec,ds in zip(plan["datasets"],measurements["panels"],strict=True):
        name = spec["name"]
        require(name==ds["name"],"Changed data labels")
        n=ds["sample"]
        splits = [str(i) for i in ([1,2,3] if spec["block"] else plan["seeds"])]
        metrics.append([name,n["rows"],n["distinct"],n["features"],spec["positive"],n["positives"],len(splits)])
        for j,(lo,hi) in enumerate(plan["ranges"]):
            for model in SCORERS:
                rows = [x for x in ds["records"] if x["scorer"]==model and x["interval"]==j]
                require([r["split"] for r in rows]==splits,"Unexpected partition order")
                scores = {k:[] for k in primary}
                for r in rows:
                    label = [name,model,r["split"],lo,hi]
                    oracle_rows.append([*label,*[str(y) for y in r["oracle"]]])
                    selected = r["selected"]
                    require(set(selected)==set(scores),"Missing operating point")
                    validation = {}
                    for rule in scores:
                        c=selected[rule]
                        train_values, test_values = [
                            [normalized(c[group],best,q) for best,q in zip(r[bench],(lo,hi),strict=True)]
                            for group,bench in [("validation","validation"),("test","oracle")]]
                        validation[rule]=min(train_values)
                        value=min(test_values)
                        scores[rule].append(value)
                        observations.append([*label,rule,"always" if c["cutoff"] is None else repr(c["cutoff"]),
                                             str(c["validation"]),str(c["test"]),*[number(x,7) for x in test_values]])
                    require(validation["Relative"]>=max(validation.values())-1e-12,
                            "The proposed rule lost on its own selection objective")
                means = {k:fmean(v) for k,v in scores.items()}
                diff = [x-y for x,y in zip(scores["Relative"],scores["Midpoint"],strict=True)]
                if not j:
                    for k,x in means.items():
                        primary[k].append(x)
                    panels.append([name,model,*[number(means[k]) for k in RULES]])
                sensitivity.append([name,model,f"{lo:g}-{hi:g}",number(means["Relative"]),number(means[SMOOTH]),
                                    number(min(diff)),number(max(diff))])
    avg = {k:fmean(v) for k,v in primary.items()}
    comparisons=[]
    a=primary["Relative"]
    for name,b in primary.items():
        diffs = [x-y for x,y in zip(a,b,strict=True)]
        comparisons.append([name,number(avg[name]),number(fmean(diffs)),
                            sum(d>1e-12 for d in diffs),sum(abs(d)<=1e-12 for d in diffs),
                            sum(d< -1e-12 for d in diffs),number(min(diffs)),number(max(diffs))])
    low,high = plan["ranges"][0]
    theorem = ("For a fixed cutoff let t and f denote true and false positive rates and x = (1 − p)/p "
               "the negative-to-positive odds at prevalence p. Its population F1 under these rates equals "
               "2t/(1 + t + xf). Denote this score by F and the best score among the thresholds at p by B. "
               "At any p the retained fraction F/B is the minimum of F divided by each competing positive "
               "score. The ratio against a competitor with rates u and v and u > 0 is "
               "(t/u)(1 + u + xv)/(1 + t + xf). Its derivative has the sign of v(1 + t) − f(1 + u) "
               "when t is positive. Thus each pairwise ratio takes its minimum at an endpoint. "
               "Taking the minimum over both the finite competitors and the prevalence interval commutes. "
               "The smallest retained fraction is therefore the smaller of the two endpoint ratios, "
               "even when the best cutoff changes inside the interval. A cutoff with t = 0 retains zero. "
               "The always-positive rule keeps B positive. The argument requires fixed class-conditional "
               "score distributions and concerns a ratio of population rates, not the expectation of a "
               "finite-batch score or the difference from the best score.")
    techniques=[
        theorem,
        f"We fixed the primary prevalence interval at {low:g} to {high:g}. Relative maximizes the smaller "
        "of the two endpoint ratios on validation data. Midpoint maximizes F1 at the midpoint on the log "
        "odds scale. Observed uses validation prevalence. Low optimizes at the lower endpoint, which maximizes "
        "the worst absolute F1 because each fixed rule has its smallest score there. Youden maximizes "
        "sensitivity minus the false positive rate. We evaluated every distinct validation score with an "
        "inclusive cutoff, preserving ties. We represented the full set by always predicting positive, "
        "omitted cutoffs with no true positives and took the highest numeric cutoff in an exact objective tie. "
        "The always-positive option came last. Two sweeps of the ordered operating points suffice for Relative.",
        "We removed exact duplicate feature vectors before splitting, retaining one observation. Conflicting "
        "labels, shared vectors across blocks and nonfinite predictors were grounds to stop. For unblocked "
        "data we sorted each class by the SHA-256 digest of the decimal seed, a vertical bar and the Python "
        "tuple representation of the floating-point features. The first floor of one quarter per class formed "
        "the test set, the next quarter of the same size the validation set and the rest the training set. "
        "For three-block designs we rotated the sorted blocks through training, validation and test in "
        "cyclic order. S1 File lists the input fields, partitions, scores and raw confusion counts.",
        "We compared two fixed scoring rules. Within each class we estimated feature means and variances "
        "using the class count as divisor. Linear weights the difference of class means by the reciprocal "
        "of the equally pooled within-class variance. Gaussian subtracts the negative-class diagonal Gaussian "
        "log likelihood from its positive-class counterpart. We omitted feature-independent intercepts. "
        "Variance floors were one millionth of the largest of the two empirical variances and the squared "
        "class mean difference per feature. Features with all three quantities zero contributed zero.",
        "After fixing thresholds without access to test scores we counted held-out predictions. We evaluated "
        "retention against a separate best threshold for each endpoint on the test score curve. This "
        "retrospective comparator has access to test labels and is an optimistic reference, not a deployable "
        "rule. We took the worse endpoint per split, averaged across splits for each data set and scorer, "
        "then averaged the resulting panel means equally. We checked F1 using both counts and class-weighted "
        "confusion masses. Reused rows and classifiers make splits dependent. We report finite comparisons "
        "and extrema rather than treating splits as independent trials.",
        "For sensitivity we changed the prevalence interval and also evaluated a version of Relative that "
        "adds one half to each binary cell during threshold selection, keeping the always-positive rates exact. "
        "The smoothed calculation uses the same candidate cutoffs. All reported test scores use unsmoothed counts."
    ]
    return dict(abstract=f"Across {len(a)} equally weighted data and scorer combinations, mean worst-case "
                f"retention was {number(avg['Relative'])} for the endpoint rule and {number(avg['Midpoint'])} "
                f"for midpoint tuning. The endpoint rule won {comparisons[1][3]} comparisons and lost {comparisons[1][5]}.",
                methods=techniques,
                tables=[table("Predictors and binary outcomes after removing exact duplicates",
                              ["Data","Rows","Kept","Fields","Positive","Cases","Splits"],metrics,
                              "Fields gives the number of predictors. Positive denotes the class symbol and Cases its retained size."),
                        table("Mean of the worse endpoint retention on test data",
                              ["Data","Score",*RULES],panels,
                              "A value of one would retain the endpoint-specific optimum at both ends in every split."),
                        table("Equally weighted results and paired contrasts with Relative",
                              ["Rule","Mean","Diff.","Wins","Ties","Losses","Min.","Max."],comparisons,
                              "Differences are Relative minus the named rule. Wins, ties within 1e-12 and losses "
                              "refer to Relative. The last columns span the panel differences."),
                        table("Sensitivity to the prevalence interval and smoothed selection",
                              ["Data","Score","Interval","Relative","Smoothed","Min.","Max."],sensitivity,
                              "The last columns bound the observed split differences between Relative and Midpoint.")],
                results=[f"The smallest and largest panel differences against midpoint tuning were "
                         f"{comparisons[1][-2]} and {comparisons[1][-1]}. The validation optimum was checked on every "
                         "split. This comparison on the selection sample gives no guarantee on a held-out sample."],
                supplement=[table("Frozen operating points",["Input","Score","Split","Low","High","Rule","Cut",
                                  "Validation","Test","Lower retention","Upper retention"],observations,
                                  "The count order is true positives, false positives, all positives and all negatives."),
                            table("Held-out optima by endpoint",["Input","Score","Split","Low","High","Left","Right"],
                                  oracle_rows,"The same count order applies.")],
                checks=["Selection on validation precedes test evaluation.",
                        "Endpoint maxima and an independent weighted-mass F1 calculation were checked."],
                audit=[f"공개 자료 {len(plan['datasets'])}개 · 점수 함수 {len(SCORERS)}개 · 검증된 결정 {len(observations)}개",
                       f"양 끝점 기준 {number(avg['Relative'])} · 중간값 기준 {number(avg['Midpoint'])}"])

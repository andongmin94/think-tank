"""Cost and case-separation audit for selecting candidates from repeated evaluations."""
from collections import Counter
from math import ceil, comb, isclose, sqrt
from random import Random
from statistics import fmean, median

from journal_compare import direction
from journal_values import number, require, table


def endpoints(row, exclude=None):
    """Check the two selection extremes by leaving one column out explicitly."""
    scores = row["scores"]
    m = [j for j in range(len(scores)) if j!=exclude]
    r = len(scores[0])
    one, many = [],[]
    for j in range(r):
        base = {i:scores[i][j] for i in m}
        pooled = {i:sum(scores[i][:j]+scores[i][j+1:]) for i in m}
        for chosen,evaluate,denominator,target in ((base,pooled,(r-1)*row["scale"],one),
                                                   (pooled,base,row["scale"],many)):
            best = max(chosen.values())
            winners = [i for i,v in chosen.items() if v==best]
            if row["panel"] == 2:
                value = fmean(row["outer"][i] for i in winners)/row["test"]
            else:
                value = fmean(evaluate[i] for i in winners)/denominator
            target.append(100*value)
    return fmean(one),fmean(many)


def check_rows(rows, cfg, *, exhaustive=False):
    r = cfg["splits"]
    seen = set()
    for row in rows:
        key = row["panel"],row["task"]
        require(key not in seen and key[0] in range(3) and len(row["curve"]) == r-1,
                "Missing split or repeated task")
        seen.add(key)
        require(all(0<=x<=100+1e-10 and se>=0 and
                    n==(comb(r,k) if min(k,r-k)<=3 else cfg["samples"])
                    for k,(x,n,se) in enumerate(row["curve"],1)), "Invalid budget result")
        exact = endpoints(row)
        require(all(isclose(e,row["curve"][j][0],abs_tol=1e-10) for e,j in zip(exact,(0,-1),strict=True)),
                "Outer or archival scoring disagrees with column deletion")
        if exhaustive:
            for j,(a,b) in enumerate(row["omit"]):
                x,y = endpoints(row,j)
                require(isclose(a,x,abs_tol=1e-10) and isclose(b,y,abs_tol=1e-10),
                        "Candidate deletion mismatch")


def sensitivity(values):
    rng = Random(14371)
    n = len(values)
    samples = sorted(fmean(rng.choices(values,k=n)) for _ in range(5000))
    return number(samples[124]),number(samples[4874])


def report(cfg,s,obs):
    rows = obs["rows"]
    check_rows(rows,cfg)
    m = cfg["matrices"]
    labels = ["Published","Additional","Outer"]
    candidates = [[x["label"] for x in m["scores"]]]*2+[cfg["policies"]]
    groups = [[x for x in rows if x["panel"]==i] for i in range(3)]
    require(all(len(g)>1 for g in groups),"No eligible tasks in one comparison")
    r = cfg["splits"]
    key = sorted({j for j in (1,2,3,5,10,15,r-1) if j<r})
    costs,stability,omitted,scores,full,detail = [],[],[],[],[],[]
    gains = []
    for i,group in enumerate(groups):
        label = labels[i]
        p = len(candidates[i])
        curve = [fmean(x["curve"][j][0] for x in group) for j in range(r-1)]
        if i!=2:
            ref = (s["moments"] if i==0 else s["followup"]["observations"])[0]
            require(len(group)==ref["sizes"][0] and all(abs(curve[j]-v)<1e-9 for j,v in
                    zip((0,-1),ref["means"],strict=True)), "Published selection averages changed")
        prev = 1
        for k,accuracy in enumerate(curve,1):
            se = sqrt(sum(x["curve"][k-1][2]**2 for x in group))/len(group)
            full.append([label,k,p*k,number(accuracy,6),number(accuracy-curve[0],6),number(se,6)])
            if k in key and k>1:
                costs.append([label,k,p*k,number(accuracy),number(accuracy-curve[0]),
                              number((accuracy-curve[prev-1])/(p*(k-prev)),6)])
                prev = k
        diffs = [x["curve"][-1][0]-x["curve"][0][0] for x in group]
        gains.append(fmean(diffs))
        fixed = fmean(x["fixed"] for x in group)
        signs = Counter(map(direction,diffs))
        scores.append([label,len(group),number(fixed),number(curve[0]),number(curve[-1]),number(gains[-1]),
                       f'{signs[1]}/{signs[0]}/{signs[-1]}'])
        variants = []
        for j,title in enumerate(candidates[i]):
            value = fmean(x["omit"][j][1]-x["omit"][j][0] for x in group)
            variants.append(value)
            omitted.append([label,title,number(value,6)])
        lower = fmean(sorted(diffs)[:-ceil(len(group)*0.1)])
        stability.append([label,number(median(diffs)),*sensitivity(diffs),number(lower),
                          number(min(variants)),number(max(variants))])
        for x,d in zip(group,diffs,strict=True):
            detail.append([label,x["task"],number(x["curve"][0][0]),number(x["curve"][-1][0]),number(d)])
    outer = groups[2]
    excluded = Counter(reason for _,reason in obs["omitted"])
    n = len(outer)
    a,b,c,d = (sum(row[k] for row in outer) for k in ("train","test","removed_train","removed_test"))
    repeated = len({x["task"] for x in outer} & {x["task"] for x in groups[0]+groups[1]})
    weighted = sum((x["curve"][-1][0]-x["curve"][0][0])*x["test"] for x in outer)/b
    sample = []
    for order,group in [("All",outer),("No removals",[x for x in outer if not x["removed_train"]+x["removed_test"]]),
                        ("With removals",[x for x in outer if x["removed_train"]+x["removed_test"]])]:
        if group:
            mean = [fmean(x["curve"][j][0] for x in group) for j in (0,-1)]
            sample.append([order,len(group),sum(x["test"] for x in group),*map(number,mean),number(mean[1]-mean[0])])
    tables = [
        table("Selection accuracy on complementary score columns and on held-out series",
              ["Panel","Tasks","Fixed","One","Many","Gain","W/T/L"],scores,
              f"Accuracy is a percentage. Gain is Many ({r-1} selection splits) minus One in percentage points. W/T/L counts positive, zero and negative task differences, treating absolute differences up to 1e-10 as zero. Fixed uses {m['fixed']} for published scores and {cfg['fixed']} in the outer experiment."),
        table("Accuracy and marginal return as selection work increases",
              ["Panel","Splits","Fits","Accuracy","Gain","Per fit"],costs,
              "Fits counts logical candidate fits for selection per task. Gain is relative to one split. Per fit divides the change since the preceding displayed budget by the extra fits, starting from one split. Both changes are in percentage points. Intermediate budgets use sampled subsets."),
        table("Sensitivity of the mean gain in percentage points",
              ["Panel","Median","Low","High","Trim","Min","Max"],stability,
              "Median is the median task gain. Low and High are task bootstrap percentiles. Trim removes the largest tenth of gains, rounding the number up. Min and Max bound mean gains after omitting one candidate at a time."),
        table("Outer evaluation by presence of repeated series",
              ["Tasks grouped by filter","Tasks","Cases","One","Many","Gain"],sample,
              "Cases are retained official test series. The filter removes repeated standardized vectors within training, across partitions and within testing. The subgroup comparison is descriptive.")
    ]
    limits = f"{cfg['max_train']} training rows, {cfg['max_test']} test rows and {cfg['max_length']} observations per series"
    methods = [
        f"We used the published accuracy matrices for {', '.join(candidates[0])}. Each task has {r} common columns. We separated the additional tasks by matching their identifiers and verifying the published table means to within 1e-6 in proportions. Each task receives equal weight in its panel. We compared selection policies on identical matrices and kept all score digits as integers on a common task scale.",
        "For a subset of k columns, we maximized the sum of accuracies across that subset. We averaged the evaluation scores of all maximizers, giving the expected performance of uniform tie breaking. In both published panels we evaluated on all complementary columns. At one split this averages the held-out performance of each single-column choice. At the largest budget this is leave-one-column-out selection. The columns can reuse the same cases.",
        f"For each k from 1 to {r-1} we averaged over all subsets when the smaller of k and its complement was at most three. For other k we averaged over {cfg['samples']} permutations per task, using nested prefixes. We recorded simulation standard errors in S1 File. The one-split and largest budgets were checked by direct column omission. We used NumPy {obs['numpy']} and SciPy {obs['scipy']}. The seed for each task is the first eight bytes of SHA-256 on the UTF-8 text joining {cfg['seed']}, purpose and task name with vertical bars, interpreted as an unsigned big-endian integer. Purposes are published, partition and outer.",
        f"We next used official train and test files for univariate series with a common length and complete data. We limited the computation to {limits}, requiring length at least two. The training count times the total count times series length could not exceed {cfg['max_operations']}. We required at least {cfg['min_train']} retained training cases and two classes with at least {cfg['min_class']} cases in every class. An empty filtered test set was ineligible.",
        "We centered each series and divided by its population standard deviation when positive. For duplicate detection only, we rounded to twelve decimal places and made signed zeros identical. Within a task we retained the first occurrence of each vector in training order, then the first still unseen occurrence in test order, regardless of label. All partitioning and candidate comparisons for selection used the training part alone. The outer cases were scored after fixing the training-side inputs to every decision.",
        f"We generated {r} stratified random validation subsets within each training set. Python random.Random sampled within classes ordered by label, rounding {cfg['validation_fraction']} times the class size to the nearest integer with ties to even, keeping at least one case on each side. We used the same partitions for all candidates. The remaining cases in each split trained the candidates. We used squared Euclidean distance and tested {', '.join(cfg['policies'])}. Centroid and NN1 use the nearest class mean or nearest series. NN5 takes a plurality vote over five neighbors. Diff1 and DiffMean use the nearest neighbor or centroid on first differences. Distance ties between series follow training order. Class ties follow the byte order of labels.",
        "After computing the training-only scores we fitted each candidate on all retained training cases and evaluated it on the same untouched outer sample for every budget. For each possible choice we used its corresponding outer accuracy. Evaluation never used complementary inner scores in this experiment. Caching distances and reusing fits changes elapsed time. The cost comparison counts one logical fit per candidate per selection split and omits the final refit common to all budgets.",
        "For descriptive task sensitivity we resampled whole task differences with replacement within panel, retaining the same count. We report ordered draws 125 and 4875 of 5000 bootstrap means using Python random.Random with seed 14371 reset per panel. This calculation assumes exchangeable independent tasks and ignores dependence among related tasks. We also removed the largest gains and varied the candidate set. These checks do not give coverage guarantees across future tasks."
    ]
    reasons = {"equallength":"variable length","length":"length rule","missing":"flagged missing values",
               "size":"row or computation cap","training":"training support","empty":"empty test set"}
    excluded_text = ", ".join(f"{reasons.get(reason,reason)} ({count})" for reason,count in sorted(excluded.items()))
    return dict(tables=tables,methods=methods,
        abstract=(f"In panels of {len(groups[0])} and {len(groups[1])} tasks, selecting on {r-1} published splits instead of one changed mean accuracy by {number(gains[0])} and {number(gains[1])} percentage points. A separate experiment on {n} tasks used {len(candidates[2])} inexpensive alternatives and {b} retained outer test series. The corresponding change was {number(gains[2])} points."),
        results=[f"Of {n+len(obs['omitted'])} raw tasks, {n} met the criteria. The first exclusion reasons were {excluded_text or 'none'}. Filtering removed {c} training and {d} test rows, leaving {a} training and {b} test rows. Exactly {repeated} outer task names also occurred in the published panels. Weighting the outer tasks by their retained test counts gave a gain of {number(weighted)} percentage points."],
        supplement=[table("All budgets",["Panel","k","Fits","Accuracy","Gain","Simulation SE"],full,
                          "SE propagates independent task permutation errors. It is zero for exact enumeration."),
                    table("Candidate deletions",["Panel","Omitted","Gain"],omitted,"Largest budget minus one split."),
                    table("Task gains",["Panel","Task","One","Many","Gain"],detail,"Equal weights within each panel.")],
        checks=[f"Verified both selection extremes for {len(rows)} task-panel pairs and the reference means."],
        audit=[f"선택 자료와 분리한 시험 과제 {n}개 · 시험 시계열 {b:,}개 · 변화 {number(gains[2])}%p"],
        diagnostic="Selection budget and untouched outer evaluation",criterion_met=all(d>0 for d in gains))

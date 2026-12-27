"""Check decisions in test F1 units as well as relative to an attainable score."""
from collections import Counter
from journal_compare import balanced, direction, omitted
from journal_values import number, require, table

POLICIES = ("Relative","Midpoint","Absolute","Interval")


def score(counts,x):
    tp,fp,p,n = counts
    require(0 <= tp <= p and 0 <= fp <= n and min(p,n)>0, "Invalid classification counts")
    sensitivity,noise = tp/p,fp/n
    return 2*sensitivity/(1+sensitivity+x*noise)


def metrics(row, limits, i):
    cell = row["test"][i]
    odds = [1/q-1 for q in limits]
    best = [score(c,x) for c,x in zip(row["oracle"],odds,strict=True)]
    values = [score(cell,x) for x in odds]
    retention = min(v/b for v,b in zip(values,best,strict=True))
    gap = max(b-v for v,b in zip(values,best,strict=True))
    worst,at,ref = row["loss"][i]
    require(0<=retention<=1+1e-11 and -1e-11<=gap<=worst+1e-11 and odds[1]<=at<=odds[0]
            and all(c[2:]==cell[2:] for c in [*row["oracle"],ref])
            and abs(score(ref,at)-score(cell,at)-worst)<1e-10, "Additive loss outside reference bounds")
    if worst-gap > 1e-10:
        def derivative(c):
            t,f = c[0]/c[2],c[1]/c[3]
            return -2*t*f/(1+t+at*f)**2
        require(odds[1]<at<odds[0] and abs(derivative(cell)-derivative(ref))<1e-10,
                "Claimed interior maximum is not stationary")
    return (retention,*values,gap,worst)


def mean(rows,policy,field):
    return balanced(rows,["name","scorer"],lambda x:x["values"][policy][field])


def contrast(rows,i=1,j=0):
    return mean(rows,0,j)-mean(rows,i,j)


def report(cfg,s,obs):
    primary = s["config"]
    additional = s["followup"]["settings"]
    expected = set()
    datasets = []
    for group,settings in enumerate((primary,additional)):
        for spec in settings["datasets"]:
            seeds = ["1","2","3"] if spec["block"] else list(map(str,settings["seeds"]))
            for split in seeds:
                for scorer in ("Linear","Gaussian"):
                    for j in range(len(cfg["ranges"])):
                        expected.add((group,spec["name"],split,scorer,j))
        origin = s["observations"]["panels"] if group==0 else s["followup"]["observations"]
        for x in origin:
            sample = x["sample"]
            datasets.append([x["name"],sample["rows"],sample.get("removed",0),sample["distinct"],
                             sample["features"],sample["positives"],len({r.get("seed",r.get("split")) for r in x["records"]})])
    records = []
    for row in obs["rows"]:
        key = row["panel"],row["name"],row["split"],row["scorer"],row["interval"]
        require(key in expected, "Duplicate or unplanned threshold decision")
        expected.remove(key)
        vals = [metrics(row,cfg["ranges"][row["interval"]],i) for i in range(len(POLICIES))]
        records.append(dict(row,values=vals))
    require(not expected, "Missing split, endpoint or scorer")
    performance,change,scorers,robust,interior,by_data = [],[],[],[],[],[]
    passed = True
    abstract = []
    examples = []
    for j in range(len(cfg["ranges"])):
        for panel,name in enumerate(("Initial","Added")):
            tag = f"{name} {j+1}"
            rows = [r for r in records if r["interval"]==j and r["panel"]==panel]
            for i,policy in enumerate(POLICIES):
                performance.append([tag,policy,*[number(mean(rows,i,z),5) for z in range(5)]])
            if j==0:
                passed &= contrast(rows)>0 and contrast(rows,2)>0 and contrast(rows,1,2)<0
                abstract.append([number(contrast(rows,i,z),5) for i,z in ((1,0),(2,0),(1,1),(1,2))])
            for i in (1,2,3):
                change.append([tag,POLICIES[i],*[number(contrast(rows,i,z),5) for z in range(5)]])
            loo = omitted(rows,"name",contrast)
            line = [tag]
            for model in ("Linear","Gaussian"):
                subset = [r for r in rows if r["scorer"]==model]
                line.append(number(contrast(subset),5))
            signs = Counter()
            for ds in loo:
                subset = [r for r in rows if r["name"]==ds]
                signs[direction(contrast(subset))]+=1
                by_data.append([tag,ds,number(contrast(subset),5),number(contrast(subset,2),5),
                                number(contrast(subset,1,1),5),number(contrast(subset,1,2),5),number(loo[ds],5)])
                for scorer in ("Linear","Gaussian"):
                    cell = [r for r in subset if r["scorer"]==scorer]
                    scorers.append([tag,ds,scorer,len(cell),*[number(contrast(cell,i),6) for i in (1,2,3)]])
            robust.append([*line,f"{signs[1]}/{signs[0]}/{signs[-1]}",number(min(loo.values()),5),number(max(loo.values()),5)])
            additive = [r["values"][2][4]-r["values"][2][3] for r in rows]
            count = sum(x>1e-10 for x in additive)
            altered = sum(r["validation"][2]!=r["validation"][3] for r in rows)
            interior.append([tag,len(rows),altered,count,number(max(0,max(additive)) if count else 0,6)])
            if count:
                r = rows[additive.index(max(additive))]
                worst,x,oracle = r["loss"][2]
                examples.append([tag,r["name"],r["split"],r["scorer"],number(1/(1+x),6),
                                 number(r["values"][2][3],6),number(worst,6)])
    def paired(j):
        return " and ".join(x[j] for x in abstract)
    range_text = ", ".join(f"{i+1} from {a} to {b}" for i,(a,b) in enumerate(cfg["ranges"]))
    tables = [
        table("Samples and test designs",["Data","Raw","Invalid","Kept","Fields","Cases","Splits"],datasets,
              "Invalid counts designated sentinel rows. Kept also removes exact duplicate predictors. Fields counts predictors. Cases counts retained positives. The first panel is followed by the added data sets."),
        table("Retention and absolute performance at fixed validation cutoffs",
              ["Panel","Rule","Retain","Low","High","Ends","Full"],performance,
              f"Interval numbers are {range_text}. Retain is the smaller endpoint ratio. Low and High are F1 at the two prevalences. Ends and Full are maximum absolute shortfalls over the endpoints and entire interval. Larger shortfalls are worse. Interval is an exploratory rule."),
        table("What changes when choosing Relative",
              ["Panel","Against","Retain","Low","High","Ends","Full"],change,
              "Relative minus the indicated rule on each scale. Differences use unrounded scores. A negative change in a shortfall favors Relative."),
        table("Sensitivity of the retention advantage over Midpoint",
              ["Panel","Linear","Gaussian","W/T/L","Omit min","Omit max"],robust,
              "The first two contrasts use one scorer at a time. W/T/L compares data set means with ties within 1e-10. Omit columns bound the average difference after deleting each data set in turn."),
        table("Interior absolute shortfalls and changes in validation choice",
              ["Panel","Decisions","Changed","Interior","Max extra"],interior,
              "Each decision is one split and scorer. Changed counts different validation operating points for Absolute and Interval. Interior counts Absolute test shortfalls exceeding the worse endpoint by more than 1e-10. Max extra gives the largest such difference in F1 units.")
    ]
    support = [table("Dataset effects",["Panel","Data","Midpoint","Absolute","Low","High","Omitted"],by_data,
                     "Relative minus each named comparator in retention, both endpoint F1 changes against Midpoint and the mean retention contrast against Midpoint in the remaining data."),
               table("Sensitivity by data and score function",["Panel","Data","Function","Splits","Midpoint","Absolute","Interval"],scorers,
                     "Relative minus each comparator in retention.")]
    if examples:
        support.append(table("Largest interior excess for Absolute",["Panel","Data","Split","Function","Prevalence","Ends","Full"],examples,
                             "One maximal held-out example per panel and interval with an interior excess."))
    methods = [
        "Consider a finite family of fixed cutoffs under class prevalence shift. Write p for prevalence, t for sensitivity, f for the false positive rate and x = (1 − p)/p. With fixed class-conditional rates the population F1 is 2t/(1 + t + xf). The target is this function of rates. It need not equal the expected F1 in a finite batch. Write B for the best available F1 at each p. Including an always-positive choice keeps B positive.",
        "For a cutoff with t positive the ratio to a competitor with rates u and v and positive u is (t/u)(1 + u + xv)/(1 + t + xf). Its derivative in x has the sign of v(1 + t) − f(1 + u). Each pairwise ratio therefore attains its minimum at an endpoint. Retention F1/B is the minimum of these ratios. Minimizing jointly over competitors and prevalence in either order gives the worse endpoint retention, including when the best competitor changes. A cutoff with zero sensitivity has zero retention.",
        f"We used the following prevalence intervals, numbered in order, {range_text}. The first is primary. These ranges are sensitivity settings. Relative maximizes the smaller endpoint retention on validation data. Midpoint maximizes F1 at the geometric mean of the endpoint odds. Absolute minimizes the larger of the two endpoint shortfalls B minus F1. Absolute thus measures loss in F1 units without dividing by the ceiling. No operating costs enter the comparison.",
        "We added an exploratory fourth rule, Interval, minimizing the largest absolute shortfall on the full interval. For positive t write F1 as 1/(A + D x), where A = (1 + t)/(2t) and D = f/(2t). Against a competitor with coefficients U and V, the difference 1/(U + V x) − 1/(A + D x) can peak inside the interval. Its derivative vanishes when sqrt(D)(U + V x) = sqrt(V)(A + D x). An isolated interior maximum requires 0 < V < D because the derivative changes from positive to negative only in this case. We evaluated both endpoints and that root when in range. Equal or zero slopes require only the endpoints.",
        "Taking the maximum over competitors gives the full absolute shortfall. The oracle scan retains the upper convex hull of the receiver operating characteristic points because each fixed F1 contour is a line and its upper level set is a half-plane. The selectable thresholds remain deterministic and include off-hull points. A zero test sensitivity gives the largest shortfall at the higher prevalence. For every recorded interior excess we checked the difference and equality of derivatives directly using sensitivity and false positive rates.",
        "We removed repeated predictor vectors before splitting, rejected conflicting labels and treated blocks as indivisible. In unblocked data we sorted each class by SHA-256 of the decimal seed, a vertical bar and the Python tuple representation of its floating-point predictors. The first quarter rounded down formed the test set, the next equal number formed validation and the rest trained the scores. For three blocks we rotated the sorted blocks through training, validation and test. S1 File specifies the header flag, leading columns skipped, excluded trailing columns, class symbols, sentinel handling, blocks and seeds.",
        "For each feature z let a and b be the negative and positive training means, and v and w the corresponding variances with class size as divisor. The floor d equals 1e-6 times the maximum of v, w and (a − b)². Linear sums z(b − a)/max(d, (v + w)/2). Gaussian floors both variances at d and sums z²(1/v − 1/w)/2 + z(b/w − a/v). Features with d zero contribute zero. Constant intercepts are unnecessary.",
        "We swept validation scores in descending order with ties included, dropping zero true positive decisions. The lowest score was replaced by the always-positive choice to cover future observations below that score. Exact objective ties favored the first candidate. A separate rank count checked the sweep. We used the full validation partition. We then applied the fixed decisions to test data, computing a new, optimistic reference curve from the labeled test scores. Test optima never entered cutoff selection.",
        "Within each split we evaluated the worst ratio and both absolute shortfalls before averaging. We weighted splits equally within scorer and data set, scorers equally within data set and data sets equally within each panel. The additional data sets had previously been analyzed over the primary interval. These finite comparisons reuse cases and fitted scores.",
        "In S1 File each count vector lists true positives, false positives, positives and negatives. Validation, test and loss entries use the order Relative, Midpoint, Absolute and Interval. Each loss record gives the largest shortfall, its negative-to-positive odds and the best competitor counts there. Equal performance within 1e-10 was treated as a tie when summarizing the data sets."
    ]
    return dict(tables=tables,methods=methods,
        abstract=(f"Across the initial and added panels, the mean retention differences against the log-odds midpoint were {paired(0)}, respectively, on the primary range from {cfg['ranges'][0][0]} to {cfg['ranges'][0][1]}. The corresponding differences against minimax absolute endpoint shortfall were {paired(1)}. Against the midpoint, F1 changed by {paired(2)} at the lower prevalence and by {paired(3)} at the higher prevalence."),
        results=["S1 File reports the separate data set contrasts, score-family results, validation and test counts, and odds and competitor counts attaining the largest test shortfalls."],
        supplement=support,checks=[f"Verified all {len(records)*len(POLICIES)} policy observations and interior witnesses."],
        audit=[f"절대 손실과 상대 유지율 대조 · {len(datasets)}개 자료 · {len(records)*len(POLICIES):,}개 판단"],
        diagnostic="Endpoint trade-offs and continuous additive regret",criterion_met=passed)

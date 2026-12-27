"""Keep the same risk set across entry policies. Separate sampling, timing and assignment."""
from collections import Counter
from math import isclose

from journal_challenge import chart
from journal_compare import direction
from journal_fragility import compare, difference, scenario
from journal_values import number, require, table

ARMS = (("All",False,False,False),("All capped",False,False,True),
        ("Eligible",True,False,False),("Equal",True,True,False),("Equal capped",True,True,True))


def project(panel,restricted,limited,cap):
    pairs = Counter()
    for flag,*r,n in panel["cells"]:
        require(flag in (0,1) and len(r)==20+10*flag and type(n) is int and n>0, "Missing paired histories")
        if not flag and restricted:
            continue
        off = len(r)//2 if cap else 0
        a = off+10*limited
        pairs[tuple(r[a:a+5]+r[off+5:off+10])] += n
    require(pairs and (not limited or all(row[0]==row[5] for row in pairs)),
            "Common opportunity requires unchanged cohort membership")
    return [[*k,n] for k,n in sorted(pairs.items())]


def bootstrap(panel,extra):
    """Resample the complete joint distribution once per draw for all three assignments."""
    import numpy as np
    rows = [r[1:] for r in panel["cells"] if r[0]]
    cells = np.asarray(rows,dtype=np.int64)
    counts = cells[:,-1]
    rng = np.random.default_rng(extra["seed"])
    draws = rng.multinomial(counts.sum(),counts/counts.sum(),size=extra["draws"])
    weights = np.vstack([counts,draws])
    def rate(positive,negative):
        d = positive+negative
        return np.divide(positive,d,out=np.full(d.shape,np.nan),where=d>0)
    def value(offset):
        result = np.zeros(len(weights))
        for g in (0,1):
            mask = cells[:,offset]==g
            for h in range(4):
                indicator = np.eye(5,dtype=np.int64)[cells[:,offset+h+1]]
                a,b,c,d,m = (weights @ (indicator*mask[:,None])).T
                shift = rate(d,c)-rate(b+m,a)-rate(d+m,c)+rate(b,a)
                result += 100*(2*g-1)*(2*(h%2)-1)*(2*(h//2)-1)*shift
        return result
    full,first,limited = [value(i) for i in (0,5,10)]
    unrestricted = first-full
    equal = first-limited
    def summarize(q):
        v = np.sort(q[1:][np.isfinite(q[1:])])
        return [float(q[0]) if np.isfinite(q[0]) else None,len(v),
                *[float(v[round(t*(len(v)-1))]) if len(v) else None for t in (.025,.975)]]
    return [summarize(x) for x in (unrestricted,equal,equal-unrestricted,abs(equal)-abs(unrestricted))]


def paths(cells):
    s = scenario(cells,False)
    ranked,first,fixed,delta = [q["point"] for q in s["estimates"]]
    other = [[[0]*5 for _ in range(4)] for _ in range(2)]
    matched = []
    for row in cells:
        for i,t in enumerate(row[1:5]):
            other[row[5]][i][t] += row[-1]
        if row[0]==row[5]:
            matched.append(row)
    reverse = compare(other)
    parts = [difference(fixed,ranked),difference(first,fixed),
             difference(first,reverse),difference(reverse,ranked)]
    average = None
    if None not in parts:
        require(all(abs(a+b-delta)<1e-9 for a,b in (parts[:2],parts[2:])), "Regrouping paths disagree")
        average = (parts[0]+parts[2])/2
    same = scenario(matched,False)["estimates"][-1]["point"] if matched else None
    return [*parts,average,difference(delta,average),same]


def report(cfg,extra,obs,previous):
    import numpy as np
    panels = obs["challenge"]["panels"]
    require(len(panels)==len(cfg["panels"])+1, "Check the number of same-unit panels")
    all_rows,primary,bridge,uncertainty,flow,support,change,intervals = [],[],[],[],[],[],[],[]
    prior_samples = previous["observations"]["samples"]
    same_dates, scores = [], []
    for i,p in enumerate(panels):
        name,dates = p["name"],p["boundaries"]
        earlier = [r for r in prior_samples if (r["name"],r["boundaries"])==(name,dates)]
        if earlier:
            same_dates.append(name)
        require(p["units"]==p["eligible"]-p["prior"]-p["common"]==sum(r[-1] for r in p["cells"]),
                "Unreconciled eligibility")
        values = []
        for label,restrict,limited,cap in ARMS:
            raw = project(p,restrict,limited,cap)
            if i<len(cfg["panels"]) and label=="All":
                ref = next(r for r in obs["panels"][i]["scenarios"] if r["gap"]==extra["gap"]
                           and r["threshold"]==extra["threshold"])
                require(raw==ref["cells"], "Anchor mismatch")
            s = scenario(raw,False)
            a,b,_,d = s["estimates"]
            minimum = min(s["high"][:2])
            stable = all(v["stable"] for v in (a,b,d))
            reversed_sign = None not in (a["point"],b["point"]) and direction(a["point"])*direction(b["point"])<0
            supported = stable and reversed_sign and minimum>=cfg["minimum"]
            n = sum(r[-1] for r in raw)
            all_rows.append([name,label,n,s["movers"],minimum,number(a["point"],7),number(b["point"],7),
                             number(d["point"],7),"yes" if supported else "no"])
            support.append([name,label,number(d["lo"],7),number(d["hi"],7),d["missing"],d["change"],
                            "yes" if reversed_sign else "no","yes" if stable else "no"])
            if label=="All":
                bridge.append([name,*[number(x,7) for x in paths(raw)]])
            values.append((n,d["point"],minimum,b["point"]))
        all_units,_,keep,equal,capped = values
        if None not in (keep[1],equal[1]):
            scores.append((name,keep[1],equal[1]))
        require(keep[0]==equal[0]==capped[0] and keep[3]==equal[3], "Changed the control sample or first key")
        flow.append([name,p["eligible"],p["prior_days"],p["prior"],p["common"],p["units"],keep[0],
                     *p["gaps"],*p["switches"]])
        primary.append([name,keep[0],number(keep[1],7),number(equal[1],7),number(capped[1],7),
                        min(keep[2],equal[2])])
        change.append([name,all_units[0],number(all_units[1],7),number(difference(keep[1],all_units[1]),7),
                       number(difference(equal[1],keep[1]),7),number(difference(capped[1],equal[1]),7)])
        outcomes = bootstrap(p,extra)
        for j,(label,(pt,n,lo,hi)) in enumerate(zip(("Eligible","Equal","Difference","Magnitude"),outcomes,strict=True)):
            if j<2:
                check = (keep,equal)[j][1]
                require(pt==check or (check is not None and pt is not None and isclose(pt,check,abs_tol=1e-9)),
                        "Buyer proportions disagree with the grouped calculation")
            line = [name,label,number(pt,7),n,number(lo,7),number(hi,7)]
            uncertainty.append(line)
            if j>=2:
                intervals.append(line)
    reduced = sum(direction(abs(a)-abs(b))>0 for _,a,b in scores if direction(a))
    resolved = sum(float(row[-1])<0 for row in intervals if row[1]=="Magnitude" and row[-1]!="NA")
    passed = len(scores)==reduced==len(primary)
    other = panels[-1]
    history = next((r for r in prior_samples if r["name"]==other["name"] and r["boundaries"]==other["boundaries"]),None)
    reuse = (f"An earlier analysis included the same entry dates in {other['name']} with "
             f"{sum(r[-1] for r in history['pairs'])} ranked units. This study reuses that period with a "
             "different code exclusion and a matched entry comparison. It is not an unseen replication."
             if history else "The archive had already been screened. The additional comparison is exploratory.")
    main = table("Effect of equalizing opportunity within the same eligible codes",
        ["Source","Eligible n","Long","Equal","Capped","Min high"],primary,
        f"Long uses all candidate keys through the end of entry. Equal uses the first {extra['opportunity']} days. "
        "Capped also limits views to one per second under both rules. Values are First minus Ranked changes "
        "in the buyer contrast in percentage points. Min high is the smallest high-exposure count for Long "
        "or Equal under either assignment, across all horizons, cohorts and paths.")
    diagnostic = f"절대 차이 감소 {reduced}/{len(primary)}개 · 재표본 범위 전체가 음수인 자료 {resolved}개 · 기존 기간 재사용 {len(same_dates)}개"
    abstract = " ".join(f"In {name}, the paired contrast changed from {number(a,7)} to {number(b,7)} percentage points."
                        for name,a,b in scores)
    return dict(tables=[main,
        table("Separating the population restriction from the change in selection time",
              ["Source","All n","All D","Sample","Time","Cap"],change,
              "Starting at All D, add Sample for the restriction to eligible codes, Time for equal opportunity "
              "and Cap for collapsing duplicate view seconds. All changes are in percentage points. "
              "The path is descriptive and depends on the order."),
        table("Conditional paired resampling of the time restriction",
              ["Source","Quantity","Estimate","Defined","Lower","Upper"],intervals,
              f"Difference is Equal minus Long. Magnitude subtracts the absolute Long contrast from the absolute "
              f"Equal contrast. Limits are conditional empirical percentiles from {extra['draws']} draws, in "
              "percentage points. Undefined draws are excluded. The absolute change is nonsmooth near zero.")],
        figure=chart(1,main,[(r[0],i) for i,r in enumerate(primary) if "NA" not in r[2:4]],
                     [("Full opportunity",2),("Equal opportunity",3)],"First minus Ranked (percentage points)",
                     "Opportunity changes within fixed sets of eligible codes. Nearly coincident points are distinguished by Table 1. A positive value indicates a larger contrast for First."),
        supplement=[table("Flow, qualifying gaps and selected key changes",
              ["Source","Valid","Lookback","Prior","Common","All","Eligible","Gap R","Gap F","Gap E","Keys","Keys L","Keys E"],flow,
              "Lookback in days. Prior exclusions precede Common. Gap R and Gap F count qualifying returns among all accepted codes under Ranked and First. Gap E is the eligible equal-time comparison. Keys compare Ranked and First on all, eligible and equal-time sets."),
            table("Contrasts and stability in each population",
              ["Source","Choice","n","Moved","Min high","Ranked","First","D","Supported"],all_rows,
              "Eligible and Equal share their risk set. Moved counts changes of cohort."),
            table("Single deletion changes",["Source","Choice","Low","High","Undefined","Changed","Opposite","Stable"],support,
              "Limits and counts refer to D. Stable requires nonzero signs for both constituent contrasts and D after every deletion."),
            table("Decomposing D on all codes",["Source","Key first","Group last","Key last","Group first","Avg key","Avg group","Stable D"],bridge,
              "Average contributions give each path half weight. Stable D uses only IDs whose cohort did not change."),
            table("Paired bootstrap with candidate time changed",["Source","Quantity","Point","Defined","Low","High"],uncertainty,
              "Eligible denotes unrestricted selection time among the eligible. Magnitude is the difference of absolute contrasts.")],
        methods=[f"We added a same-unit comparison in {other['name']} using UTC boundaries "
                 f"{', '.join(other['boundaries'])} with {other['days'][0]} and {other['days'][1]} days of "
                 f"follow-up. We read {other['rows']} events. Of {other['eligible']} codes with valid keys at "
                 f"entry, {other['prior']} had appeared in the preceding {other['prior_days']} days. Among "
                 f"the rest, {other['common']} shared literal codes with either primary sample and were excluded. "
                 +reuse,
                 f"For the {extra['threshold']}-view and {extra['gap']}-day comparison, we retained codes with "
                 f"at least {extra['opportunity']} full days left in the cohort of their first eligible key. "
                 "Within this fixed set we compared Ranked over both entry periods with Ranked restricted "
                 "to that initial span, starting at the first key timestamp. Both used the same hash and First "
                 "control. A chosen key still receives its entire observation window from its own start. "
                 "Only the restricted assignment necessarily keeps the initial cohort. As a measurement check "
                 "we capped all views per ID and chosen key at one per UTC second. Every event still resets inactivity.",
                 "We also changed cohort before key, averaged both decomposition orders and examined codes whose "
                 "cohort never changed. On the restricted sample we resampled whole joint profiles with replacement, "
                 f"using NumPy {np.__version__} default_rng with seed {extra['seed']} reset by source. Multinomial "
                 "counts preserve the three assignments within each draw. We used the nearest ranks to 0.025 and "
                 "0.975, each multiplied by the defined draw count less one on a zero-based scale, rounding ties to even. "
                 "These ranges assume exchangeable codes. They do not quantify uncertainty about logging or coding.",
                 "The providers distribute the public events separately. The catalogue alone does not establish "
                 "redistribution permission. The local supplement includes rare joint profiles. Disclosure risk, "
                 "ethics review and access terms must be assessed before any release."],
        results=[f"The additional panel retained {other['units']} codes. Returns after the qualifying gap "
                 f"occurred for {other['gaps'][0]} ranked keys and {other['gaps'][1]} first keys. "
                 f"The absolute contrast shrank on unrounded values in {reduced} of {len(primary)} panels. "
                 f"In {resolved} the full empirical percentile range for that change was below zero. "
                 "S1 File reports both decomposition paths, the stable-cohort analysis, alternative ranks, "
                 "single deletions and the separate pooled diagnostic."],
        criterion_met=passed,abstract=abstract,diagnostic=diagnostic,audit=[diagnostic],
        checks=["Matched the four original outcome states for each paired rule and reconstructed changes using direct proportions."])

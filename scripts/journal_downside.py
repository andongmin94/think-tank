"""Quantify failures hidden by average retention gains, including strictly dominated decisions."""
from collections import Counter

from journal_challenge import chart
from journal_compare import direction
from journal_robustness import paired
from journal_tradeoffs import POLICIES, contrast, metrics, mean
from journal_values import number, require, table


def deltas(r,j):
    return [x-y for x,y in zip(r["values"][0],r["values"][j],strict=True)]


def both(r,j=1):
    return all(direction(x)<0 for x in deltas(r,j)[1:3])


def profile(rows,material,j=1):
    q = paired([r["values"][j][0] for r in rows],[r["values"][0][0] for r in rows],loss=material)
    return [q["n"], f"{q['wins']}/{q['ties']}/{q['losses']}",q["large"],
            sum(both(r,j) for r in rows),number(q["worst"],5)]


def report(cfg,extra,obs,previous):
    new = obs["challenge"]
    scores = ["Linear","Gaussian",*extra["scorers"]]
    units = {(r["panel"],r["name"],r["split"],r["interval"]):r["test"][0][2:] for r in obs["rows"]}
    expected = {(*u,s) for u in units for s in scores}
    rows = []
    for r in [*obs["rows"],*new["rows"]]:
        key = r["panel"],r["name"],r["split"],r["interval"],r["scorer"]
        require(key in expected and all(c[2:]==units[key[:-1]] for c in r["test"])
                and len(r["test"])==len(r["validation"])==len(r["loss"])==len(POLICIES),
                "Missing or unpaired score family")
        expected.remove(key)
        values = [metrics(r,cfg["ranges"][r["interval"]],i) for i in range(len(POLICIES))]
        rows.append(dict(r,values=values))
    require(not expected, "Incomplete comparison")
    performance,summary,details,attained,policies = [],[],[],[],[]
    material = extra["material"]
    passed = True
    for i in range(len(cfg["ranges"])):
        subset = [r for r in rows if r["interval"]==i]
        for s in scores:
            across = [r for r in subset if r["scorer"]==s]
            for panel,label in enumerate(("Initial","Added")):
                selected = [r for r in across if r["panel"]==panel]
                for j in range(1,len(POLICIES)):
                    policies.append([i+1,label,s,POLICIES[j],*[number(contrast(selected,j,f),6) for f in (0,1,2,4)]])
                for j,rule in enumerate(POLICIES):
                    attained.append([i+1,label,s,rule,*[number(mean(selected,j,f),6) for f in (0,1,2,4)]])
                for name in sorted({r["name"] for r in selected}):
                    cells = [r for r in selected if r["name"]==name]
                    details.append([i+1,name,s,number(contrast(cells),6),*profile(cells,material)])
            if i == 0:
                deltas_by_panel = [contrast([r for r in across if r["panel"]==p]) for p in (0,1)]
                if s in extra["scorers"]:
                    passed &= min(deltas_by_panel)>1e-10
                performance.append([s,*[number(x,5) for x in deltas_by_panel],*profile(across,material)[1:]])
        for j in range(1,len(POLICIES)):
            for label,scorers in (("Original",scores[:2]),("Fitted",scores[2:])):
                line = [r for r in subset if r["scorer"] in scorers]
                summary.append([i+1,label,POLICIES[j],*profile(line,material,j)])
    primary = [r for r in rows if r["interval"]==0]
    first = [r for r in primary if r["scorer"] in scores[:2]]
    added = [r for r in primary if r["scorer"] in scores[2:]]
    failures = [r for r in primary if both(r)]
    cases,examples = [],[]
    for r in sorted(failures,key=lambda row:deltas(row,1)[0]):
        a,b = r["test"][:2]
        v,w = r["validation"][:2]
        def counts(p):
            return f"{p[0]}/{p[1]}"
        cases.append([r["name"],r["scorer"],r["split"],counts(v),counts(w),counts(a),counts(b),
                      number(deltas(r,1)[0],5)])
    strata = []
    for label,group in (("Original",first),("Fitted",added)):
        for small in (True,False):
            sub = [r for r in group if (min(r["validation"][0][2:])<50)==small]
            if sub:
                strata.append([label,"Under 50" if small else "At least 50",*profile(sub,material)])
    counter = Counter((r["test"][0][1]==r["test"][1][1],r["test"][0][0]<r["test"][1][0]) for r in failures)
    equal_fp = [r for r in failures if r["test"][0][1]==r["test"][1][1]]
    if equal_fp:
        r = min(equal_fp,key=lambda row:deltas(row,1)[0])
        a,b = r["test"][:2]
        v,w = r["validation"][:2]
        examples.append(f"Of {len(failures)} simultaneous losses, {counter[True,True]} had fewer true positives "
            f"at identical false positive counts. The largest retention loss in this subset occurred on "
            f"{r['name']} with {r['scorer']} scores, split {r['split']}. On validation, Relative and Midpoint "
            f"produced {v[0]} and {w[0]} true positives and {v[1]} and {w[1]} false positives. On test the two "
            f"cutoffs detected {a[0]} and {b[0]} of {a[2]} positives and both flagged {a[1]} of {a[3]} negatives.")
    main = table("Relative versus Midpoint at the reference prevalence interval",
        ["Score","Initial","Added","W/T/L","Large","Both","Worst"],performance,
        f"Initial and Added are changes in minimum retention on a zero to one scale with equal data set weight. "
        f"Counts pool the splits of both panels within a score family. W/T/L lists wins, ties and losses. "
        f"Large counts losses above {material} in retention. Both counts strict declines in F1 at both endpoints. "
        "Worst gives the magnitude of the largest retention loss.")
    outcomes = [profile(rr,material) for rr in (first,added)]
    diagnostic = f"원래 점수의 양 끝 동시 악화 {outcomes[0][3]}/{len(first)}건 · 추가 점수 {outcomes[1][3]}/{len(added)}건"
    supporting = [table("All score and data set comparisons with Midpoint",
              ["Range","Task","Score","Gain","n","W/T/L","Large","Both","Worst"],details,
              "Gain is the mean change in retention over the reported splits."),
            table("Absolute and relative performance within scorer",
              ["Range","Panel","Score","Rule","Retention","Low","High","Loss"],attained,
              "Low and High are F1 at the two endpoints. Loss is maximum additive regret across the interval."),
            table("Differences from the three decision rules",
              ["Range","Panel","Score","Base","Gain","Low","High","Loss"],policies,
              "Relative minus Base. A positive last column indicates higher maximum additive regret.")]
    if cases:
        supporting.append(table("Decisions with lower test F1 at both endpoints",
            ["Task","Score","Split","Val R","Val M","Test R","Test M","Change"],cases,
            "Cells give true and false positives for Relative and Midpoint. Change is the difference in retention."))
    low,high = cfg["ranges"][0]
    return dict(tables=[main,
            table("Loss frequencies for each objective and prevalence range",
              ["Range","Scores","Base","n","W/T/L","Large","Both","Worst"],summary,
              "Original pools Linear and Gaussian. Fitted pools Logistic and Forest. Each comparison is Relative versus Base. "
              "The same test samples recur across rules, score families and ranges."),
            table("Exploratory stratification by validation class support",
              ["Scores","Smaller class","n","W/T/L","Large","Both","Worst"],strata,
              "The smaller class count is measured in validation. Rows refer to Relative versus Midpoint in the reference interval. "
              "The descriptive split at 50 cases was chosen after inspecting the benchmarks.")],
        figure=chart(1,main,[(r[0],i) for i,r in enumerate(performance)],[("Initial",1),("Added",2)],
                     "Mean change in minimum retention","Averages can conceal individual losses. Points show the within-panel mean difference between Relative and Midpoint in Table 1."),
        supplement=supporting,
        methods=[f"We refitted two additional scores using scikit-learn {new['sklearn']}. Logistic used training "
                 f"means and population standard deviations with unit scale on constant columns, an intercept, "
                 f"L2 regularization with alpha {extra['alpha']}, L-BFGS and a limit of {extra['limit']} iterations. "
                 f"Forest used {extra['trees']} bootstrap trees, square-root feature sampling, minimum leaf size "
                 f"{extra['leaf']} and random state {extra['seed']} for each fit. Other settings used library defaults. "
                 "Both produced positive-class probabilities without calibration or tuning. We enumerated validation "
                 "choices before evaluating any test outcome for that fit.",
                 "We counted comparisons on the same data set, split and score. A simultaneous loss requires a "
                 "strictly smaller test F1 at each endpoint, which implies a smaller minimum retained fraction. "
                 "Differences within 1e-10 count as ties. The paired frequencies are descriptive. They weight each "
                 "decision equally, so a three-block data set contributes fewer decisions than a ten-split one."],
        results=[*examples,"The sample sizes, all four objectives, separate task contrasts, and the validation and test "
                 "counts for every simultaneous loss are in S1 File. The validation support split is exploratory."],
        criterion_met=passed,diagnostic=diagnostic,audit=[diagnostic],
        checks=[f"Matched {len(rows)} split, range and scorer combinations before evaluating losses."],
        abstract=f"For prevalence from {low} to {high}, mean changes in minimum F1 retention on the added data "
                 f"sets were {performance[2][2]} for logistic regression and {performance[3][2]} for random forests "
                 f"against the odds midpoint. In {len(first)} comparisons with the original scores, the win, tie "
                 f"and loss counts were {outcomes[0][1]}. F1 fell at both endpoints in {outcomes[0][3]} of these "
                 f"comparisons and {outcomes[1][3]} of {len(added)} with the extra scores.")

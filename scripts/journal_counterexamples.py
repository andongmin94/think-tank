"""Reconstruct extreme decisions and test the influence of individual panels and task weights."""
from collections import defaultdict

from journal_compare import omitted
from journal_downside import both,deltas
from journal_robustness import paired
from journal_tradeoffs import POLICIES,contrast,metrics,score
from journal_values import number,require,table


def report(plan,previous,obs,spec):
    cfg = plan["config"]
    data = [*obs["rows"],*obs["challenge"]["rows"]]
    rows = [dict(r,values=[metrics(r,cfg["ranges"][r["interval"]],j) for j in range(2)]) for r in data]
    worst = min(rows,key=lambda r:deltas(r,1)[0])
    v = worst["validation"]
    t = worst["test"]
    limits = cfg["ranges"][worst["interval"]]
    odds = [1/p-1 for p in limits]
    extreme,impact,coverage = [],[],[]
    for j,rule in enumerate(POLICIES[:2]):
        relative,low,high = worst["values"][j][:3]
        extreme.append([rule,*v[j][:2],*t[j][:2],number(low,6),number(high,6),number(relative,6)])
        pos,fp,total,n = t[j]
        if fp<n:
            alt = [pos,fp+1,total,n]
            impact.append([rule,fp+1,*[number(score(alt,x),6) for x in odds]])
    opt = [score(c,q) for c,q in zip(worst["oracle"],odds,strict=True)]
    by_name = defaultdict(list)
    for row in rows:
        if not row["interval"]:
            by_name[(row["panel"],row["scorer"])].append(row)
    deletes = []
    for (panel,name),group in sorted(by_name.items()):
        effects = omitted(group,"name",contrast)
        weights = [sum(r["test"][0][2:]) for r in group]
        info = paired([r["values"][1][0] for r in group],[r["values"][0][0] for r in group],
                      weights=weights,groups=[r["name"] for r in group])
        require(abs(info["balanced"]-contrast(group))<1e-10,"The macro effect changed")
        if name in plan["challenge"]["scorers"]:
            coverage.append([("Initial","Added")[panel],name,*[number(info[q],6) for q in
                             ("balanced","mean","weighted","lo","hi")]])
        deletes.extend([[("Initial","Added")[panel],name,key,number(value,7)] for key,value in effects.items()])
    detail = ""
    if len(impact)==2:
        detail = (f" Holding true positives and class totals fixed, one more false positive would change "
                  f"low-end F1 to {impact[0][2]} and {impact[1][2]}, respectively. This is a perturbation of "
                  "the two confusion tables. It is not a reoptimized reference or an observed error.")
    return dict(
        methods=["We located the largest held-out retention loss against Midpoint across both intervals, "
            "all scores and all splits. We also repeated the reference comparison giving equal weight to "
            "split decisions, then weight proportional to test size, and finally removing each entire task "
            "with equal weight on the remainder. Test-size weights count appearances, including repeated ones. "
            "We chose these diagnostics after inspecting the original results.",
            "In S1 File, observations.rows gives original decisions and observations.challenge.rows gives "
            "the additional scores. Panel and interval start at zero. Test endpoint optima are stored in "
            "oracle in prevalence order. These counts suffice to reconstruct the empirical retention contrasts. "
            "The source files are needed to refit the scores. Run python S2_Code.zip S1_File.json to check "
            "the recorded tables without raw data. Access to the local code requires permission."],
        tables=[table("Largest observed decline relative to Midpoint",
               ["Rule","V TP","V FP","T TP","T FP","Low","High","Retained"],extreme,
               f"{worst['name']}, {worst['scorer']}, split {worst['split']}, prevalence {limits[0]} to {limits[1]}. "
               f"Validation (V) has {v[0][2]} positives and {v[0][3]} negatives. Test (T) has {t[0][2]} positives "
               f"and {t[0][3]} negatives. Low and High are test F1. The empirical optima are {number(opt[0],6)} and "
               f"{number(opt[1],6)}, respectively."),
            table("How weighting and removal affect the additional scores",
               ["Panel","Score","Task","Split","Size","Low","High"],coverage,
               "Changes in minimum retention over Midpoint at the reference interval. Low and High bound "
               "equal-task averages after removing one data set at a time within panel.")],
        supplement=[table("Each task omitted in turn",["Panel","Score","Omit","Change"],deletes,
                   "The remaining tasks share weight equally.")],
        results=[f"The worst retention difference was {number(deltas(worst,1)[0],5)}. "
                 +("Both endpoint scores fell." if both(worst) else "Loss did not occur at both endpoints.")+detail],
        audit=[f"최대 하락 사례 {worst['name']}에서 오탐 한 건의 영향과 점수별 과제 제외 결과를 대조했습니다."],
        checks=["Cross-checked equal-task means and endpoint retention against test-class totals."])

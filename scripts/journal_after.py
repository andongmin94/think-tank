"""Optional, explicitly exploratory computations on recorded observations after assessment."""
from collections import Counter, defaultdict
from copy import deepcopy
from math import ceil, fsum, sqrt
from statistics import fmean, median

from journal_compare import direction, matched
from journal_values import number, require, table


def include(result, record):
    out = deepcopy(result)
    values = record["values"]
    for field in ("methods","results","tables","supplement","audit","checks"):
        out[field].extend(values.get(field,[]))
    out["additional"] = record["spec"]
    return out


def compute(plan,obs,spec,previous=None):
    if "challenge" in plan:
        from journal_post import report
        return report(plan,previous,obs,spec)
    require({"families","access"}<=set(spec)<={"families","access","third_party_notice","variants"}
            and (("variants" in spec)==(plan["kind"]=="linkage"))
            and isinstance(spec.get("third_party_notice",""),str)
            and isinstance(spec["access"],str)
            and 12<=len(spec["access"])<=1600 and spec["access"].isprintable()
            and isinstance(spec["families"],list), "Specify source access and any task families")
    cfg = plan["config"]
    kind = plan["kind"]
    if kind=="measurements":
        data = budgets(cfg,obs,spec["families"])
    else:
        require(not spec["families"], "Task families only apply to paired selection experiments")
        if kind=="linkage":
            import journal_variants
            data=journal_variants.report(cfg,previous,obs,spec["variants"])
        else:
            data = magnitudes(cfg,obs) if kind=="oscillators" else {}
    data.setdefault("methods",[]).append(spec["access"])
    return data


def magnitudes(cfg,obs):
    import journal_modes as modes
    _,panels = modes.coupled(cfg,obs["rows"])
    main,detail = [],[]
    for idx,rows in enumerate(panels):
        label = f"{cfg['sizes'][idx]} to {cfg['sizes'][idx+1]}"
        for t in cfg["tolerances"]:
            chosen = matched(rows,"modes",["energy","overall","modes","motion"],t)
            for key,indices in chosen.items():
                data = sorted(rows[j]["error"] for j in indices)
                bad = sum(x>t for x in data)
                q = [median(data),data[ceil(len(data)*.9)-1],data[-1]] if data else [None]*3
                detail.append([label,t,key.capitalize(),len(data),bad,*[number(x,7) for x in q]])
                if t==cfg["tolerances"][0]:
                    main.append([label,key.capitalize(),len(data),bad,*[number(x,7) for x in q]])
    return dict(
        methods=["As an exploratory check on error magnitude, we summarized the largest absolute relative pair-length error within each accepted calculation. Across accepted calculations we used the median, the empirical 90th percentile at rank ceiling of 0.9 times the count, and the maximum. These quantities include accurate cases."],
        tables=[table("Magnitude of the largest pair error within accepted calculations",
                      ["Basis","Score","Kept","False","Median","P90","Max"],main,
                      f"At tolerance {cfg['tolerances'][0]}, False counts cases above tolerance. The final three columns give fractional errors among all retained cases. Motion uses length drift. Additional tolerances appear in S1 File.")],
        supplement=[table("All error quantiles",["Basis","Limit","Score","Kept","False","Median","P90","Max"],detail,
                          "Equal acceptance counts within each basis comparison and tolerance.")],
        audit=["오류 빈도와 오차 크기를 분리해 중앙값, 90백분위수, 최대값을 다시 계산했습니다."])


def paired_errors(cfg,row,keys):
    """Regenerate the original common permutations and retain covariance in changes between budgets."""
    import numpy as np
    from journal_budget import seed
    from journal_curve import winners
    matrix = np.asarray(row["scores"],dtype=np.int64).T
    r = len(matrix)
    n = cfg["samples"]
    outer = row["panel"]==2
    rng = np.random.default_rng(seed(cfg,row["task"],"outer" if outer else "published"))
    subsets = rng.permuted(np.tile(np.arange(r),(n,1)),axis=1)
    prefix = matrix[subsets].cumsum(axis=1)
    last = np.full(n,row["curve"][0][0])
    errors = []
    for k in keys:
        mean,_,se = row["curve"][k-1]
        if min(k,r-k)<=3:
            now = np.full(n,mean)
        else:
            selected = prefix[:,k-1,:]
            evaluation = (np.asarray(row["outer"],dtype=float)/row["test"] if outer else
                          (matrix.sum(axis=0)-selected)/((r-k)*row["scale"]))
            now = winners(selected,evaluation)*100
        require(abs(float(now.mean())-mean)<1e-10 and abs(float(now.std(ddof=1))/sqrt(n)-se)<1e-10,
                "The regenerated permutation sample differs")
        errors.append(0. if np.ptp(now-last)<1e-12 else float((now-last).std(ddof=1))/sqrt(n))
        last = now
    return errors


def budgets(cfg,obs,families):
    groups = {}
    names = {x["task"] for x in obs["rows"]}
    for members in families:
        require(isinstance(members,list) and len(members)>=2, "Give each family at least two task names")
        for task in members:
            require(task in names and task not in groups, "Check family membership or duplicate task")
            groups[task] = members[0]
    r = cfg["splits"]
    keys = sorted({k for k in (2,3,5,10,15,r-1) if k<r})
    default,panels,losses,errors,by_family,summary,all_losses = [],[],[],[],[],[],[]
    nperm = cfg["samples"]
    for i,label in enumerate(["Published","Additional","Outer"]):
        rows = [x for x in obs["rows"] if x["panel"]==i]
        n = len(rows)
        p = cfg["matrices"]
        candidates = cfg["policies"] if i==2 else [s["label"] for s in p["scores"]]
        by_task = defaultdict(list)
        for row in rows:
            by_task[groups.get(row["task"],row["task"])].append(row["curve"][-1][0]-row["curve"][0][0])
        require(len(by_task)>1,"Need distinct families in every group")
        omitted = []
        for family,values in sorted(by_task.items()):
            drop = fmean(x for name,items in by_task.items() if name!=family for x in items)
            omitted.append(drop)
            by_family.append([label,family,len(values),number(fmean(values)),number(drop)])
        panels.append([label,len(by_task),sum(len(g)>1 for g in by_task.values()),
                       number(fmean(fmean(g) for g in by_task.values())),number(min(omitted)),number(max(omitted))])
        def gain(j,x):
            return 100*(x["outer"][j]/x["test"] if x["panel"]==2 else fmean(x["scores"][j])/x["scale"])
        budgets = [1,*keys]
        accuracy = {k:fmean(x["curve"][k-1][0] for x in rows) for k in budgets}
        fixed = {}
        for j,model in enumerate(candidates):
            avg = fmean(gain(j,x) for x in rows)
            fixed[model] = avg
            default.append([label,model,number(avg),*[number(accuracy[k]-avg) for k in budgets]])
        leader = max(fixed,key=fixed.get)
        best = candidates.index(leader)
        named = cfg["fixed"] if i==2 else p["fixed"]
        require(all(abs(gain(candidates.index(named),x)-x["fixed"])<1e-10 for x in rows),
                "Declared default accuracy changed")
        summary.append([label,leader,number(fixed[leader]),number(accuracy[1]-fixed[leader]),
                        number(accuracy[3]-fixed[leader]),number(accuracy[r-1]-fixed[leader])])
        simulations = [paired_errors(cfg,x,keys) for x in rows]
        prev = 1
        for j,k in enumerate(keys):
            se = sqrt(fsum(z[j]**2 for z in simulations))/n
            errors.append([label,prev,k,number(accuracy[k]-accuracy[prev],6),number(se,6),
                           number(se/(len(candidates)*(k-prev)),7)])
            prev = k
        for k in budgets:
            for tag,base in [("One",None),("Fixed",candidates.index(named)),("Best",best)]:
                if tag=="One" and k==1:
                    continue
                delta = [x["curve"][k-1][0]-(x["curve"][0][0] if base is None else gain(base,x)) for x in rows]
                signs = Counter(map(direction,delta))
                harm = [-d for d in delta if direction(d)<0]
                stats = [label,k,tag,f"{signs[1]}/{signs[0]}/{signs[-1]}",number(fmean(delta)),
                         number(median(harm) if harm else None),number(max(harm,default=None))]
                all_losses.append(stats)
                if k==r-1:
                    losses.append(stats)
    return dict(
        methods=[
            "We added exploratory comparisons with every candidate used alone. Fixed denotes the comparator designated in the design, which was recorded after the published panels had been inspected. Best designates the single highest panel mean selected retrospectively, using the first listed candidate for ties. Its evaluation is optimistic. We measured losses as positive magnitudes only on tasks that deteriorated.",
            "We formed proxy families from recurring task names and recognizable variants, without a subject or acquisition crosswalk. S1 File lists all group memberships. Other names remain singletons. We gave each family mean equal weight, then separately omitted one family at a time and weighted the remaining tasks equally. These checks cannot establish independence.",
            f"For simulation error we reproduced the same {nperm} nested permutations in each task. Within a permutation we subtracted the preceding reported budget score, substituting an exact mean at a fully enumerated budget. We divided the sample standard deviation of these differences by the square root of the permutation count. The panel standard error is the root sum of squares of task errors divided by the number of tasks, assuming independent simulation streams. This measures numerical approximation error alone."
        ],
        tables=[
            table("Performance against the retrospectively best fixed choice",
                  ["Panel","Best","Accuracy","One","Three","Many"],summary,
                  "Accuracy is the mean percentage for Best. Subsequent columns give selection minus Best in percentage points. S1 File reports every fixed alternative."),
            table("Gains and downside at the largest budget",
                  ["Panel","Splits","Base","W/T/L","Gain","Median","Worst"],losses,
                  "One uses one split. Fixed and Best are the designated and retrospectively best single candidates. Gain averages over all tasks. Median and Worst measure the magnitude of losses only among deteriorating tasks in percentage points."),
            table("Sensitivity to related task names",["Panel","Groups","Multiple","Equal","Min","Max"],panels,
                  "Multiple counts groups with several tasks. Equal weights the groups equally. Min and Max bound the largest-budget gain over one split after omitting one group. Changes are in percentage points."),
            table("Paired simulation errors for successive selection budgets",
                  ["Panel","From","To","Change","SE","SE per fit"],errors,
                  "SE is the paired Monte Carlo standard error in percentage points. SE per fit divides this error by the additional logical fits. Zero means both budgets were enumerated or the simulated change was constant.")],
        supplement=[
            table("All candidates used without selection",["Panel","Fixed","Accuracy",*map(str,[1,*keys])],default,
                  "The numbered columns are selection accuracy minus the named fixed accuracy in percentage points."),
            table("Task losses at every reported budget",["Panel","k","Base","W/T/L","Gain","Median","Worst"],all_losses,
                  "Loss magnitudes are conditional on a negative change beyond 1e-10."),
            table("Family deletion",["Panel","Family","Tasks","Gain","After omission"],by_family,
                  "The first listed task labels each proxy family. Unlisted tasks are singletons.")],
        audit=["고정 후보 전체, 과제군 제외, 손실 크기와 공통 순열의 예산별 계산 오차를 대조했습니다."],
        checks=["Regenerated the same simulations, verified their marginal errors and used paired changes."])

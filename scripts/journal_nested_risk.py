"""Exact nested selection risk, including independent random choices among tied candidates."""
from collections import defaultdict
from itertools import combinations
from math import comb, floor, lcm
from statistics import fmean

import numpy as np

from journal_repeated_cost import probabilities
from journal_robustness import paired
from journal_values import number, require, table


def votes(scores,scale):
    tied = scores==scores.max(1,keepdims=True)
    return (tied*(scale//tied.sum(1,keepdims=True))).astype(np.int32)


def joint(scores,index,scale):
    """For each small subset sum the winner mass over every omission outside that subset."""
    x = np.asarray(scores,dtype=np.int32).T
    large = votes(x.sum(0)-x,scale)
    # Accumulate in integer units. Each eligible ordered subset/omission pair has the same weight.
    score = x[index[0]].copy()
    excluded = large[index[0]].copy()
    for column in index[1:]:
        score += x[column]
        excluded += large[column]
    small = votes(score,scale)
    result = (large.sum(0)-excluded).T @ small
    require(np.array_equal(result.sum(1),large.sum(0)*scale*comb(len(x)-1,len(index))),
            "Marginal probabilities changed under nested pairing")
    return result.tolist()


def experiments(plan,obs,settings):
    cfg, extra = plan["config"],plan["challenge"]
    m,k,s = len(cfg["policies"]),cfg["splits"],settings["subset"]
    scale = lcm(*range(1,m+1))
    require(set(settings)=={"analysis","subset"} and type(s) is int and 1<s<k-1 and s in extra["budgets"]
            and comb(k,s)<=200000 and comb(k,s)*(k-s)*scale**2<2**63,
            "Choose a feasible exact intermediate budget from the registered curve")
    index = np.array(list(combinations(range(k),s)),dtype=np.int32).T.copy()
    matrices = {r["task"]:r["scores"] for r in obs["challenge"]["rows"]}
    return [dict(task=r["task"],mass=[joint(x,index,scale) for x in [r["scores"],*matrices[r["task"]]]])
            for r in obs["rows"] if r["panel"]==2]


def decisions(plan,obs,spec):
    """Separate Monte Carlo error from exact contrasts and locate influential tasks."""
    from math import sqrt
    from journal_robustness import influence
    cfg,extra = plan["config"],plan["challenge"]
    tasks = [r for r in obs["rows"] if r["panel"]==2]
    s = spec["settings"]["subset"]
    fixed = cfg["policies"].index(cfg["fixed"])
    weights = [r["test"] for r in tasks]
    names = [r["task"] for r in tasks]
    families = {t:f[0] for f in extra["families"] for t in f}
    effects, exact = [],[]
    for r,g in zip(tasks,spec["risks"],strict=True):
        require(r["task"]==g["task"],"Check the order of tasks in the decision audit")
        outer = r["outer"]
        changes = []
        for i,matrix in enumerate(g["mass"]):
            den = sum(map(sum,matrix))
            correct = sum(v*sum(a) for v,a in zip(outer,matrix,strict=True))/den
            changes.append(100*(correct-outer[fixed])/r["test"])
            if i==0:
                first = sum(v*sum(a) for v,a in zip(outer,zip(*matrix,strict=True),strict=True))/den
                exact.append(100*first/r["test"]-r["curve"][0][0])
                require(abs(100*correct/r["test"]-r["curve"][-1][0])<1e-8,"Inconsistent full-budget winner mass")
        stop = 1+extra["explored"]
        effects.append([changes[0],fmean(changes[1:stop]),fmean(changes[stop:])])
    rows = []
    for block,values in zip(("Original","Explored","Further"),zip(*effects,strict=True),strict=True):
        for label,w,keys in (("Case",weights,names),("Task",[1]*len(tasks),[families.get(n,n) for n in names])):
            total,den,leave = influence(values,w,keys)
            lo,hi = min(leave,key=leave.get),max(leave,key=leave.get)
            rows.append([block,label,den,number(total/den,7),lo,number(leave[lo],7),hi,number(leave[hi],7)])
    one = fmean(r["curve"][-1][0]-r["curve"][0][0] for r in tasks)
    sim = fmean(r["curve"][s-1][0]-r["curve"][0][0] for r in tasks)
    error = sqrt(sum(r["curve"][s-1][2]**2 for r in tasks))/len(tasks)
    return [
        table("Concentration of the contrast against the fixed rule",
              ["Block","Weight","Units","Full","Omit low","Low","Omit high","High"], rows,
              "Changes in percentage points. Omit one task under case weights or one whole proxy family under "
              "equal task weights. Low and High are extrema after reweighting the remaining units."),
        table("Exact versus simulated intermediate return",
              ["Subset","Exact","Sim","SE","Gap","Remaining","Recovered"],
              [[s,*[number(v,8) for v in (fmean(exact),sim,error,fmean(exact)-sim,one-fmean(exact))],
                number(100*fmean(exact)/one,6) if abs(one)>1e-10 else "NA"]],
              "Original task means in percentage points over one split. SE measures simulation only. Gap is exact "
              "minus simulated. Remaining is the largest budget minus the exact intermediate return. Recovered "
              "is the percentage of the largest gain already achieved.")]


def report(plan,previous,obs,spec):
    cfg,extra = plan["config"],plan["challenge"]
    tasks = [r for r in obs["rows"] if r["panel"]==2]
    stored = spec["risks"]
    policies = cfg["policies"]
    fixed = policies.index(cfg["fixed"])
    s,k = spec["settings"]["subset"],cfg["splits"]
    scale = lcm(*range(1,len(policies)+1))
    denominator = comb(k,s)*(k-s)*scale**2
    limit = extra["material"]
    seeds = [cfg["seed"],*extra["seeds"]]
    groups = {task:group[0] for group in extra["families"] for task in group}
    families = [groups.get(t["task"],t["task"]) for t in tasks]
    weights = [r["test"] for r in tasks]
    fresh = {r["task"]:r["scores"] for r in obs["challenge"]["rows"]}
    def summary(values):
        return paired([0]*len(tasks),values,groups=families,weights=weights)
    estimates,detail = [],[]
    for r,rec in zip(tasks,stored,strict=True):
        name,outer,n = r["task"],r["outer"],r["test"]
        require(name==rec["task"] and len(seeds)==len(rec["mass"]), "Mismatched task in joint risk")
        deltas = np.subtract.outer(outer,outer)
        outcomes = []
        for i,(x,matrix) in enumerate(zip([r["scores"],*fresh[name]],rec["mass"],strict=True)):
            counts = np.asarray(matrix)
            x = np.asarray(x)
            require(counts.shape==deltas.shape and np.all(counts>=0) and counts.sum()==denominator
                    and np.array_equal(counts.sum(1),votes(x.sum(1)-x.T,scale).sum(0)*scale*comb(k-1,s)),
                    "Invalid joint selection counts")
            mass = counts/denominator
            a,b = probabilities(x,outer,n,fixed,limit)
            nested = [100*(mass*deltas).sum()/n,100*mass[deltas<0].sum(),
                      100*mass[-100*deltas>n*limit].sum()]
            outcomes.append([a,nested,b])
            if not i:
                detail.append([name,n,floor(limit*n/100)+1,b[0],outer,
                               (mass.sum(1)*100).tolist(),nested[0]])
        estimates.append(outcomes)
    scores = np.asarray(estimates)
    pieces = [("Original",0,1),("Explored",1,1+extra["explored"]),("Further",1+extra["explored"],len(seeds))]
    display,distribution,omissions,seed_impact,leave,summary_rows = [],[],[],[],[],[]
    for block,start,end in pieces:
        for comparison,tag in enumerate(("One",str(s),cfg["fixed"])):
            values = scores[:,start:end,comparison,:].mean(1)
            changes = [summary(v.tolist()) for v in values.T]
            for key,source in (("mean","Task"),("balanced","Family"),("weighted","Case")):
                line = [block,tag,source,*[number(q[key],5) for q in changes]]
                distribution.append(line)
                if comparison==1:
                    display.append(line)
                if comparison==2:
                    summary_rows.append(line)
            if comparison==1:
                continue
            by_group = defaultdict(list)
            for f,v in zip(families,values[:,0],strict=True):
                by_group[f].append(float(v))
            for family in sorted(by_group):
                rest = [fmean(v) for f,v in by_group.items() if f!=family]
                task_average = fmean(v for f,u in by_group.items() if f!=family for v in u)
                omissions.append([block,tag,family,number(task_average,6),number(fmean(rest),6)])
            if comparison==2 and end-start>1:
                for i in range(start,end):
                    remaining = scores[:,[j for j in range(start,end) if j!=i],comparison,0].mean(1)
                    value = summary(remaining.tolist())
                    seed_impact.append([block,seeds[i],number(value["mean"],6),number(value["balanced"],6)])
    for label,base in [("Original","One"),("Original",cfg["fixed"]),("Explored",cfg["fixed"]),("Further",cfg["fixed"])]:
        sub = [r for r in omissions if r[:2]==[label,base]]
        for j,name in ((3,"Task"),(4,"Family")):
            lo,hi = min(sub,key=lambda x:float(x[j])),max(sub,key=lambda x:float(x[j]))
            leave.append([label,base,name,lo[2],lo[j],hi[2],hi[j]])
    loss = min(detail,key=lambda r:r[3])
    worst = [[p,c,number(q,5)] for p,c,q in zip(policies,loss[4],loss[5],strict=True)]
    original = summary(scores[:,0,1,0].tolist())
    low = min((q for q in seed_impact if q[0]=="Further"),key=lambda x:float(x[-1]))
    return dict(
        methods=[f"After the initial analysis we completed the planned single-choice comparison with {s} splits "
            f"by enumerating all {comb(k,s)} subsets of {k}. For each we omitted one of the remaining {k-s} "
            f"splits uniformly to form its containing set of {k-1}. At both budgets, tied candidates were drawn "
            "independently and uniformly. We summed the resulting joint probabilities for each outer accuracy "
            "difference. This enumeration has no Monte Carlo error. It replaces the earlier simulated intermediate "
            "mean only for the paired comparison. The same procedure for one split and the fixed alternative "
            "gives the other loss probabilities.",
            "For each task we averaged equally across the seeds in a block, then averaged tasks equally, by "
            "retained test size or by equally weighted means within and across proxy families. After dropping "
            "a family we separately reweighted all remaining tasks equally and all remaining families equally. "
            "Seed omission keeps every task. These omissions measure sensitivity to fixed choices.",
            f"In S1 File, observations.rows with panel 2 give validation counts in scores, outer correct counts in "
            f"outer and the test denominator in test. observations.challenge.rows gives additional score matrices "
            f"in protocol.challenge.seeds order. The families list there defines the grouping. additional.risks "
            f"stores joint selection counts by task, original seed first. Divide the matrix by {denominator}. Rows "
            f"are {k-1}-split choices, columns are {s}-split choices in policy order. To verify the estimates locally "
            "run python S2_Code.zip S1_File.json with both files in the working directory. The numerical records "
            "can also be used without S2 under applicable access terms. Public repository and archive labels do "
            "not establish consent for every sensor series or permission to release new derived records."],
        tables=[table("Exact nested comparison with the intermediate budget",
               ["Block","Base","Weight","Change","Loss","Large"],display,
               f"Change is accuracy at {k-1} splits minus accuracy at {s} splits in points. Loss and Large are "
               f"percent probabilities of a lower realized accuracy and a drop exceeding {limit} points."),
               table("Downside relative to the fixed classifier under three weightings",
               ["Block","Base","Weight","Change","Loss","Large"],summary_rows,
               f"Change is the mean difference from {cfg['fixed']} in points. Percentages for Loss and Large "
               "include all outcomes in the denominator.")],
        supplement=[table("All nested risks",["Block","Base","Weight","Change","Loss","Large"],distribution,
                    "Mean accuracy difference in points and unconditional loss percentages."),
                    table("Largest expected loss relative to the fixed rule",["Candidate","Correct","Chance"],worst,
                    f"{loss[0]}, original seed. Chance is the percentage of selections at the largest budget."),
                    table("Deletion extremes",["Block","Base","Mean","Removed low","Low","Removed high","High"],leave,
                    "First member denotes the deleted family. Means weight remaining tasks or families equally."),
                    table("Block means omitting each seed",["Block","Seed","Task","Family"],seed_impact,
                    "Expected accuracy change against the fixed classifier in percentage points."),
                    table("Task-specific loss resolution",["Task","Test","Excess errors","Change"],[
                        [r[0],r[1],r[2],number(r[3],6)] for r in detail],
                        "Excess errors is the minimum number of additional mistakes to lose more than the large-loss threshold. Change is expected against the fixed rule.")],
        results=[f"The exact task mean difference between {k-1} and {s} splits was {number(original['mean'],6)} "
                 f"points on the original partitions. The largest original task loss in expectation against "
                 f"{cfg['fixed']} was {number(-loss[3],5)} points on {loss[0]} ({loss[1]} retained tests). "
                 f"It takes {loss[2]} additional wrong predictions there to lose more than {limit} points. "
                 f"Removing seed {low[1]} from the further block gave the lowest remaining family mean against "
                 f"{cfg['fixed']}, {low[3]} points. Candidate counts, probabilities, both deletion ranges and "
                 "per-task loss thresholds appear in S1 File."],
        checks=["Exact enumeration recovered the marginal distribution at the largest budget for every task and seed."],
        audit=[f"각 과제와 분할 묶음에서 {comb(k,s)}개 조합을 열거해 {s}회 대비 {k-1}회의 단일 선택 손실을 검산했습니다."])

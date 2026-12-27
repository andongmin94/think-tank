"""Separate the incremental return to repeated selection from the return over a fixed rule."""
from statistics import fmean

import numpy as np

from journal_challenge import chart
from journal_robustness import paired
from journal_values import number, require, table


def probabilities(matrix, outer, count, fixed, material):
    """Pair one split with a containing all-but-one set. Average independently randomized ties."""
    x = np.asarray(matrix,dtype=np.int64).T
    many = x.sum(0)-x
    def choices(scores):
        selected = scores == scores.max(1,keepdims=True)
        return selected/selected.sum(1,keepdims=True)
    a,b = choices(x),choices(many)
    differences = np.subtract.outer(outer,outer)
    joint = b.T @ (a.sum(0)-a)/(len(x)*(len(x)-1))
    base = np.zeros(len(outer))
    base[fixed] = 1
    single = np.outer(b.mean(0),base)
    def profile(mass):
        require(abs(mass.sum()-1)<1e-10,"Invalid tie weights")
        return [float((mass*differences).sum()*100/count),
                float(100*mass[differences < 0].sum()),
                float(100*mass[-100*differences > material*count].sum())]
    return profile(joint),profile(single)


def report(cfg,extra,obs,previous):
    tasks = [r for r in obs["rows"] if r["panel"]==2]
    fresh = {r["task"]:r["scores"] for r in obs["challenge"]["rows"]}
    require(set(fresh)=={r["task"] for r in tasks} and len(tasks)==len(obs["challenge"]["rows"]),
            "Inconsistent panels")
    families = {s:i for i,group in enumerate(extra["families"]) for s in group}
    keys = [families.get(r["task"],r["task"]) for r in tasks]
    weights = [r["test"] for r in tasks]
    fixed = cfg["policies"].index(cfg["fixed"])
    n, k, loss = len(tasks),cfg["splits"]-1,extra["material"]
    def summary(changes):
        return paired([0]*n,changes,groups=keys,weights=weights,loss=loss)
    rows,detail = [],[]
    for budget in extra["budgets"]:
        scores = [r["curve"][budget-1][0] for r in tasks]
        gains = [x-r["curve"][0][0] for x,r in zip(scores,tasks,strict=True)]
        g = summary(gains)
        f = summary([x-r["fixed"] for x,r in zip(scores,tasks,strict=True)])
        rows.append([budget,budget*len(cfg["policies"]),number(g["mean"]),number(g["weighted"]),
                     number(g["balanced"]),number(f["mean"]),number(f["balanced"])])
        for name,q in (("One",g),("Fixed",f)):
            detail.append([budget,name,f"{q['wins']}/{q['ties']}/{q['losses']}",number(q["weighted"]),
                           number(q["lo"]),number(q["hi"]),number(q["worst"])])
    seeds = [cfg["seed"],*extra["seeds"]]
    scores = []
    for r in tasks:
        require(len(fresh[r["task"]])==len(seeds)-1, "Missing seed block")
        vectors = []
        for i,x in enumerate([r["scores"],*fresh[r["task"]]]):
            require(len(x)==len(r["outer"]) and all(len(row)==k+1 and all(type(a) is int and 0<=a<=r["scale"]
                    for a in row) for row in x), "Invalid additional validation score")
            data = probabilities(x,r["outer"],r["test"],fixed,loss)
            if not i:
                for j,base in enumerate((r["curve"][0][0],r["fixed"])):
                    require(abs(data[j][0]-(r["curve"][-1][0]-base))<1e-9, "One-run expectation differs")
            vectors.append(data)
        scores.append(vectors)
    measures,seed_table = [],[]
    for i,seed in enumerate(seeds):
        g,f = [summary([v[i][j][0] for v in scores]) for j in (0,1)]
        measures.append([g,f])
        seed_table.append([seed,*[number(q[x],6) for q in (g,f) for x in ("mean","weighted","balanced")]])
    groups = [("Original",[0]),("Explored",list(range(1,1+extra["explored"]))),
              ("Further",list(range(1+extra["explored"],len(seeds))))]
    blocks,risks = [],[]
    for name,indices in groups:
        for j,base in enumerate(("One",cfg["fixed"])):
            data = [measures[i][j] for i in indices]
            blocks.append([name,base,len(indices),*[number(fmean(r[x] for r in data),5)
                          for x in ("mean","weighted","balanced")],sum(r["balanced"]< -1e-10 for r in data)])
            risks.append([name,base,*[number(fmean(v[i][j][a] for v in scores for i in indices),3)
                                      for a in (1,2)],number(min(r["mean"] for r in data),5),
                          number(max(r["mean"] for r in data),5)])
    step = extra["budgets"][2]
    gain,late = [fmean(r["curve"][b-1][0]-r["curve"][0][0] for r in tasks) for b in (step,k)]
    marginal = summary([r["curve"][-1][0]-r["curve"][step-1][0] for r in tasks])
    main = table("Return to selection on the official test partitions",
        ["Splits","Fits","Task","Case","Family","Fixed T","Fixed F"],rows,
        f"Accuracy differences in percentage points. Task, Case and Family compare with one split and give equal "
        f"weight to tasks, retained test cases and proxy families respectively. Fixed T and Fixed F compare with "
        f"{cfg['fixed']} using task and family weights. Fits exclude the final refit.")
    diagnostic = f"독립 시험 {n}개 과제 · 추가 분할 {len(seeds)-1}묶음 · 기본 모델 대비 과제군 평균 악화 {sum(b[-1] for b in blocks[3::2])}묶음"
    return dict(tables=[main,
        table("Sensitivity to the partition seed at the largest budget",
              ["Block","Base","Seeds","Task","Case","Family","Below"],blocks,
              f"Each mean averages paired accuracy changes in points over the indicated seeds. Below counts seeds "
              f"with a negative family mean. The same {n} tasks and {g['groups']} proxy families recur in every row."),
        table("Probability of a worse realized selection at the largest budget",
              ["Block","Base","Loss","Large","Min mean","Max mean"],risks,
              f"Loss and Large are percentages of randomized selections with a lower test accuracy or a loss "
              f"exceeding {loss} percentage points. The last two columns bound seed-specific task means of the "
              f"accuracy change in points. Each task has equal weight.")],
        figure=chart(1,main,[(f"{v[0]} splits" if v[0]!=1 else "1 split",i) for i,v in enumerate(rows)],
                     [("Over one split",2),("Over fixed choice",5)],"Mean change in accuracy (percentage points)",
                     "The same validation budget answers two different questions. Both series use equal task weights and the original partitions in Table 1."),
        supplement=[table("Partition-specific expected accuracy changes",
                ["Seed","One T","One C","One F","Fixed T","Fixed C","Fixed F"],seed_table,
                "T, C and F indicate task, case and family means in percentage points."),
            table("Losses and leave-one-family-out ranges at each reported budget",
                ["k","Base","W/T/L","Case","Low","High","Worst"],detail,
                "Wins, ties and losses compare task expectations. Ranges give equal-family means after deletion. Worst is the largest task loss in points.")],
        methods=[f"We repeated the training-only procedure with partition seeds {min(extra['seeds'])} through "
            f"{max(extra['seeds'])}. For each seed we computed both endpoint budgets exactly. A second implementation "
            "sorted training neighbours once and removed validation indices in each split. It recovered every original "
            "validation count. We recomputed and checked every full-training refit. We excluded no additional tests. "
            "Case weighting gives a task weight proportional to its retained test count.",
            f"To estimate a single choice's downside, we selected one of the {k+1} training splits uniformly, then "
            f"omitted a different split uniformly to form the containing set of {k}. For every ordered pair we "
            "multiplied the probabilities of choosing each candidate under independent uniform tie breaking at the "
            "two budgets. Summing this joint mass over choices with lower outer accuracy gives the loss probability. "
            "The fixed comparator has all mass on one candidate. We verified that these joint expectations equal "
            "the differences of the original endpoint means. This probability concerns split and tie randomization "
            "conditional on the recorded tasks and outer tests.",
            "The cited score repository carries a BSD three-clause license. Its notice accompanies the local code "
            "package. The time series archive is distributed separately. Its CC BY 4.0 label does not establish "
            "individual consent or subject separation."],
        results=[(f"At {step} splits the task mean gain over one split was {number(gain)} points. "
                  + (f"This equals {number(100*gain/late,1)} percent of the gain at {k}. " if late>0 else "")
                  +f"Going from {step} to {k} required {(k-step)*len(cfg['policies'])} more logical selection fits. "
                  f"The corresponding gain was {number(marginal['mean'])} points with equal task weights and "
                  f"{number(marginal['weighted'])} with test-count weights.")],
        criterion_met=all(q[0]["mean"]>1e-10 for q in measures[1:]),
        abstract=f"Across {n} tasks, {k} splits instead of one improved mean test accuracy by {number(late)} percentage "
                 f"points in the original comparison. The mean changes were {blocks[2][3]} and {blocks[4][3]} points in two "
                 f"additional blocks of partition seeds. Relative to fixed {cfg['fixed']}, equal-family means in these "
                 f"blocks changed by {blocks[3][5]} and {blocks[5][5]} points.",
        audit=[diagnostic],diagnostic=diagnostic,
        checks=[f"Reconstructed randomized selection risk and endpoint expectations for {n} tasks and {len(seeds)} seeds."])

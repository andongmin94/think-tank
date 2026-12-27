"""Evaluate quota choice, replacements, deletion sensitivity and useful yield after dilation."""
from collections import defaultdict
from math import ceil,inf,isfinite

from journal_coupled_errors import blocks, panel, scale, discrepancy, RULES
from journal_values import number,require,table

NAMES = (*RULES,"Opt E","Opt L")
LEVELS = (5,10,20)


def optimized(state,system,delta):
    e,x,y,z,n,c,_,_ = state
    a,b,m = system
    k = b*a*a
    v = (a*a-k/2)*x*x+k*(1+delta)*y*y+k*(1-delta)*z*z
    t = e-v-c
    s = scale(t,v,c)
    return t/(s*s)+s*s*v+c/s,[s*p for p in (x,y,z)]


def rank(runs,cfg,idx):
    cases = {}
    for name,data,systems,windows,seeds,delta,refs,kept in runs:
        rows = panel(data,systems,windows,seeds,delta,refs,idx,cfg)
        for j,(r,record) in enumerate(zip(rows,data,strict=True)):
            model = systems[r["system"]]
            e0,l0 = optimized(record[idx+3],model,delta)
            e1,l1 = optimized(record[idx+4],model,delta)
            estep = abs(e0/e1-1) if isfinite(r["scores"][0]) else inf
            r["scores"] = (*r["scores"],estep,max(estep,discrepancy(l0,l1)))
            r["key"] = (name,j)
        cases[name] = (rows,kept)
    return cases


def pools(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["system"]].append(row)
    return groups


def select(rows,kept,limit,*,allocation=None,global_order=False):
    by_group = pools(rows)
    if allocation is None and (kept is None or global_order):
        groups = [rows]
    else:
        groups = list(by_group.values())
    chosen = [[] for _ in NAMES]
    for group in groups:
        if allocation is not None:
            n = max(1,round(allocation*len(group)/100))
        elif kept is not None:
            n = kept*(len(by_group) if global_order else 1)
        else:
            n = sum(r["scores"][2]<=limit for r in group)
        for j,selected in enumerate(chosen):
            top = sorted(group,key=lambda r:r["scores"][j])[:n]
            require(len(top)==n and all(isfinite(r["scores"][j]) for r in top),"Insufficient growing candidates")
            selected.extend(top)
    return chosen


def counts(sets,t,field="after"):
    return [sum(r[field]>t for r in group) for group in sets]


def risk(rows,subset,limit):
    accurate = sum(r["after"]<=limit for r in rows)
    errors = sorted(r["after"] for r in subset)
    hits = sum(t<=limit for t in errors)
    n = len(errors)
    return [n,hits,accurate-hits,n-hits,number(100*(n-hits)/n,3) if n else "NA",
            number(errors[ceil(.9*n)-1],7) if n else "NA",number(max(errors),7) if n else "NA"]


def deletion(data,tol,label):
    rows = []
    for field in ("system","window","seed"):
        levels = sorted({r[field] for group,_ in data for r in group})
        deltas = []
        for item in levels:
            totals = [0]*len(NAMES)
            for group,n in data:
                remain = [r for r in group if r[field]!=item]
                cases = select(remain,n,tol)
                totals = [a+b for a,b in zip(totals,counts(cases,tol),strict=True)]
            deltas.append([value-totals[2] for value in totals])
        for j in (0,1,3,4,5):
            values = [x[j] for x in deltas]
            rows.append([label,field,NAMES[j],len(values),min(values),max(values),
                         sum(x>0 for x in values),values.count(0),sum(x<0 for x in values)])
    return rows


def outcomes(group,comparison,t):
    by_id = {r["key"]:r for r in group}
    members = {r["key"] for r in comparison}
    same = members & set(by_id)
    added = [r for r in group if r["key"] not in same]
    removed = [r for r in comparison if r["key"] not in same]
    require(len(added)==len(removed), "Screening budget changed")
    return [len(same),sum(by_id[key]["after"]>t for key in same),len(added),
            sum(r["after"]>t for r in added),sum(r["after"]>t for r in removed)]


def decisions(plan,obs,spec):
    """Normalize the summed residual and remove all scale copies of one dimensionless system."""
    from journal_robustness import cost_ratio
    cfg = plan["config"]
    runs,_ = blocks(cfg,plan["challenge"],obs)
    tol = cfg["tolerances"][0]
    comparisons, omitted, costs = [],[],[]
    for step,(left,right) in enumerate(zip(cfg["sizes"][:-1],cfg["sizes"][1:],strict=True)):
        panels = rank(runs,cfg,step)
        groups = defaultdict(list)
        for name,_,systems,*_ in runs:
            rows,n = panels[name]
            for row in rows:
                row["shape"] = tuple(systems[row["system"]][1:])
                # max(drift,max(drift,residual)/2) equals max(drift,residual/2).
                drift,overall,*_ = row["scores"]
                row["scores"] = (*row["scores"][:3],max(drift,overall/2),*row["scores"][4:])
            groups["Blocks" if name.startswith("Block ") else name].append((rows,n))
        for key,panels in groups.items():
            def quota(exclude=None,panels=panels):
                chosen = [select([r for r in rows if r["shape"]!=exclude],n,tol) for rows,n in panels]
                return [[r for pool in chosen for r in pool[j]] for j in (0,1,3,2)]
            selected = quota()
            label = [key,f"{left} to {right}"]
            comparisons.append([*label,len(selected[0]),*counts(selected,tol,"before"),*counts(selected,tol)])
            rows = [v for pool,_ in panels for v in pool]
            for shape in sorted({r["shape"] for r in rows}):
                kept = quota(shape)
                omitted.append([*label,*shape,len(kept[0]),*counts(kept,tol)])
            for j in (0,1,3):
                reference,candidate = [risk(rows,[r for r in rows if r["scores"][p]<=tol],tol) for p in (j,2)]
                saved = reference[3]-candidate[3]
                found = candidate[1]-reference[1]
                ratio = cost_ratio(saved,found)
                costs.append([*label,"Half" if j==3 else NAMES[j],candidate[1]+candidate[2],
                              reference[1],candidate[1],saved,found,number(ratio,6) if ratio is not None else "NA"])
    return [
        table("Matched counts with the summed residual divided by two",
              ["Panel","Basis","Kept","E0","O0","Half0","M0","E","O","Half","M"], comparisons,
              "At the primary tolerance, failures before (0) and after dilation. Half ranks by the larger of "
              "energy drift and half the absolute sum of the two residuals. All four retain identical quotas."),
        table("Removal of a dimensionless family across all scales",
              ["Panel","Basis","b","m","Kept","E","O","Half","M"], omitted,
              "Remove the indicated b and m together at every a. Recompute quotas and count failures after dilation."),
        table("Cost tradeoffs at a common cutoff",
              ["Panel","Basis","Base","Accurate","Base kept","M kept","Saved","Found","Ratio"], costs,
              "Saved is the reduction in false acceptances and Found the increase in accurate acceptances for "
              "Modes. Ratio is the cost per false acceptance divided by cost per missed accurate trial at "
              "indifference. NA means no unique positive crossover.")]


def report(plan,previous,obs,spec):
    cfg,extra = plan["config"],plan["challenge"]
    runs,_ = blocks(cfg,extra,obs)
    tol = cfg["tolerances"][0]
    systems,frontier,losses,leave,exchange,sensitivity,overview,baseline = [],[],[],[],[],[],[],[]
    for idx,(left,right) in enumerate(zip(cfg["sizes"][:-1],cfg["sizes"][1:],strict=True)):
        basis = f"{left} to {right}"
        panels = rank(runs,cfg,idx)
        combined = defaultdict(list)
        for name,(pool,quota) in panels.items():
            selected = select(pool,quota,tol)
            combined["Blocks" if name.startswith("Block ") else name].append((pool,quota))
            baseline.append([name,basis,len(selected[0]),*counts(selected,tol,"before"),*counts(selected,tol)])
            for system,candidates in pools(pool).items():
                for method,kept in zip(NAMES,selected,strict=True):
                    chosen = [r for r in kept if r["system"]==system]
                    systems.append([name,basis,system,method,len(candidates),len(chosen),
                                    sum(r["before"]>tol for r in chosen),sum(r["after"]>tol for r in chosen),
                                    sum(r["before"]<=tol for r in candidates),sum(r["after"]<=tol for r in candidates)])
            for j,method in enumerate(NAMES):
                if j!=2:
                    exchange.append([name,basis,method,*outcomes(selected[2],selected[j],tol)])
        for key,data in combined.items():
            if idx==0:
                leave.extend(deletion(data,tol,key))
            candidates = [r for pool,_ in data for r in pool]
            for t in cfg["tolerances"]:
                groups = [select(pool,n,t) for pool,n in data]
                chosen = [[r for q in groups for r in q[j]] for j in range(len(NAMES))]
                sensitivity.append([key,basis,t,len(chosen[0]),*counts(chosen,t)])
                if t==tol:
                    for j,method in enumerate(NAMES):
                        same = [r for r in candidates if r["scores"][j]<=t]
                        for mode,subset in (("Threshold",same),("Matched",chosen[j])):
                            line = [key,basis,mode,method,*risk(candidates,subset,t)]
                            losses.append(line)
                            if idx==0 and key=="Original" and j in (0,1,2,4,5):
                                overview.append([mode,method,*line[4:8],line[9],line[10]])
            for quota in (None,*LEVELS):
                groups = [select(pool,n,tol,allocation=quota,global_order=True) for pool,n in data]
                picked = [[r for g in groups for r in g[j]] for j in range(len(NAMES))]
                frontier.append([key,basis,"Pooled" if quota is None else str(quota),len(picked[0]),*counts(picked,tol)])
    original = [v for v in systems if v[0]=="Original" and v[1]==frontier[0][1] and v[3]=="Modes"]
    missing = [r for r in original if not r[5]]
    original_matches = [v for v in overview if v[:2]==["Matched","Modes"]][0]
    quotas = [[r[0],*r[2:]] for r in frontier if r[1]==frontier[0][1] and r[2]!="Pooled"]
    first_blocks = [x for x in baseline if x[0].startswith("Block ") and x[1]==frontier[0][1]]
    require(sum(r[2] for r in first_blocks)==next(r[3] for r in sensitivity if r[0]=="Blocks"),"Block size changed")
    small = [x for x in sensitivity if x[0] in [r[0] for r in runs[-2:]]
             and x[1]==frontier[0][1] and x[2]==max(cfg["tolerances"])]
    tie = (f" At tolerance {max(cfg['tolerances'])} the first three screens all had zero failures after "
           "scaling at the first enlargement in both coupled repulsive panels." if all(
           not any(x[4:7]) for x in small) else "")
    return dict(
        methods=["We added two screens after examining the first results. Opt E uses the absolute change "
            "in separately scale-minimized energies divided by the later minimized energy. Opt L uses the "
            "larger of that score and the greatest relative change in scaled lengths. The trial basis is "
            "unchanged. Neither ranking sees an exact distance. The original four orderings still use "
            "unscaled states. We assessed every ordering after common dilation of the retained states.",
            "For each system we retained the same fixed percentages of available trials, independent of "
            "the residual scores. We used 5, 10 and 20 percent, rounding to the nearest integer with ties to "
            "even and a minimum of one. Equal pool sizes within each panel make this an equal-system comparison. "
            "For pooled rankings we used the original total quota within each block. A system with no retained "
            "trial contributes no accepted errors but all its accurate trials are missed. We reported counts, "
            "the error fraction, the nearest-rank 90th percentile and the maximum.",
            "At the first enlargement we removed each seed, entire width window and system in turn and reranked. "
            "We recomputed the coordinate-pass quota in each affected block and preserved the fixed quota in "
            "each remaining coupled repulsive system. We compared shared and exchanged trials by their original "
            "indices. No calculation is treated as an independent realization of a random physical system.",
            "S1 File suffices to reconstruct rankings and counts. In observations, rows gives the original grid, "
            "and challenge contains blocks, harmonic, coupled, normal and references. A trial begins with zero-based "
            "system and window indices and the seed. Systems vary mass fastest, then b, then a. Each successive "
            "basis stores energy, the three distances in pair order 12, 13 and 23, rank, C, Ty and relative "
            "roundoff diagnostic. Use the unrounded trial fields and the finest stored grid for coupled targets "
            "at nine decimal places. The protocol lists settings. The supporting tables give per-system retention, "
            "omissions, exchanges and error tails. Run python S2_Code.zip S1_File.json for local verification. "
            "Separate permission for software redistribution is required."],
        tables=[table("Post-dilation errors at fixed per-system quotas",
                  ["Panel","Pct","Kept","E","O","M","L","Opt E","Opt L"],quotas,
                  "First enlargement. Pct is the retained percentage in each system. E, O, M and L are Energy, "
                  "Overall, Modes and Motion. The optimized scores rank on energies or energies and lengths "
                  "after common dilation. Blocks combines the four equal-sized additional blocks."),
                table("Accurate trials retained and missed in the original panel",
                  ["Rule","Score","Kept","Good","Missed","Bad","P90","Max"],overview,
                  f"First enlargement at {tol}. Threshold uses the same cutoff for each score. Matched fixes the "
                  "retained count. Good and Missed refer to all accurate trials after scaling. P90 and Max "
                  "refer to fractional errors of all retained trials.")],
        supplement=[table("System-specific retention in all orderings",
                   ["Panel","Basis","System","Rule","Trials","Kept","Bad","Scaled bad","Good total","Scaled good total"],
                   systems,"Bad counts errors within each system's retained trials. Totals count accurate trials before selection."),
            table("First-enlargement changes after removing one whole group",
                   ["Panel","Omit","Other","n","Minimum","Maximum","Wins","Ties","Losses"],leave,
                   "Other minus Modes error count after scaling. A win favors Modes."),
            table("Replacement at fixed coverage",["Panel","Basis","Other","Shared","Shared bad","Swapped","In bad","Out bad"],
                   exchange,"In refers to trials admitted only by Modes, Out to trials admitted only by Other. Errors after scaling."),
            table("Matched quotas by separate seed block",
                   ["Panel","Basis","n","E","O","M","L","Opt E","Opt L","Es","Os","Ms","Ls","Opt Es","Opt Ls"],
                   baseline,"First six counts are on unscaled lengths, final six on scaled lengths."),
            table("Complete post-scaling yield",
                   ["Panel","Basis","Rule","Screen","Kept","Good","Missed","Bad","Bad pct","P90","Max"],losses,
                   "The same limit is used for screening and accuracy when Rule is Threshold."),
            table("All pooled and fixed allocations",
                   ["Panel","Basis","Pct","n","E","O","M","L","Opt E","Opt L"],frontier,
                   "Pooled combines systems at the original total within each panel or block."),
            table("Six rankings across tolerances",["Panel","Basis","Limit","n","E","O","M","L","Opt E","Opt L"],sensitivity,
                   "Original coverage rule and post-dilation error count.")],
        results=[f"At the first enlargement in the original grid, Modes retained no trial from {len(missing)} "
                 f"of {len(original)} systems. Those systems contained {sum(r[8] for r in missing)} accurate "
                 f"unscaled trials. Across the grid Modes retained {original_matches[3]} accurate trials "
                 f"after scaling and omitted {original_matches[4]}."+tie],
        checks=["Recomputed matched and absolute yield, alternative rankings and omissions from individual trials."],
        audit=["최적화 뒤 재선별, 계별 동일 정원, 제외된 정확한 계산 수와 집단별 민감도를 대조했습니다."])

"""Compare matched screenings before and after minimizing the trial energy over scale."""
from itertools import product
from math import isfinite, sqrt, inf
from statistics import median

from journal_challenge import chart
from journal_modes import exact
from journal_robustness import paired
from journal_values import number, require, table

RULES = ("Energy","Overall","Modes","Motion")


def scale(t,v,c):
    """The derivative of T/s² + Vs² + C/s has exactly one positive zero."""
    require(t>0 and v>0 and c>=0 and all(map(isfinite,(t,v,c))), "Invalid energy components")
    lo,hi = 0.,1.
    def slope(s):
        return 2*v*s**4-c*s-2*t
    while slope(hi)<0:
        hi *= 2
    for _ in range(70):
        mid = (lo+hi)/2
        if slope(mid)>0:
            hi = mid
        else:
            lo = mid
    s = (lo+hi)/2
    require(abs(slope(s))<1e-10*(t+v+c) and t/s**2+v*s**2+c/s <= (t+v+c)*(1+1e-12),
            "Dilation did not minimize energy")
    return s


def discrepancy(a,b):
    return max(abs(x/y-1) for x,y in zip(a,b,strict=True))


def measure(system,delta,early,late,target):
    a,b,_ = system
    e,x,y,z,n,c,ty,noise = late
    require(min(x,y,z,ty)>0 and c>=0 and 0<=noise and e>=target[0]*(1-1e-8), "Invalid trial state")
    k = b*a*a
    yy = (y*y+z*z)/2-x*x/4
    vx,vy,cross = a*a*x*x,2*k*yy,k*delta*(y*y-z*z)
    v = vx+vy+cross
    t = e-c-v
    require(abs(v-((a*a-k/2)*x*x+k*(1+delta)*y*y+k*(1-delta)*z*z))<1e-10*e and t>ty>0 and yy>0,
            "Pair and coordinate energies disagree")
    rx,ry = (t-ty-vx-cross/2+c/2)/e,(ty-vy-cross/2)/e
    require(abs(rx+ry-(t-v+c/2)/e)<1e-10,"Inconsistent dilation residuals")
    drift = abs(early[0]/e-1) if early[4]<n else inf
    lengths = [x,y,z]
    scores = (drift,max(drift,abs(rx+ry)),max(drift,abs(rx),abs(ry)),
              max(drift,discrepancy(early[1:4],lengths)))
    s = scale(t,v,c)
    def loss(values):
        return discrepancy(values,target[1:])
    separate = None
    if not delta:
        sx,sy = scale(t-ty,vx,c),scale(ty,vy,0)
        radius = sqrt(yy*sy*sy+(x*sx)**2/4)
        separate = loss([x*sx,radius,radius])
    return dict(scores=scores,before=loss(lengths),after=loss([s*r for r in lengths]),
                separate=separate,cancel=rx*ry<0,noise=noise)


def accepted(rows,limit,kept=None):
    target = sum(r["scores"][2]<=limit for r in rows) if kept is None else kept
    result = [sorted(rows,key=lambda r:r["scores"][i])[:target] for i in range(len(RULES))]
    require(all(len(s)==target and all(isfinite(r["scores"][0]) for r in s) for s in result),
            "Insufficient ranks for requested coverage")
    return result


def errors(group,tol,field="before"):
    return [sum(r[field]>tol for r in rows) for rows in group]


def panel(rows,systems,windows,seeds,delta,refs,idx,cfg):
    expected = list(product(range(len(systems)),range(len(windows)),seeds))
    require(len(expected)==len(rows)==len({tuple(r[:3]) for r in rows}),"Incomplete trial grid")
    result = []
    for (i,j,s),row in zip(expected,rows,strict=True):
        require(row[:3]==[i,j,s] and len(row)==3+len(cfg["sizes"])
                and all(0<r[4]<=n for r,n in zip(row[3:],cfg["sizes"],strict=True)), "Bad trial order or rank")
        r = measure(systems[i],delta,row[idx+3],row[idx+4],refs[i])
        result.append(dict(r,system=i,window=j,seed=s))
    return result


def blocks(cfg,extra,obs):
    d = obs["challenge"]
    pairs = list(product(cfg["couplings"],cfg["masses"]))
    systems = list(product(cfg["a"],cfg["couplings"],cfg["masses"]))
    analytical = []
    for s in systems:
        e,distances = exact(*s)
        analytical.append([e,*distances])
    runs = [("Original",obs["rows"],systems,cfg["windows"],cfg["seeds"],0,analytical,None)]
    for j,(rows,seeds) in enumerate(zip(d["blocks"],extra["blocks"],strict=True),1):
        runs.append((f"Block {j}",rows,systems,cfg["windows"],seeds,0,analytical,None))
    runs.append(("Harmonic",d["harmonic"],systems,cfg["windows"],extra["harmonic"],
                 extra["asymmetry"][0],d["normal"],None))
    reference_table = []
    for delta,seeds,rows in zip(extra["asymmetry"],extra["repulsive"],d["coupled"],strict=True):
        refs = []
        label = number((1+delta)/(1-delta),2)+" to 1"
        for b,m in pairs:
            ref = next(r for r in d["references"] if (r["delta"],r["coupling"],r["mass"])==(delta,b,m))
            e,radii = exact(1,b,m)
            target = ref["grids"][-1]
            mesh = discrepancy(target,ref["grids"][-2])
            gradient = discrepancy(ref["derivative"],target[1:])
            require(len(ref["grids"])==len(extra["meshes"]) and max(mesh,gradient,
                    discrepancy(ref["separable"],[e,*radii]))<extra["precision"], "Unstable reference")
            refs.append(target)
            reference_table.append([label,b,m,*map(lambda x:number(x,9),target),number(mesh,9),number(gradient,9)])
        runs.append((label,rows,[(1,b,m) for b,m in pairs],extra["windows"],seeds,delta,refs,extra["kept"]))
    return runs,reference_table


def report(cfg,extra,obs,previous):
    runs,reference = blocks(cfg,extra,obs)
    limit = cfg["tolerances"][0]
    detail,controls,system_rows,coverage,magnitudes,omissions,frontier = [],[],[],[],[],[],[]
    first,later,points = [],[],[]
    passed = True
    minimum_margin = inf
    borderline,uncertain = [],[]
    for idx,(small,big) in enumerate(zip(cfg["sizes"][:-1],cfg["sizes"][1:],strict=True)):
        label = f"{small} to {big}"
        pool = {}
        for name,data,systems,windows,seeds,delta,refs,kept in runs:
            rows = panel(data,systems,windows,seeds,delta,refs,idx,cfg)
            if kept:
                minimum_margin = min(minimum_margin,min(abs(r[col]-limit) for r in rows for col in ("before","after")))
                for j,row in enumerate(rows):
                    if min(abs(row[col]-limit) for col in ("before","after"))<=extra["precision"]:
                        uncertain.append((name,label,row,data[j],systems[row["system"]],delta,idx))
            if name=="Original":
                for r in rows:
                    r["pair"] = systems[r["system"]][1:]
                for field in ("window","seed","pair"):
                    for item in sorted({r[field] for r in rows}):
                        filtered = [r for r in rows if r[field]!=item]
                        group = accepted(filtered,limit)
                        omissions.append([label,field,str(item),len(group[0]),*errors(group,limit)])
                order = accepted(rows,limit,len(rows)) if all(isfinite(r["scores"][0]) for r in rows) else None
                if order:
                    running = [0]*4
                    for k,group in enumerate(zip(*order,strict=True),1):
                        for j,row in enumerate(group):
                            running[j] += row["before"]>limit
                        frontier.append([label,k,*running])
            for tol in cfg["tolerances"]:
                by_system = []
                for i,sys in enumerate(systems):
                    group = accepted([r for r in rows if r["system"]==i],tol,kept)
                    by_system.append(group)
                    if tol==limit:
                        system_rows.append([name,label,*sys,len(group[0]),*errors(group,tol),*errors(group,tol,"after")])
                pooled = accepted(rows,tol,kept*len(systems) if kept else None)
                stratified = [[r for group in by_system for r in group[j]] for j in range(4)]
                for kind,selected in (("Pooled",pooled),("Within",stratified)):
                    detail.append([name,label,tol,kind,len(selected[0]),*errors(selected,tol),*errors(selected,tol,"after")])
                selected = stratified if kept else pooled
                coverage.append([name,label,tol,*[sum(r["scores"][j]<=tol for r in rows) for j in range(4)],
                                 sum(r["before"]<=tol for r in rows),sum(r["after"]<=tol for r in rows)])
                if tol != limit:
                    continue
                key = "Blocks" if not delta and name!="Original" else name
                grouped = pool.setdefault(key,[[] for _ in RULES])
                for j,subset in enumerate(selected):
                    grouped[j].extend(subset)
                    if not subset:
                        continue
                    change = paired([r["before"] for r in subset],[r["after"] for r in subset],minimize=True)
                    controls.append([name,label,RULES[j],len(subset),sum(r["before"]>tol>=r["after"] for r in subset),
                                sum(r["after"]>tol>=r["before"] for r in subset),
                                sum(r["separate"]>tol for r in subset) if not delta else "NA",change["losses"]])
                    magnitudes.append([name,label,RULES[j],*[number(f([r[a] for r in subset]),7)
                                       for a in ("before","after") for f in (median,max)]])
        for key,group in pool.items():
            before,after = errors(group,limit),errors(group,limit,"after")
            if idx==0 and key!="Harmonic":
                passed &= all(v[2]<min(v[0],v[1]) for v in [before,after])
            dest = first if idx==0 else later
            for j,rule in enumerate(RULES):
                chosen = group[j]
                dest.append([key,rule,len(chosen),before[j],after[j],
                      sum(r["before"]>limit>=r["after"] for r in chosen),sum(r["after"]>limit>=r["before"] for r in chosen)])
                if idx==0 and j==2:
                    points.append((key,len(first)-1))
    refinement = ""
    if uncertain:
        from threadpoolctl import threadpool_limits
        from journal_reference import radial, spectrum
        mesh = [x+y for x,y in zip(extra["meshes"][-1],(2,24,8,2,1),strict=True)]
        with threadpool_limits(limits=1):
            basis = radial(mesh)
            for name,label,r,data,sys,delta,idx in uncertain:
                alt = spectrum(sys[1],sys[2],basis,mesh[3],delta)
                checked = measure(sys,delta,data[idx+3],data[idx+4],alt)
                require(all((checked[c]>limit)==(r[c]>limit) for c in ("before","after")),
                        "Refinement changes a classification. Reassess the reference.")
                borderline.append([name,label,r["system"],r["window"],r["seed"],number(r["before"],10),
                                   number(checked["before"],10),number(r["after"],10),number(checked["after"],10)])
        refinement = (f" After seeing the margins, we repeated all coupled comparisons within "
                      f"{extra['precision']} of the cutoff on a finer grid {tuple(mesh)} (n = {len(uncertain)}). "
                      "No classification changed. S1 File identifies each such case.")
    def comparison(title,rows):
        return table(title,["Panel","Screen","Kept","Raw","Scaled","Fixed","Lost"],rows,
            f"Counts above relative error {limit} before and after common dilation. Fixed crosses to the accurate side, "
            "Lost crosses to the inaccurate side. Blocks combines separately matched seed blocks. Coupled repulsive "
            "panels use the same count in each system. Harmonic is a coupled control without repulsion.")
    main = comparison(f"First enlargement from {cfg['sizes'][0]} to {cfg['sizes'][1]} functions",first)
    reference_rows = [r for r in first if r[1]=="Modes"]
    def summary(row):
        return f"{row[3]} to {row[4]} of {row[2]}"
    adverse = [r for r in later if r[4]>r[3]]
    diagnostic = "좌표 검사 후 공통 보정 · "+", ".join(f"{r[0]} {r[3]}→{r[4]}" for r in reference_rows)
    return dict(tables=[main,comparison("Subsequent enlargement",later),
        table("Concentration of errors under coordinate screening in the coupled systems",
              ["Panel","Basis","b","m","Kept","Raw","Scaled"],
              [[x[0],x[1],x[3],x[4],x[5],x[8],x[12]] for x in system_rows if x[0] in [r[0] for r in reference_rows[3:]]],
              "Each row is a single coupled repulsive system. The ratio in Panel refers to the two unequal spectator springs.")],
        figure=chart(1,main,points,[("Before scaling",3),("After scaling",4)],"Errors among retained trials (count)",
            "A common dilation can change the accuracy of lengths without changing the retained set. The coordinate screen uses the panel-specific denominators in Table 1."),
        supplement=[table("Independent coupled reference checks",
                    ["Ratio","b","m","E","12","13","23","Mesh","Derivative"],reference,
                    "Fine-grid energy and lengths, maximum relative change from the preceding grid, and maximum relative length difference against energy derivatives. Values use the stored nine decimal places."),
             table("All screenings and matching rules",
                    ["Panel","Basis","Limit","Order","Kept","E","O","M","L","Es","Os","Ms","Ls"],detail,
                    "Errors for Energy, Overall, Modes and Motion. Suffix s follows common dilation."),
             table("Errors by system",["Panel","Basis","a","b","m","Kept","E","O","M","L","Es","Os","Ms","Ls"],
                    system_rows,"Matching within systems at the primary tolerance. The four screen columns repeat after dilation."),
             table("Coverage and full-pool accuracy",["Panel","Basis","Limit","E","O","M","L","Accurate","Scaled"],coverage,
                   "Common thresholds without coverage matching. Last columns count accurate trials in the full pool."),
             table("Changes to the same retained states",["Panel","Basis","Screen","Kept","Fixed","Lost","Separate","Worse"],controls,
                   "Separate counts errors after independent x and y dilations when separable. Worse counts increases in worst length error greater than 1e-10 after common scaling."),
             table("Magnitude of error",["Panel","Basis","Screen","Median","Max","Scaled median","Scaled max"],magnitudes,
                   "Maximum absolute fractional length error within each retained trial."),
             table("Omissions in the original repulsive grid",["Basis","Omit","Value","Kept","E","O","M","L"],omissions,
                   "Matched counts recomputed after deletion. Pair denotes coupling and mass. Windows use zero-based indices."),
             *([table("Boundary sensitivity",["Ratio","Basis","System","Window","Seed","Raw","Finer","Scaled","Finer scaled"],
                   borderline,"Zero-based systems and windows. The two pairs of columns use the original and finer spectral estimates.")] if borderline else []),
             *([table("Every nonzero original coverage",["Basis","Kept","E","O","M","L"],frontier,
                   "Cumulative errors at every retained count with full rank growth.")] if frontier else [])],
        criterion_met=passed,diagnostic=diagnostic,audit=[diagnostic],
        abstract=f"At tolerance {limit} and the first enlargement, coordinate screening retained "
            f"{reference_rows[0][2]} original trials. Common dilation changed the error count from "
            f"{reference_rows[0][3]} to {reference_rows[0][4]}. Across four additional blocks the counts changed "
            f"from {summary(reference_rows[1])}. In the three-to-one and two-to-one coupled panels they changed from "
            f"{summary(reference_rows[3])} and from {summary(reference_rows[4])}.",
        methods=["We next held the selected trials fixed and minimized E(s) = T/s² + Vs² + C/s. Here T, V and C "
                 "are the kinetic, total quadratic and repulsive energies on the unscaled state. Common dilation "
                 "multiplies every length by s. The derivative vanishes at 2Vs^4 − Cs − 2T = 0. Strict convexity "
                 "on the positive axis gives one minimum. We doubled the upper bound from unity until the derivative "
                 "was nonnegative and bisected 70 times. No target energy or length enters this operation. For the "
                 "separable control we also minimized the x and y contributions independently, replacing the other "
                 "two squared lengths by the scaled Y plus one quarter of the scaled X.",
                 "We added unequal spectator springs k(1+d) and k(1−d), with k = b a². Their cross expectation "
                 "is W = 2kd times the mean of x dotted with y, equivalently kd times the difference of squared "
                 "root mean square lengths for pairs 13 and 23. V includes W. Each coordinate residual subtracts "
                 "an additional W/2 from its numerator. The sum then equals (T − V + C/2)/E. The harmonic control "
                 "uses the first asymmetry without repulsion and checks normal modes with and without translation.",
                 f"Four additional blocks each used {len(extra['blocks'][0])} seeds on the original grid. "
                 f"At a = 1 we evaluated repulsive systems for each coupling and mass with d = 1/2 or 1/3. "
                 f"Each ratio used {len(extra['windows'])} width ranges and {len(extra['repulsive'][0])} seeds per range. "
                 f"We kept the first {extra['kept']} trials per system in each ordering before seeing any scaled "
                 "error. The harmonic control uses the coordinate-pass count across its own grid. S1 File lists "
                 "the seeds, width ranges, raw energies, separate operators, ranks and all alternative coverages.",
                 "For coupled references we expanded the scalar ground state in Legendre orders of the angle, "
                 "reduced radial eigenfunctions in x and radial oscillator states of frequency sqrt(4b/u) in y. "
                 "Adjacent angular orders couple with coefficient (l+1)/sqrt((2l+1)(2l+3)). For x we used "
                 "degree six B-splines vanishing at both endpoints and 11 Gauss points per cell with knots "
                 "R(j/N)^1.25. The three grids (orders, cells, x states, y states, R) were "
                 +", ".join(str(tuple(x)) for x in extra["meshes"])+". We required a sparse eigenpair residual "
                 "below 1e-8 and tested the separable and purely harmonic limits on the middle grid.",
                 f"We checked each squared length against the derivative of the energy with respect to that "
                 f"spring. We used a fourth-order centered difference with step {extra['step']} on grid "
                 f"{tuple(extra['derivative_mesh'])}. We required relative agreement below {extra['precision']} "
                 "between the last two grids and between the resulting lengths and derivative estimates. These "
                 "computations share the spectral implementation. They check consistency without proving a bound."],
        results=[f"Over both enlargements the smallest absolute distance from the primary error cutoff in the "
                 f"coupled repulsive panels before or after dilation was {number(minimum_margin,9)}. The later "
                 f"enlargement had {len(adverse)} panel and screen combinations with more errors after scaling. "
                 "S1 File separates rescued trials from newly inaccurate trials and reports alternative coverages."+refinement],
        checks=["Checked both solvable limits, grid refinement, energy derivatives, positive kinetic components, dilation stationarity and held selection."])

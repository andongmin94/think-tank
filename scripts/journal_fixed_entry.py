"""Condition on the first cohort in both policies. Keep ranks paired across observation rules."""
from collections import Counter
from statistics import fmean

from journal_compare import direction
from journal_fragility import compare,difference,scenario,shift
from journal_opportunity_report import bootstrap,project
from journal_values import number,require,table
from journal_variants import components


def joint_deletion(cells,n_windows):
    """Remove one member of each joint profile from every clock and every duration."""
    margins = [[[[0]*5 for _ in range(4)] for _ in range(2)] for _ in range(2+n_windows)]

    def update(row,count):
        for j,arm in enumerate(margins):
            for cell,state in zip(arm[row[0]],row[1+4*j:5+4*j],strict=True):
                cell[state] += count

    def effects():
        long,first,*short = map(compare,margins)
        base = difference(first,long)
        restricted = [difference(first,value) for value in short]
        change = [None if x is None or base is None else abs(x)-abs(base) for x in restricted]
        return [base,*restricted,*change]

    seen = set()
    for row in cells:
        key = tuple(row[:-1])
        require(len(key)==1+4*len(margins) and key not in seen and type(row[-1]) is int and row[-1]>0
                and key[0] in (0,1) and all(type(t) is int and t in range(5) for t in key[1:]),
                "Use each complete cohort and assignment profile once")
        seen.add(key)
        update(row,row[-1])
    point = effects()
    samples = [[] for _ in point]
    for row in cells:
        update(row,-1)
        deleted = effects()
        update(row,1)
        for v,values in zip(deleted,samples,strict=True):
            values.append((v,row[-1]))
    output = []
    for q,values in zip(point,samples,strict=True):
        valid = [(v,n) for v,n in values if v is not None]
        missing = sum(n for v,n in values if v is None)
        lost = None if q is None else sum(n for v,n in valid if direction(q)!=direction(v))
        reversed_sign = None if q is None else sum(n for v,n in valid if direction(q)*direction(v)<0)
        output.append((q,min((v for v,_ in valid),default=None),max((v for v,_ in valid),default=None),
                       lost,reversed_sign,missing))
    # The smaller low group is Full (a+b), and the smaller high group is Pre (c+d).
    minimum = [min(min(a+b,c+d) for group in arm for a,b,c,d,_ in group) for arm in margins]
    return output,minimum,[compare(arm) for arm in margins]


def deletion_terms(cells):
    """Decompose signed disagreement into continuous and stopped contrasts on the original labels."""
    arms = scenario(cells,False)["margins"][:2]
    def parts():
        values = []
        for i in (0,2):
            trends = [difference(difference(shift(b[i+1]),shift(b[i])),difference(shift(a[i+1]),shift(a[i])))
                      for a,b in arms]
            values.append(difference(trends[1],trends[0]))
        return (*values,difference(values[1],values[0]))
    overall = parts()
    selected = []
    if overall[2] is not None:
        for row in cells:
            for step in (-1,1):
                for arm,start in zip(arms,(0,5),strict=True):
                    for j,value in enumerate(row[start+1:start+5]):
                        arm[row[start]][j][value] += step
                if step<0:
                    result = parts()
                    if result[2] is not None and direction(overall[2])*direction(result[2])<0:
                        selected.append((*result,row[-1]))
    return overall,selected


def grid_tables(plan,obs,spec):
    cfg,extra = plan["config"],plan["challenge"]
    spans = spec["settings"]["spans"]
    heading = ["Source","Views","Gap","Long","Equal","Change","Min n","Low","Upper","Lost","Flip","NA",
               "First J","Long J","Equal J"]
    displays = [[] for _ in spans]
    changes,clocks = [],[]
    for panel,grid in zip(obs["challenge"]["panels"],spec["grid"],strict=True):
        source = panel["name"]
        n = sum(row[-1] for row in panel["cells"] if row[0])
        require(source==grid["name"] and grid["eligible"]==n
                and [grid["switches"][0],grid["switches"][-1]]==panel["switches"][1:],
                "Changed entrants or assignment counts")
        for span,count in zip(["Long",*spans],grid["switches"],strict=True):
            changes.append([source,span,n,count,number(100*count/n,5)])
        base,changed = deletion_terms(project(panel,False,False,False))
        clocks.append([source,*[number(v,7) for v in base],sum(x[-1] for x in changed),
                       *[number(f(r[j] for r in changed),7) if changed else "NA" for j in (0,1) for f in (min,max)]])
        expected = [(t,g) for t in cfg["thresholds"] for g in cfg["gaps"]]
        for (t,g),record in zip(expected,grid["cells"],strict=True):
            counts = record["counts"]
            require((t,g)==(record["views"],record["gap"]) and sum(r[-1] for r in counts)==n,
                    "The grid must retain every eligible identifier")
            if (t,g)==(extra["threshold"],extra["gap"]):
                original,matched = Counter(),Counter()
                for flag,*row,freq in panel["cells"]:
                    if flag:
                        original[(row[5],*row[1:5],*row[6:10],*row[11:15])] += freq
                for r in counts:
                    matched[(*r[:9],*r[-5:-1])] += r[-1]
                require(original==matched,"The opportunity grid changed the original joint comparison")
            results,minimum,stops = joint_deletion(counts,len(spans))
            for j,display in enumerate(displays):
                q,lo,hi,lost,flip,bad = results[1+len(spans)+j]
                display.append([source,t,g,number(results[0][0],12),number(results[j+1][0],12),
                                number(q,12),min(minimum[0],minimum[1],minimum[j+2]),number(lo,12),number(hi,12),
                                lost if lost is not None else "NA",flip if flip is not None else "NA",bad,
                                number(stops[1],12),number(stops[0],12),number(stops[j+2],12)])
    tables = [table(f"Fixed first cohorts with {d} {'day' if d==1 else 'days'} for candidate selection",heading,display,
                    "Common eligible sample. Long and Equal give D in points. Change subtracts absolute Long from "
                    "absolute Equal. Min n is the smallest rate denominator across all three choices, cohorts, "
                    "paths, horizons and exposure definitions before deletion. Low and Upper are single-ID "
                    "deletion limits for Change, removing the same ID in every arm. Lost counts defined deletions "
                    "changing its direction, including flips. Flip counts strict reversals. NA counts undefined "
                    "deletions. Direction treats magnitudes up to 1e-10 points as zero. Each D subtracts the "
                    "corresponding ranked J in the last two columns from First J before rounding.")
              for d,display in zip(spans,displays,strict=True)]
    tables.append(table("Eligible codes with a different selected key",["Source","Days","Codes","Different","Percent"],
                        changes,"Compare to First. All selection durations use the same eligible codes."))
    tables.append(table("Components under sign-reversing single deletions on the original population",
                        ["Source","Continuous","Stopped","D","Flips","C low","C high","S low","S high"],clocks,
                        "First minus Ranked for each path under each key's own cohort. D is Stopped minus Continuous. "
                        "Limits refer only to those single deletions that reverse D. No identifiers are reported."))
    return tables


def duration_comparisons(support,spans,limits=None):
    """Compare a directional count to mean change on the identical set of defined settings."""
    tables = support[-(len(spans)+2):-2]
    layout = [row[:3] for row in tables[0]["rows"]]
    require(all([row[:3] for row in t["rows"]]==layout for t in tables),
            "Compare each candidate duration on the same panel of settings")
    common = [i for i in range(len(layout)) if all(t["rows"][i][5]!="NA" for t in tables)]
    results = []
    for name in dict.fromkeys(row[0] for row in layout):
        for days,t in zip(spans,tables,strict=True):
            changes = [float(t["rows"][i][5]) for i in common if layout[i][0]==name]
            entry = dict(source=name,days=days,defined=len(changes),decreases=sum(direction(v)<0 for v in changes),
                         mean=fmean(changes) if changes else None)
            if limits is not None:
                from journal_robustness import tolerance_counts
                entry["tolerances"] = tolerance_counts(changes,limits)
            results.append(entry)
    return results


def tolerance_table(support,spans,limits):
    rows = [[x["source"],x["days"],t["limit"],x["defined"],t["negative"],t["tied"],t["positive"],number(x["mean"],7)]
            for x in duration_comparisons(support,spans,limits) for t in x["tolerances"]]
    return table("Size of changes on the common settings",["Source","Days","Tolerance","n","Less","Within","More","Mean"],
                 rows,"Apply the stated symmetric tolerance in percentage points to each displayed change in "
                 "absolute disagreement. Within includes both boundaries. Mean uses all common settings with "
                 "equal weights and no recoding. These illustrative tolerances do not establish practical value.")


def rate_table(obs):
    """Recover the size of one net outcome from joint event histories without exposing individual profiles."""
    rows = []
    for panel in obs["challenge"]["panels"]:
        records = [row[1:16]+[row[-1]] for row in panel["cells"] if row[0]]
        effects = [0.,0.]
        for group in (0,1):
            selected = [r for r in records if r[5]==group]
            n = sum(r[-1] for r in selected)
            require(n>0, "The rate comparison needs two populated initial cohorts")
            counts = [[sum(r[-1] for r in selected if r[start+j] in (1,3,4)) for j in range(4)]
                      for start in (1,6,11)]
            net = [d-c-b+a for a,b,c,d in counts]
            for index,label in enumerate(("Long","First","Equal")):
                rows.append([panel["name"],"AB"[group],n,label,*counts[index],net[index],
                             net[1]-net[index],number(100/n,10)])
            for j,index in enumerate((0,2)):
                effects[j] += (2*group-1)*100*(net[1]-net[index])/n
        for short,effect in zip((False,True),effects,strict=True):
            original = metrics(records,short,True)[0][2]
            require(original is not None and abs(original-effect)<1e-10, "Count and rate contrasts differ")
    return table("Outcome counts by first cohort on the common eligible sample",
                 ["Source","Cohort","n","Rule","C short","C long","S short","S long","Net","First less rule","Unit"],
                 rows,"C and S denote continuous and stopped outcome counts at the short and long horizons. "
                 "Net subtracts the continuous increment from the stopped increment. Divide First less rule by n, "
                 "multiply by 100 and subtract cohort A from B for D on the rate scale. Unit is 100/n in points. "
                 "Net counts are differences across observations and cannot identify individual transitions.")


def agreement_table(obs):
    """Keep disagreements in both directions even when inter-group differences cancel."""
    output = []
    for panel in obs["challenge"]["panels"]:
        for group in (0,1):
            rows = [r for r in panel["cells"] if r[0] and r[6]==group]
            n = sum(r[-1] for r in rows)
            for label,index in (("Long",2),("Equal",12)):
                counts = []
                for horizon in range(4):
                    paired = Counter()
                    for r in rows:
                        first = r[7+horizon] in (1,3,4)
                        selected = r[index+horizon] in (1,3,4)
                        paired[first,selected] += r[-1]
                    require(paired.total()==n and n>0, "Inconsistent paired event denominator")
                    counts.extend([paired[True,False],paired[False,True]])
                output.append([panel["name"],"AB"[group],n,label,*counts])
    return table("Discordant outcomes within the same initial cohort",
                 ["Source","Cohort","n","Rule","C short F","C short R","C long F","C long R",
                  "S short F","S short R","S long F","S long R"],output,
                 "F counts outcomes only under First and R only under the indicated ranked rule. C is continuous "
                 "observation and S is stopped. Their sum counts disagreements, their signed difference gives "
                 "the difference in outcome counts. No individual trajectories are identified.")


def joined(rows,limited,fixed):
    counts = Counter()
    for row in rows:
        require(len(row)==16 and row[5]==row[10] and row[0]>=row[5] and type(row[15]) is int and row[15]>0,
                "Invalid linked histories")
        partner = row[10:15] if limited else row[:5]
        if fixed:
            partner = [row[5],*partner[1:]]
        counts[tuple(partner+row[5:10])] += row[-1]
    return [[*k,n] for k,n in sorted(counts.items())]


def metrics(rows,limited,fixed):
    raw = joined(rows,limited,fixed)
    data = scenario(raw,False)
    a,b = [components(raw,data,j) for j in (0,1)]
    values = [difference(b[k],a[k]) for k in ("change","full","rate")]
    return values,min(data["high"][:2])


def denominators(name,label,raw):
    data = scenario(raw,False)
    n = min(data["high"][:2])
    rows = []
    for j,choice in enumerate(("Ranked","First")):
        for g,group in enumerate(data["margins"][j]):
            for h,(_,_,c,d,_) in enumerate(group):
                if c+d==n:
                    rows.append([name,label,choice,"AB"[g],("Continuous","Stopped")[h//2],("Short","Long")[h%2],d,n])
    return rows


def report(plan,previous,obs,spec):
    extra = plan["challenge"]
    main,limits,ranked,small,other = [],[],[],[],[]
    for p,v in zip(obs["challenge"]["panels"],spec["assignments"],strict=True):
        name = p["name"]
        require(v["name"]==name and len(v["ranks"])==extra["ranks"],"Missing assignment sensitivity")
        rows = [r[1:16]+[r[-1]] for r in p["cells"] if r[0]]
        original = Counter()
        for row in rows:
            original[tuple(row[:15])] += row[-1]
        rows = [[*k,n] for k,n in sorted(original.items())]
        first = Counter()
        for r in rows:
            first[tuple(r[5:10])] += r[-1]
        fixed = dict(cells=[[1,r[5],*r[1:]] for r in rows])
        estimates = bootstrap(fixed,extra)
        for tag,(pt,n,lo,hi) in zip(("Long","Equal","Time","Magnitude"),estimates,strict=True):
            limits.append([name,tag,number(pt,8),n,number(lo,8),number(hi,8)])
        full,minimum = metrics(rows,False,True)
        limited,short = metrics(rows,True,True)
        require(all((x is None and y[0] is None) or
                (None not in (x,y[0]) and abs(x-y[0])<1e-9) for x,y in zip(
                (full[0],limited[0]),estimates[:2],strict=True)), "Fixed-cohort estimates disagree")
        main.append([name,number(full[0],7),number(limited[0],7),number(estimates[-1][0],7),
                     number(estimates[-1][2],7),number(estimates[-1][3],7),min(minimum,short)])
        for label,raw in (("All",project(p,False,False,False)),("Eligible",joined(rows,False,False)),
                          ("Fixed",joined(rows,False,True)),("Equal",joined(rows,True,True))):
            small.extend(denominators(name,label,raw))
        for condition in (False,True):
            group = "First" if condition else "Own"
            samples = [[],[],[]]
            for j,raw in enumerate([rows,*v["ranks"]]):
                check = Counter()
                for r in raw:
                    check[tuple(r[5:10])] += r[-1]
                require(check==first,"Alternative ranking changed the chronological control")
                a,h1 = metrics(raw,False,condition)
                b,h2 = metrics(raw,True,condition)
                for i,target in enumerate(("Shift","Full","Rate")):
                    value = abs(b[i])-abs(a[i]) if None not in (b[i],a[i]) else None
                    ranked.append([name,group,j,target,number(a[i],8),number(b[i],8),number(value,8),min(h1,h2)])
                    if value is not None:
                        samples[i].append((j,value))
            for target,sample in zip(("Shift","Full","Rate"),samples,strict=True):
                vals = [v for j,v in sample if j]
                other.append([name,group,target,number(next((v for j,v in sample if j==0),None),7),
                              len(vals),sum(direction(v)<0 for v in vals),
                              number(min(vals,default=None),7),number(max(vals,default=None),7)])
    grid = 0
    keyed = obs["panels"][:len(plan["config"]["panels"])]
    for p in keyed:
        for r in p["scenarios"]:
            stat = scenario(r["cells"],False)
            a,b,_,d = stat["estimates"]
            grid += bool(all(t["stable"] for t in (a,b,d)) and min(stat["high"][:2])>=plan["config"]["minimum"]
                         and direction(a["point"])*direction(b["point"])<0)
    total = sum(len(p["scenarios"]) for p in keyed)
    return dict(
        methods=["After examining the time restriction we held the first cohort label fixed on every eligible "
          "code under both assignments. The unrestricted candidate may therefore start in a later cohort than "
          "its assigned label. We kept the actual clock of that key and resampled complete profiles as before. "
          "This diagnostic holds grouping fixed. It cannot hold exposure timing or activity fixed.",
          f"We reranked candidates with the same {extra['ranks']} alternative prefixes for both opportunity "
          "windows on the eligible set. We kept the original chronological key, including its tie break. "
          "For each assignment we also replaced the Pre minus Full shift with the Full high minus low buyer "
          "percentage, then with the buyer percentage across all exposures. We applied the same time, cohort, "
          "gap and assignment differences. These checks followed the original analysis. The ranks vary a "
          "deterministic selection rule and give no sampling distribution."],
        tables=[table("Equal opportunity with cohort fixed at first entry",
                    ["Source","Long","Equal","Change","Low","High","Min"],main,
                    "Long and Equal are D with the first cohort held fixed. Change is absolute Equal minus absolute Long. "
                    "Limits are the conditional paired percentiles of Change in points. Min is the smallest high count."),
                table("Sensitivity of the change in absolute disagreement to the target and rank",
                    ["Source","Group","Target","Base","n","Less","Low","High"],other,
                    "Own uses the cohort of each key. First fixes the initial cohort. Base is the change in absolute "
                    "disagreement under the original rank in points. The remaining columns give defined alternative ranks, "
                    "the number with a decrease beyond 1e-10 and the range among defined alternatives.")],
        supplement=[table("Smallest pre-purchase high groups",["Source","Set","Key","Group","Path","Time","Buyers","High"],small,
                    "All minima including ties. A and B denote earlier and later. Fixed holds first cohort under unrestricted choice."),
                    table("First-cohort paired percentile ranges",["Source","Measure","Point","Defined","Low","High"],limits,
                    "Time is the signed Equal minus Long difference. Magnitude subtracts absolute values."),
                    table("Every eligible alternative rank",["Source","Group","Rank","Target","Long","Equal","Magnitude","Min"],ranked,
                    "Zero is the original ranking. Minimum is the smallest Pre high group. NA marks undefined contrasts.")],
        results=[f"Of the {total} settings in the two-source sensitivity grid, {grid} met the supported reversal "
                 "criterion. The separate criterion of a smaller absolute difference in every eligible panel "
                 "uses unrounded effects. A decrease smaller than the rounding unit is not evidence of a practically "
                 "important change. The minimum-cell counts and all rank comparisons are in S1 File."],
        checks=["Verified the fixed cohort by direct component and paired resampling estimates.",
                "All alternative ranks preserved the chronological controls."],
        audit=["시간을 맞춘 효과와 최초 집단을 고정한 효과를 나누고 같은 적격 표본에서 대체 순위와 세 지표를 대조했습니다."])

"""Unit-deletion envelopes for a crossed outcome, entry and inactivity contrast."""
from datetime import date,timedelta
from itertools import product
from math import fsum

from journal_compare import direction
from journal_values import number, require, table


def shift(values):
    """Pre-event versus all exposures. A post-event crosser moves from high to low."""
    a,b,c,d,m = values
    if not (a+b and c+d):
        return None
    direct = 100*(d/(c+d)-(b+m)/(a+b+m)-(d+m)/(c+d+m)+b/(a+b))
    result = -100*m*(c/((c+d)*(c+d+m))+a/((a+b)*(a+b+m)))
    require(abs(direct-result)<1e-10, "Outcome-rate and mover calculations differ")
    return result


def compare(counts):
    pieces = []
    for g,j in product(range(2),range(4)):
        value = shift(counts[g][j])
        if value is None:
            return None
        pieces.append(value*(2*g-1)*(2*(j%2)-1)*(2*(j//2)-1))
    return fsum(pieces)


def difference(later,earlier):
    return None if later is None or earlier is None else later-earlier


def envelope(point, estimates):
    values = [v for v,n in estimates if v is not None]
    missing = sum(n for v,n in estimates if v is None)
    fail = (None if point is None else sum(n for v,n in estimates
            if v is not None and direction(point)*direction(v)<=0))
    return dict(point=point,lo=min(values,default=None),hi=max(values,default=None),
                missing=missing,change=fail,stable=bool(point is not None and direction(point)
                                                       and values and missing==0 and fail==0))


def scenario(cells,pooled):
    count = 1 if pooled else 3
    margins = [[[[0]*5 for _ in range(4)] for _ in range(2)] for _ in range(count)]
    def versions(t):
        if pooled:
            return [t]
        return [t[:5],t[5:],(t[0],*t[6:])]
    def update(row,n):
        for panel,(g,*states) in zip(margins,versions(row),strict=True):
            for j,v in enumerate(states):
                panel[g][j][v]+=n
    unique = set()
    movers = 0
    for *row,n in cells:
        key = tuple(row)
        require(key not in unique and type(n) is int and n>0 and len(row)==(5 if pooled else 10),
                "Missing or repeated cross-classification")
        unique.add(key)
        for g,*states in versions(key):
            require(g in (0,1) and all(type(x) is int and x in range(5) for x in states),
                    "Invalid event state")
        if not pooled:
            require(row[0]>=row[5],"First key enters later than the ranked key")
            movers += (row[0]!=row[5])*n
        update(key,n)
    def calculate():
        values = [compare(panel) for panel in margins]
        return values if pooled else [*values,difference(values[1],values[0])]
    point = calculate()
    deleted = [[] for _ in point]
    sensitivity = []
    for *row,n in cells:
        update(row,-1)
        after = calculate()
        update(row,1)
        for j,value in enumerate(after):
            deleted[j].append((value,n))
        if any(t is not None and (v is None or direction(t)*direction(v)<0)
               for t,v in zip(point,after,strict=True)):
            sensitivity.append([*row,n,*after])
    checked = [envelope(x,v) for x,v in zip(point,deleted,strict=True)]
    high = [min(c+d for group in panel for _,_,c,d,_ in group) for panel in margins]
    return dict(estimates=checked,high=high,movers=movers,sensitivity=sensitivity,margins=margins)


def local_day(n):
    return str(date(1970,1,1)+timedelta(days=n))


def exclusion(panel, filtered, shared):
    """Compare the same settings after removing every code also found in earlier inputs."""
    require(shared>0 and filtered["visitors"]+shared==panel["visitors"]
            and 0<=panel["units"]-filtered["units"]<=shared and filtered["pooled"]
            and filtered["units"]+filtered["excluded_before"]+filtered["excluded_after"]==filtered["visitors"]
            and all(panel[k]==filtered[k] for k in ("name","boundaries","days")),
            "Unaccounted external visitor exclusions")
    rows,changes = [],[]
    for before,after in zip(panel["scenarios"],filtered["scenarios"],strict=True):
        counts = {tuple(r[:-1]):r[-1] for r in before["cells"]}
        require(all(before[k]==after[k] for k in ("threshold","gap"))
                and sum(x[-1] for x in after["cells"])==filtered["units"]
                and all(n<=counts.get(tuple(key),0) for *key,n in after["cells"]),
                "The filtered panel is not a subset of this scenario")
        full = scenario(before["cells"],True)["estimates"][0]["point"]
        checked = scenario(after["cells"],True)
        est = checked["estimates"][0]
        change = difference(est["point"],full)
        if change is not None:
            changes.append(abs(change))
        rows.append([before["threshold"],before["gap"],after["affected"][0],checked["high"][0],
                     number(full,7),number(est["point"],7),number(change,7),number(est["lo"],7),number(est["hi"],7)])
    display = table("Pooled histories excluding every common code",
                    ["Views","Days","Gaps","High","All","Kept","Change","Min","Max"],rows,
                    "All and Kept give J before and after exclusion. Change is Kept minus All. The other counts "
                    "and deletion limits refer to retained visitors. All contrasts are in percentage points.")
    detail = (f"Excluding every shared string removed {shared} visitors from the archive and "
              f"{panel['units']-filtered['units']} from the analysis, leaving {filtered['units']} eligible visitors. "
              f"Across {len(changes)} of {len(rows)} settings with both estimates defined, the largest absolute "
              f"change in pooled J was {number(max(changes,default=None),7)} percentage points. "
              "This screen tests literal overlap. Neither code equality nor inequality identifies a person.")
    return display,detail


def report(cfg,s,obs):
    c = s["observations"]["cohorts"]
    panels = obs["panels"]
    ext = panels[-1]
    require(ext["pooled"] and ext["event_count"]>=ext["views"]+ext["outcomes"]
            and ext["units"]+ext["excluded_before"]+ext["excluded_after"]==ext["visitors"]
            and len(obs["archives"])==len(s["archives"]), "Inconsistent visitor totals or sources")
    separate = all(ext["end_day"] < lo or ext["start_day"] > hi for name,lo,hi,n in obs["archives"])
    grid,central,parts,pool,diag,counts,signals,resampling,extreme = [],[],[],[],[],[],[],[],[]
    settings = []
    support,opposite,total = 0,0,0
    for j,panel in enumerate(panels):
        pooled = panel["pooled"]
        require(pooled==(j==len(panels)-1),"Keep the external unit separate")
        name = panel["name"]
        settings.append(f"{name} ({', '.join(panel['boundaries'])}, {panel['days'][0]} and {panel['days'][1]} days)")
        expected = set(product(cfg["thresholds"],cfg["gaps"]))
        reference = (None if pooled else next(x for x in s["observations"]["samples"]
                     if (x["name"],x["period"])==(name,cfg["panels"][j]["period"])))
        for item in panel["scenarios"]:
            t,g,raw = item["threshold"],item["gap"],item["cells"]
            require((t,g) in expected and sum(row[-1] for row in raw)==panel["units"],
                    "Unexpected or incomplete grid cell")
            expected.remove((t,g))
            summary = scenario(raw,pooled)
            high = summary["high"]
            est = summary["estimates"]
            labels = ["Visitor"] if pooled else ["Ranked","First","Fixed","Paired"]
            for tag,entry in zip(labels,est,strict=True):
                diag.append([name,t,g,tag,*[number(entry[z],6) for z in ("point","lo","hi")],
                             entry["missing"],entry["change"] if entry["change"] is not None else "NA"])
            if pooled:
                x = est[0]
                pool.append([t,g,item["affected"][0],high[0],*[number(x[z]) for z in ("point","lo","hi")]])
                continue
            base,first,fixed,paired = est
            reversed_sign = (None not in (base["point"],first["point"]) and
                             direction(base["point"])*direction(first["point"])<0)
            robust = all(x["stable"] for x in (base,first,paired))
            adequate = min(high[:2])>=cfg["minimum"]
            met = reversed_sign and robust and adequate
            support += int(met)
            opposite += int(reversed_sign)
            total += 1
            grid.append([name,t,g,min(high[:2]),number(base["point"]),number(first["point"]),
                         "yes" if robust else "no","yes" if met else "no"])
            if t==c["threshold"] and g*1440==reference["minutes"]:
                require(raw==s["followup"]["observations"][j]["cells"],"Changed central counts")
                prior = s["measurements"][-1]["rows"][j]
                require(all((v["point"] is None and z=="NA") or
                            (v["point"] is not None and abs(float(z)-v["point"])<=0.000051)
                            for z,v in zip(prior[3:6],(base,first,paired),strict=True)),
                        "Published comparison changed")
                signals.append((name,base,first,paired,min(high[:2])))
                for idx in (0,1,3):
                    x = est[idx]
                    central.append([name,labels[idx],high[idx] if idx<2 else min(high[:2]),
                                    *[number(x[z]) for z in ("point","lo","hi")],
                                    x["change"] if x["change"] is not None else "NA",x["missing"]])
                parts.append([name,panel["units"],panel["switched"],summary["movers"],number(fixed["point"]),
                              number(difference(fixed["point"],base["point"])),
                              number(difference(first["point"],fixed["point"]))])
                resampling.append([name,number(paired["point"]),prior[6]])
                for mode in range(2):
                    for group,index in product(range(2),range(4)):
                        counts.append([name,labels[mode],group,index,*summary["margins"][mode][group][index]])
                for item2 in summary["sensitivity"]:
                    extreme.append([name,*item2[:11],*map(number,item2[11:])])
        require(not expected, "Incomplete sensitivity grid")
    require(len(signals)==len(cfg["panels"]), "Keep every reference gap and threshold in the comparison")
    selected = " and ".join(f"{number(a['point'])} and {number(b['point'])} in {name}" for name,a,b,d,h in signals)
    tables = [
        table("Sensitivity of both entry rules and their difference to a single deletion",
              ["Archive","Rule","High","J or D","Min","Max","Loss","NA"],central,
              "The first two rows per archive give J in percentage points. Paired gives D, First minus Ranked. High is the smallest high-exposure count over all contributing rates. Min and Max cover defined one-ID deletions. Loss counts IDs whose omission erases or reverses the sign. NA counts undefined deletions."),
        table("Changing the key before changing the cohort",
              ["Archive","IDs","Keys","Group","Fixed J","Key","Time"],parts,
              "Keys counts changed keys. Group counts moves from the later cohort to the earlier one. Fixed J uses the first key and its actual observation window but the ranked cohort label. Key is Fixed minus Ranked and Time is First minus Fixed, in percentage points."),
        table("Entry sensitivity across exposure and inactivity choices",
              ["Archive","Views","Days","High","Ranked","First","Stable","Pass"],grid,
              f"Days is the required inactivity. High is the smaller high-exposure minimum. Stable requires both J signs and the sign of D to survive all single deletions. Pass also requires opposite signs and High of at least {cfg['minimum']}. Estimates are in percentage points. NA denotes an undefined contrast."),
        table("A separate analysis of pooled visitor histories",
              ["Views","Days","Gaps","High","J","Min","Max"],pool,
              "Gaps counts visitors with a qualifying return within the longer window. High is the smallest high-exposure denominator. J and its deletion extrema are in percentage points. Pooling provides no competing session keys.")
    ]
    supplement = [
        table("Every single-unit deletion range",["Source","Views","Days","Rule","Point","Min","Max","NA","Loss"],diag,
              "Removing one ID removes its paired state vector from both entry definitions."),
        table("Central state counts",["Source","Rule","Group","Window","A","B","C","E","M"],counts,
              "Groups are 0 and 1 in time order. Windows are continuous short and long, then stopped short and long. The last five columns count states 0 to 4."),
        table("Paired resampling sensitivity",["Source","Difference","Range"],resampling,
              "Prior paired 95% ranges conditional on the selected archives. See baseline results and reconstruction details."),
        table("Calendar and code screening",["File","First UTC","Last UTC","Common codes"],
              [[name,local_day(lo),local_day(hi),count] for name,lo,hi,count in obs["archives"]],
              "Distinct visitor strings per archive file shared with the separate pooled data. No person matching.")
    ]
    if extreme:
        supplement.append(table("Joint cells with sign reversals or undefined deletions",
            ["Source","g","u","v","s","t","g2","u2","v2","s2","t2","N","Ranked","First","Fixed","Paired"],
            extreme,"Each row shows the multiplicity N and the results of deleting one unit, without identifiers."))
    bounds = ", ".join(settings)
    display = cfg["external"]
    events = display.get("events",c)
    anchor = signals[-1]
    earliest = min(lo for name,lo,hi,count in obs["archives"])
    gaps = sorted({x["minutes"]//1440 for x in s["observations"]["samples"]
                   if any((p["name"],p["period"])==(x["name"],x["period"]) for p in cfg["panels"])})
    reference_gap = ", ".join(map(str,gaps))
    precision = number(50/cfg["minimum"]**0.5,2)
    other = []
    require(bool(obs["overlaps"])==("disjoint" in obs), "Replay with a literal code exclusion")
    if obs["overlaps"]:
        exclusion_table,detail=exclusion(ext,obs["disjoint"],obs["overlaps"])
        supplement.append(exclusion_table)
        other.append(detail)
    ranges = " and ".join(f"{a} {b} ({c})" for a,b,c in resampling)
    methods = [
        f"We compared recorded event streams with UTC time boundaries. The three dates per source are the start of the earlier cohort, the start of the later cohort and the end of entry. Observation lengths follow the dates. We used {bounds}. All entry and observation intervals include the start and exclude the end. The last source supports only the visitor analysis. S1 File gives archive fingerprints and input fields.",
        "We used a single session code per ID in the paired archives. A candidate is a nonempty ID and code with first recorded event in either entry interval. Ranked selects the minimum SHA-256 digest over the bytes of the ID, a vertical bar and the code. First chooses the earliest candidate, breaking timestamp ties by the same rank. Each key starts its own observation clock. The first event time on the winning key fixes the cohort. Ranked can thus depend on activity after the earliest entry.",
        "In entrant samples we excluded IDs seen in the same file before the start, including IDs on rows with missing keys. The original comparison had no literal ID matches between that entrant source and the preceding archives. We used observed timestamps where provider dates differed. Coverage checks require events on every study day through follow-up. They do not establish uninterrupted measurement for any person.",
        f"At the reference setting, high exposure means at least {c['threshold']} views. A buyer has at least one recorded purchase within the window. Full counts all views and Pre counts only views strictly before the first purchase. The high-minus-low buyer percentage under Pre minus that under Full defines a shift. For each horizon we subtract the earlier cohort shift from the later cohort shift. Subtracting the short-horizon difference from the long-horizon difference gives C.",
        "We followed the key continuously or stopped immediately before the first returning event separated by at least the specified gap from its predecessor on the same key. Any event type resets this clock. Both exposures and outcomes stop together. The change J is stopped C minus continuous C, in percentage points. The paired contrast D is J under First minus J under Ranked.",
        "For each ID and choice, the grouped data encode a cohort and four states in the order continuous short, continuous long, stopped short and stopped long. States zero and one are low exposure without and with purchase. State two is high exposure without purchase. States three and four mark high-exposure buyers who reached the threshold before purchase or at or after it. For respective counts a, b, c, d and m we checked the shift by both direct rates and the mover formula −100m times the sum of c/[(c+d)(c+d+m)] and a/[(a+b)(a+b+m)]. Empty denominators make a contrast undefined.",
        "For every occupied joint cell we removed one ID from all its measurements at once and recomputed both J values and D. Multiplicity gives the number of equivalent deletions. We counted sign losses separately from undefined results and treated absolute changes from zero no greater than 1e-10 as zero. The extrema describe influence, not statistical uncertainty. The minimum high-exposure count includes Full and Pre, both groups, both windows and both linkage rules.",
        "A descriptive decomposition first uses the chronological key while keeping the initial cohort label, then updates that label. The two differences sum to D. This ordering assigns their interaction to the second step. It gives no causal attribution. We retained all gap and exposure settings, including sparse cells, without choosing a preferred threshold from the outcomes.",
        f"The reference inactivity threshold in days was {reference_gap}. For context, at {cfg['minimum']} observations a single independent binomial proportion has a standard error of at most {precision} percentage points. We use this count as a coarse screen. It does not control the precision of J or D, which combine dependent proportions.",
        "For comparison with deletion results we retained the earlier paired bootstrap for D at the reference setting. Within each archive we resampled complete paired ID rows with replacement at the original sample size, using sequential binomial counts in sorted cell order and resetting Python random.Random with seed 14371 for 3000 draws. The bounds use ranks nearest the 2.5 and 97.5 percentiles among defined draws. This assumes exchangeable IDs and does not account for site selection or grid exploration.",
        f"An additional archive lacks session codes. We sorted events by visitor and time, took the first observed event per visitor and excluded earlier visitors. We read {', '.join(display['columns'])}, using {display['scale']} time units per second, counting {events['view']} for exposure and {events['outcome']} for outcome. We checked exact, unmodified ID strings against all prior input files. Only aggregate matches were retained. Where strings overlapped we also repeated the entire visitor grid after excluding all matches. The pooled contrast tests the measurement construction on another unit. It cannot test the choice of session code."
    ]
    return dict(tables=tables,methods=methods,
        abstract=(f"At the reference settings the changes in percentage points for ranked and chronological entry were {selected}. Opposite signs occurred in {opposite} of {total} settings. Of those settings, {support} met the deletion and denominator criteria for a supported reversal."),
        results=[f"In {anchor[0]} the minimum high-exposure denominator was {anchor[4]}. The paired difference ranged from {number(anchor[3]['lo'])} to {number(anchor[3]['hi'])} percentage points under single deletions. The full paired count tables and the earlier paired resampling ranges appear in S1 File.",
                 f"The paired estimates of D with their conditional 95% ranges in percentage points were {ranges}.",
                 f"The pooled archive contained {ext['event_count']} events for {ext['visitors']} visitors from {local_day(ext['start_day'])} through {local_day(ext['end_day'])}. Of these visitors, {ext['excluded_before']} first appeared before entry and {ext['excluded_after']} after the eligible period, leaving {ext['units']}. The earliest day in prior files was {local_day(earliest)}. We found {obs['overlaps']} shared literal ID strings.",*other],
        supplement=supplement,checks=[f"Reconciled both marginal rates and mover counts over {total} paired settings.",
                                     f"Separate observation dates: {separate}. Shared literal codes: {obs['overlaps']}."],
        audit=[f"부호 반전 {opposite}/{total}건 · 단일 관측 제거와 분모 기준을 함께 통과한 반전 {support}건",
               f"추가 자료 방문자 {ext['units']:,}명 · 방문자 단위 분석이며 같은 세션 비교에는 사용할 수 없습니다."],
        diagnostic="Paired deletion, entry decomposition and threshold grid",criterion_met=support>0)

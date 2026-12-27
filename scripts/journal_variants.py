"""Audit the entry population and alternative assignments without retaining a single identifier."""
from collections import Counter, defaultdict
from datetime import datetime
import gzip
from hashlib import sha256
from math import fsum
from pathlib import Path

from _publication_files import digest_file, ensure_unlinked
from journal_fragility import scenario, shift, difference
from journal_gaps import DAY, History
from journal_values import number, require, table
from journal_verify import resampled_effect


def screen_panel(spec, panel, cohort, paths, gap, count):
    start,mid,end=map(datetime.fromisoformat,panel["boundaries"])
    split,stop=(mid-start).days*DAY,(end-start).days*DAY
    threshold=cohort["threshold"]
    windows=[n*DAY for n in panel["days"]]
    types={cohort["view"].encode():1,cohort["outcome"].encode():2}
    preceding,present,valid=set(),set(),set()
    profiles=defaultdict(dict)
    stamp=None
    now=-10**17
    first=None
    blank=0
    for file in spec["files"]:
        opener=gzip.open if file.endswith(".gz") else open
        with opener(paths[file],"rb") as stream:
            header=next(stream).strip().split(b",")
            require(header[:2]==[b"event_time",b"event_type"] and header[-2:]==[b"user_id",b"user_session"],
                    "Use the same ordered event columns")
            for row in stream:
                if stamp!=row[:19]:
                    stamp=row[:19]
                    at=int((datetime.fromisoformat(stamp.decode())-start).total_seconds())
                    require(at>=now,"Events out of order")
                    now=at
                    if first is None:
                        first=now//DAY
                _,uid,key=row.rstrip(b"\r\n").rsplit(b",",2)
                if not uid:
                    blank+=int(0<=now<stop)
                    continue
                if now<0:
                    preceding.add(uid)
                    continue
                if now<stop:
                    present.add(uid)
                    if key:
                        valid.add(uid)
                if uid in preceding or not key:
                    continue
                if now<stop:
                    keys=profiles[uid]
                    if key not in keys:
                        require(b"|" not in uid and b"|" not in key,"Ambiguous key")
                        keys[key]=History(now,key,sha256(uid+b"|"+key).digest(),[gap*DAY])
                item=profiles.get(uid,{}).get(key)
                if item is not None and now<item.start+windows[-1]:
                    item.record(now,types.get(row[24:row.index(b",",24)],0),[gap*DAY],threshold)
    require(len(profiles)==len(valid-preceding)==panel["units"],"Different risk set under reassignment")
    require(first is not None and first<=0 and now>=stop+windows[-1]-1,"Insufficient observed dates")
    counts=[Counter() for _ in range(count+1)]
    prefixes=[str(i).encode()+b"|" for i in range(1,count+1)]
    ties=multiple=0
    for uid,keys in profiles.items():
        def state(item):
            group,values=item.signature(split,windows,[threshold])
            return (group,*values[0][0],*values[0][1])
        if len(keys)==1:
            x=state(next(iter(keys.values())))
            for bucket in counts:
                bucket[x+x]+=1
            continue
        multiple+=1
        earliest=min(keys.values(),key=lambda x:(x.start,x.rank))
        ties+=int(sum(x.start==earliest.start for x in keys.values())>1)
        chronology=state(earliest)
        counts[0][state(min(keys.values(),key=lambda x:x.rank))+chronology]+=1
        for prefix,bucket in zip(prefixes,counts[1:],strict=True):
            head=prefix+uid+b"|"
            selected=min(keys,key=lambda k,h=head:sha256(h+k).digest())
            bucket[state(keys[selected])+chronology]+=1
    alternate=[[[*key,value] for key,value in sorted(rows.items())] for rows in counts]
    central=next(x for x in panel["scenarios"] if x["threshold"]==threshold and x["gap"]==gap)
    require(alternate[0]==central["cells"],"Independent enumeration changed the original assignments")
    return dict(name=panel["name"],days_prior=-first,prior=len(preceding),present=len(present),
                invalid=len(present-valid),candidates=len(valid),excluded=len(valid&preceding),
                blank_rows=blank,multiple=multiple,ties=ties,threshold=threshold,gap=gap,
                variants=alternate[1:])


def collect(cfg,base,obs,paths,hashes,count):
    require(type(count) is int and 1<=count<=64,"Choose one to 64 alternative ranks")
    panels=cfg["panels"]
    targets={name for spec in panels for name in spec["files"]}
    require(targets<=set(paths),"Supply all original files for the paired comparisons")
    for name in targets:
        file=Path(paths[name])
        ensure_unlinked(file)
        require(file.is_absolute() and file.name==name and digest_file(file)==hashes[name],
                "Use the same files for alternative assignments")
    rows=[]
    for spec,panel in zip(panels,obs["panels"][:-1],strict=True):
        source=base["observations"]
        old=next(x for x in source["samples"] if (spec["name"],spec["period"])==(x["name"],x["period"]))
        rows.append(screen_panel(spec,panel,source["cohorts"],paths,old["minutes"]//1440,count))
    return rows


def risk_cells(m):
    a,b,c,d,moved=m
    full=100*((d+moved)/(c+d+moved)-b/(a+b)) if (c+d+moved) and (a+b) else None
    return [shift(m),full,100*(b+d+moved)/sum(m) if sum(m) else None]


def contrast(values):
    if None in values:
        return None
    return fsum((values[0],-values[1],-values[2],values[3]))


def components(raw,summary,j):
    weights=[c[-1] for c in raw]
    effects=[resampled_effect(raw,weights,5*j,v,y) for v,y in ((0,0),(1,0),(0,1),(1,1))]
    rows=summary["margins"][j]
    values=[[risk_cells(row) for row in g] for g in rows]
    def changes(stream,target):
        return contrast([group[h+2*stream][target] for group in values for h in range(2)])
    u,e,o,g=effects
    for i,t in enumerate((u,g)):
        test=changes(i,0)
        require((test is None and t is None) or
                (None not in (test,t) and abs(t-test)<1e-9),"Gap and cohort arithmetic disagree")
    change,exposure,outcome=difference(g,u),None,None
    if None not in effects:
        exposure=(change+e-o)/2
        outcome=(change+o-e)/2
        require(abs(exposure+outcome-summary["estimates"][j]["point"])<1e-9,"Components differ")
    return dict(shifts=[[group[h+2*i][0] for group in values for h in range(2)] for i in range(2)],
                C=[u,g], change=change, exposure=exposure,outcome=outcome,
                full=difference(changes(1,1),changes(0,1)),rate=difference(changes(1,2),changes(0,2)))


def report(cfg,base,obs,variants):
    raw_rows,paths,shifts,detail,losses,ranked,changes,ranges=[],[],[],[],[],[],[],[]
    assertions,notes=[],[]
    ns=len(variants[0]["variants"])
    counts=next(q["rows"] for q in base["support"] if q["title"]=="Selection sensitivity counts")
    for source,v,prior in zip(obs["panels"][:-1],variants,counts,strict=True):
        name=source["name"]
        require(name==v["name"]==prior[0] and ns==len(v["variants"])>0
                and v["candidates"]-v["excluded"]==source["units"]==int(prior[1])
                and v["present"]==v["invalid"]+v["candidates"] and v["excluded"]<=v["prior"],
                "Inconsistent entry denominators")
        raw_rows.append([name,v["days_prior"],v["present"],v["invalid"],v["candidates"],v["excluded"],
                         source["units"],v["multiple"]])
        paths.append([name,v["blank_rows"],v["prior"],v["ties"]])
        valid=int(prior[-1])
        ranges.append([name,valid,3000-valid,*[1+round(q*(valid-1)) for q in (.025,.975)]])
        for row in source["scenarios"]:
            base_est=scenario(row["cells"],False)["estimates"]
            losses.append([name,row["threshold"],row["gap"],*[
                "NA" if x["change"] is None else f"{x['change']}/{x['missing']}"
                for x in (base_est[0],base_est[1],base_est[3])]])
        central=next(x for x in source["scenarios"] if x["threshold"]==v["threshold"] and x["gap"]==v["gap"])
        raw=central["cells"]
        total=scenario(raw,False)
        for j,rule in enumerate(("Ranked","First")):
            q=components(raw,total,j)
            for i,mode in enumerate(("All","Stop")):
                shifts.append([name,rule,mode,*[number(z) for z in q["shifts"][i]],number(q["C"][i])])
            changes.append([name,rule,*[number(q[key]) for key in ("change","exposure","outcome","full","rate")]])
            counts_equal=True
            for b,group in enumerate(total["margins"][j]):
                counts_equal &= group[2]==group[3]
                for h,days in enumerate(source["days"]):
                    old,new=group[h],group[h+2]
                    def outcome(x):
                        return x[1]+x[3]+x[4]
                    def high(x):
                        return sum(x[2:])
                    detail.append([name,rule,"AB"[b],days,outcome(old)-outcome(new),high(old),high(new),old[4],new[4]])
            if counts_equal:
                assertions.append(f"For {name} under {rule}, both stopped state distributions were identical between horizons within each cohort. Stopped C was zero, so J was the negative of continuous C.")
        for i,cells in enumerate(v["variants"],1):
            require(sum(x[-1] for x in cells)==source["units"],"Changed population under another rank")
            other=scenario(cells,False)
            require(other["margins"][1]==total["margins"][1],"Changed chronological comparator")
            x,y,_,pair=other["estimates"]
            robust=all(z["stable"] for z in (x,y,pair))
            smallest=min(other["high"][:2])
            passed=(robust and smallest>=cfg["minimum"] and x["point"]*y["point"]<0)
            ranked.append([name,i,smallest,number(x["point"]),number(y["point"]),number(pair["point"]),
                           "yes" if robust else "no","yes" if passed else "no"])
        notes.append(f"{name} 후보 {v['candidates']:,}개 중 이전 기록이 있는 {v['excluded']:,}개 제외")
    methods=[
        "We repeated the entry enumeration from the original files. An entry-period ID needs at least one nonempty session code. We ignored rows without ID. A prior event with ID disqualifies the ID even if its session code is missing. We used all available days before the entry start in the selected files. With no earlier days this is a first recorded appearance only. The other archives enter the literal overlap check, not the paired estimates.",
        f"For an exploratory assignment check we used {ns} additional deterministic ranks at the reference exposure and gap. Each prepended a decimal integer from one through {ns} and a vertical bar to the original hash input. We held the chronological choice including its tie rule fixed. Independently enumerating all eligible keys per ID reproduced the original paired cells. These alternatives test sensitivity to the particular rank. They are neither independent subjects nor a probability sample of linkage rules.",
        "For interpretation we allowed the stop to apply separately to views and to purchases. We recomputed Pre against the first retained purchase for each combination. If only views stop, a later purchase still counts. If only purchases stop, a later purchase cannot censor views. We averaged the incremental changes from each restriction over both orders of introduction. The two contributions sum to J. We also replaced the shift with the Full high-minus-low buyer percentage difference alone, then with the overall buyer percentage. Both alternatives keep the same cohort, horizon and stopping contrasts.",
        "Paired resampling is a conditional perturbation of the empirical ID distribution, with the cohort label kept as part of each record. It is separate from the exact finite-archive description. For n defined draws, the one-based ranks are one plus the nearest even-tie rounded value of q times (n minus one), for q equal to 0.025 or 0.975. S1 File reports the valid counts, omitted draws and ranks."
    ]
    return dict(methods=methods,results=assertions,checks=["Recounted the risk set with all keys and verified both assignments and the sum of the two restriction components."],
        audit=notes+[f"기준 설정에서 대체 순위 {ns}가지씩 대조했습니다."],
        tables=[
            table("Entry accounting for the paired archives",
                  ["Archive","Prior","Seen","No key","Eligible","Old","Kept","Multiple"],raw_rows,
                  "Prior counts calendar days of pre-entry observation. Seen counts distinct nonempty IDs in the entry intervals. Eligible excludes IDs with no key. Old counts eligible IDs observed before entry. Multiple counts retained IDs with more than one candidate key."),
            table("Tracing the change from cohort shifts",
                  ["Archive","Rule","Path","A short","A long","B short","B long","C"],shifts,
                  "A and B are earlier and later cohorts. All follows the key continuously. The four shifts and C are in percentage points. C is B long minus A long minus B short plus A short. Stop minus All in the final column gives J."),
            table("What changes when observation stops",
                  ["Archive","Rule","J","Views","Buyers","Full","Rate"],changes,
                  "Views and Buyers allocate J by averaging over the two orders of restriction. Full and Rate are corresponding contrasts for alternative outcomes, in percentage points. They do not sum to J."),
            table("Sensitivity to alternative deterministic ranks",
                  ["Archive","Rank","High","Ranked","First","D","Stable","Pass"],ranked,
                  "Reference thresholds, with the chronological key fixed. High, Stable and Pass use the same definitions as the grid. Estimates are in percentage points.")],
        supplement=[
            table("Buyers lost and high-exposure counts by horizon",
                  ["Archive","Rule","Group","Days","Lost","High U","High S","M U","M S"],detail,
                  "Lost counts buyers no longer classified as buyers after stopping. High counts all-view high exposure. M counts high buyers reaching the threshold at or after purchase. U and S mean continuous and stopped."),
            table("Single deletion sign losses and undefined counts",
                  ["Archive","Views","Days","Ranked","First","D"],losses,
                  "Each pair gives sign losses followed by undefined deletions. NA means the full contrast was undefined."),
            table("Entry audit",["Archive","Blank","Earlier","Ties"],paths,
                  "Blank counts entry rows without ID, Earlier counts distinct pre-entry IDs, and Ties counts retained IDs with multiple keys at the first timestamp."),
            table("Paired bootstrap diagnostics",["Archive","Defined","Omitted","Lower","Upper"],ranges,
                  "The last two columns give one-based ranks among defined draws.")])

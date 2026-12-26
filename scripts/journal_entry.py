"""Compare a whole-entry-period key choice to a timestamp-first choice on the same units."""
from collections import Counter
from datetime import datetime
import gzip
from hashlib import sha256
from pathlib import Path

import _study_stats as stats
import journal_followup
from journal_values import require, number, table, interval
import study_linkage as linkage
from study_replication import resolve_source

DAY=86400
NEVER=10**18


def panel(sample,values):
    matches=[p for p in values["samples"] if (p["name"],p["period"])==(sample["name"],sample["period"])]
    require(len(matches)==1,"Identify a recorded source and period")
    return matches[0]


def validate(cfg,reg,source,root):
    require(set(cfg)=={"panels"} and 1<=len(cfg["panels"])<=20,"Select original or entrant samples")
    files=[]
    for sample in cfg["panels"]:
        require(set(sample)=={"name","period","files"} and sample["period"] in ("Original","Holdout")
                and isinstance(sample["files"],list) and sample["files"],"Select the original event files")
        panel(sample,source["values"])
        if sample["period"]=="Holdout":
            require(source["values"]["matches"]==0,
                    "For a comparison with matching prior IDs, rerun the disjoint cohort design first")
        files.extend(sample["files"])
    panels=[(p["name"],p["period"]) for p in cfg["panels"]]
    require(len(set(panels))==len(panels),"Repeated source and period")
    return journal_followup.file_map(Path(reg["plan"]["config"]["plan"]).parent,files)


def settings(cfg):
    return [dict(name=x["name"],period=x["period"],file_count=len(x["files"])) for x in cfg["panels"]]


def mark(row,split,windows):
    start,_,_,_,purchase,crossing,cutoff,_=row
    def state(t):
        return 2*int(crossing<t)+int(purchase<t)+int(purchase<=crossing<t)
    return (int(start>=split),*[state(start+w) for w in windows],*[state(min(cutoff,start+w)) for w in windows])


def scan(folder,spec,base,cohorts):
    origin,boundary,end=map(datetime.fromisoformat,base["boundaries"])
    split,stop=(boundary-origin).days*DAY,(end-origin).days*DAY
    windows=[n*DAY for n in base["days"]]
    gap=60*base["minutes"]
    view=cohorts["view"].encode()
    event=cohorts["outcome"].encode()
    people={}
    seen=set()
    coverage=set()
    last=None
    now=-NEVER
    for filename in spec["files"]:
        file=resolve_source(folder,filename)
        opener=gzip.open if filename.endswith(".gz") else open
        with opener(file,"rb") as f:
            header=f.readline().strip().split(b",")
            require(header[:2]==[b"event_time",b"event_type"] and header[-2:]==[b"user_id",b"user_session"],
                    "Expected UTC events with ID and key")
            for line in f:
                if b'"' in line or line[19:24]!=b" UTC," or line.count(b",")!=len(header)-1:
                    raise ValueError("Expected normalized CSV")
                if last!=line[:19]:
                    last=line[:19]
                    current=int((datetime.fromisoformat(last.decode("ascii"))-origin).total_seconds())
                    require(current>=now,"Not time ordered")
                    now=current
                    coverage.add(now//DAY)
                _,uid,key=line.rstrip(b"\r\n").rsplit(b",",2)
                if not uid:
                    continue
                if now<0:
                    require(spec["period"]=="Holdout","Unexpected earlier observations")
                    seen.add(uid)
                    continue
                if not key or uid in seen:
                    continue
                if b"|" in uid or b"|" in key:
                    raise ValueError("Ambiguous key")
                pair=people.get(uid)
                if pair is None:
                    if now>=stop:
                        continue
                    row=[now,key,sha256(uid+b"|"+key).digest(),0,NEVER,NEVER,NEVER,now]
                    pair=people[uid]=[row,row]
                elif key!=pair[0][1] and now<stop:
                    rank=sha256(uid+b"|"+key).digest()
                    if rank<pair[0][2]:
                        # A displaced key cannot regain the minimum. An equal-time tie uses that same rank.
                        pair[0]=[now,key,rank,0,NEVER,NEVER,NEVER,now]
                        if now==pair[1][0]:
                            pair[1]=pair[0]
                action=line[24:line.index(b",",24)]
                for j,row in enumerate(pair):
                    if row[1]!=key or (j and row is pair[0]):
                        continue
                    if now-row[7]>=gap and row[6]==NEVER:
                        row[6]=now
                    row[7]=now
                    if action==view:
                        row[3]+=1
                        if row[3]==cohorts["threshold"]:
                            row[5]=now
                    elif action==event and row[4]==NEVER:
                        row[4]=now
    require(now>=stop+windows[1]-1 and set(range((stop+windows[1])//DAY))<=coverage,
            "Incomplete follow-up coverage")
    cells=Counter()
    gaps=[0,0]
    switched=0
    for old,first in people.values():
        u=mark(old,split,windows)
        v=mark(first,split,windows)
        require(u[0]>=v[0] and old[0]>=first[0],"Earliest entry moved later")
        cells[u+v]+=1
        switched+=old[1]!=first[1]
        for i,r in enumerate((old,first)):
            gaps[i]+=r[6]<r[0]+windows[1]
    return dict(name=spec["name"],period=spec["period"],cells=[[*k,n] for k,n in sorted(cells.items())],
                gaps=gaps,switched=switched)


def measure(cfg,reg,source,root):
    folder=Path(reg["plan"]["config"]["plan"]).parent
    data=source["values"]
    return [scan(folder,item,panel(item,data),data["cohorts"]) for item in cfg["panels"]]


def contrast(counts):
    original,limited=Counter(),Counter()
    for (g,s,t,u,v),n in counts.items():
        original[g,s,t]+=n
        limited[g,u,v]+=n
    return linkage.compare([[*k,n] for k,n in counts.items()],original,limited,bootstrap=False)["delta"]


def delta(strata,offset):
    u,g=Counter(),Counter()
    for k,n in strata[0].items():
        m,s,t,a,b=k[offset:offset+5]
        u[m,s,t]+=n
        g[m,a,b]+=n
    return stats.fast_c(stats.cohort_strata(g))-stats.fast_c(stats.cohort_strata(u))


def analyze(cfg,reg,source,values):
    rows,detail,paired,summary,notes,checks=[],[],[],[],[],[]
    for item,data in zip(cfg["panels"],values,strict=True):
        base=panel(item,source["values"])
        require((data["name"],data["period"])==(base["name"],base["period"]) and data["gaps"][0]==base["gaps"],
                "Original source or qualifying gap counts differ")
        joint=Counter({tuple(r[:-1]):r[-1] for r in data["cells"]})
        require(len(joint)==len(data["cells"]) and all(len(t)==10 and type(n) is int and n>0 for t,n in joint.items()),
                "Invalid paired entry counts")
        old,new=Counter(),Counter()
        moved=0
        for t,n in joint.items():
            old[t[:5]]+=n
            new[t[5:]]+=n
            moved+=(t[0]!=t[5])*n
            paired.append([base["name"],*t,n])
        require(old==Counter({tuple(r[:-1]):r[-1] for r in base["pairs"]}) and moved<=data["switched"]<=joint.total(),
                "Whole-period key selection failed to reproduce the earlier observations")
        earlier,first=contrast(old),contrast(new)
        diff=None if first is None or earlier is None else first-earlier
        def effect(x):
            return delta(x,5)-delta(x,0)
        boot=None
        if diff is not None:
            require(abs(effect([joint])-diff)<1e-8,"Paired and marginal selection effects disagree")
            boot=stats.resample([joint],effect)
        name=base["name"]
        rows.append([name,data["switched"],moved,number(earlier),number(first),number(diff),interval(boot)])
        detail.append([name,joint.total(),*data["gaps"],len(joint),boot["valid"] if boot else 0])
        if earlier is None or first is None or not earlier or not first:
            status="uninformative"
        else:
            status="retained" if first*earlier>0 else "reversed"
        summary.append(f"{name} ({number(earlier)} to {number(first)})")
        checks.append(f"All reference cells matched for {name}. Direction {status}.")
        notes.append(f"{name} · 최초 키로 변경 {data['switched']:,}건 · B에서 A로 {moved:,}건 · 차이 {number(diff)}%p")
    return dict(public=values,
            abstract="Choosing the earliest key changed the signed estimates in percentage points for "+
                     " and ".join(summary)+"." if len(rows)<=2 else "",
            methods=[
                "In a sensitivity analysis of key selection, we retained the same eligible IDs and chose each "
                "ID's first eligible key by entry time. For simultaneous starts we selected the smallest "
                "digest. Entry time, cohort, gap and outcomes were then recomputed on that key. We first "
                "reproduced every joint state count under the original selection on the same input files.",
                "We subtracted the original J from J with earliest entry. Because a change of key can move "
                "an ID from B to A, we resampled whole IDs jointly across both cohorts within a source. "
                "We applied the same draw count, seed, cell ordering and percentile convention as before, "
                "sorting on the original tuple and then the earliest tuple, each including cohort first. "
                "Resampling describes variation conditional on eligible IDs. It cannot remove selection bias."],
            tables=[table("Sensitivity to choosing the first eligible key",
                          ["Source","Changed","B to A","Original","First","Diff.","Paired 95%"],rows,
                          "Changed counts IDs with a different key. B to A counts earlier cohort assignments. "
                          "The J estimates and the difference First minus Original are in percentage points. "
                          "The paired range is for that difference. NA means an undefined contrast.")],
            results=["Moving the selected entry earlier could change cohort membership only from B to A. "
                     "S1 File reports the resulting gap counts and the number of defined resamples."],
            supplement=[table("Selection sensitivity counts",["Source","IDs","Original gaps","First gaps",
                              "Joint cells","Valid draws"],detail,"The two samples contain the same eligible units."),
                        table("Paired key selection",["Source","Group","U1","U2","G1","G2","New group","U1 new",
                              "U2 new","G1 new","G2 new","N"],paired,
                              "Groups 0 and 1 encode A and B. The first tuple uses original selection and the "
                              "second uses the first key. State and horizon conventions are unchanged.")],
            checks=checks,audit=notes)

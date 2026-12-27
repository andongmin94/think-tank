"""Enumerate alternative rankings on the same opportunity-eligible cohort in each source."""
from collections import Counter
from datetime import datetime
import gzip
from hashlib import sha256
from pathlib import Path

from _publication_files import digest_file, ensure_unlinked
from journal_gaps import History
from journal_opportunity import DAY, Entry
from journal_values import require


def alternatives(spec,panel,paths,cohort,extra,blocked,external,grid=None):
    start,mid,end = map(datetime.fromisoformat,panel["boundaries"])
    split,stop = (mid-start).days*DAY,(end-start).days*DAY
    gap,length = extra["gap"]*DAY,extra["opportunity"]*DAY
    if grid:
        spans,thresholds,gaps = grid
        limits = [d*DAY for d in gaps]
        maximum = max(thresholds)
        gap_index = gaps.index(extra["gap"])
        threshold_index = thresholds.index(extra["threshold"])
    windows = [d*DAY for d in panel["days"]]
    actions = {cohort["view"].encode():1,cohort["outcome"].encode():2}
    earlier,rejected,profiles,seen = set(),set(),{},set()
    stamp,now,rows = None,-10**15,0
    for file in spec["files"]:
        opener = gzip.open if file.endswith(".gz") else open
        with opener(paths[file],"rb") as f:
            head = next(f).strip().split(b",")
            require(head[:2]==[b"event_time",b"event_type"] and head[-2:]==[b"user_id",b"user_session"],
                    "Expected UTC time, event, ID and key")
            for line in f:
                rows += 1
                if stamp != line[:19]:
                    stamp = line[:19]
                    at = int((datetime.fromisoformat(stamp.decode("ascii"))-start).total_seconds())
                    require(at>=now,"Unordered event archive")
                    now = at
                _,uid,key = line.rstrip(b"\r\n").rsplit(b",",2)
                if not uid:
                    continue
                if now<0:
                    earlier.add(uid)
                    continue
                if not key:
                    continue
                group = profiles.get(uid)
                if now<stop:
                    if uid in earlier or uid in rejected or (external and uid in blocked):
                        continue
                    if group is None:
                        seen.add(uid)
                        if now+length>(split if now<split else stop):
                            rejected.add(uid)
                            continue
                        group = profiles[uid] = {}
                    if key not in group:
                        rank = sha256(uid+b"|"+key).digest()
                        group[key] = History(now,key,rank,limits) if grid else Entry(key,rank,now)
                if group is None:
                    continue
                item = group.get(key)
                if item is not None and now<item.start+windows[-1]:
                    action = actions.get(line[24:line.index(b",",24)],0)
                    if grid:
                        item.record(now,action,limits,maximum)
                    else:
                        item.add(now,action,gap,extra["threshold"])
    require(rows==panel["rows"] and len(seen)==panel["units"] and len(profiles)+len(rejected)==len(seen),
            "Changed paired entrant sample")
    if not external:
        blocked.update(seen)
    prefixes = [str(n).encode()+b"|" for n in range(1,extra["ranks"]+1)]
    counts = [Counter() for _ in range(1+len(prefixes))]
    def anchor(item):
        if not grid:
            return item.state(split,windows,False)
        group,data = item.signature(split,windows,[extra["threshold"]])
        return (group,*data[0][0],*data[0][gap_index+1])
    if grid:
        signatures = Counter()
        switches = [0]*(len(spans)+1)
    for uid,group in profiles.items():
        first = min(group.values(),key=lambda x:(x.start,x.rank))
        if grid:
            selected = [min(group.values(),key=lambda x:x.rank),first]
            selected.extend(min((v for v in group.values() if v.start<first.start+d*DAY),
                                key=lambda v:v.rank) for d in spans)
            cached = {v:v.signature(split,windows,thresholds) for v in set(selected)}
            signatures[tuple(cached[v] for v in selected)] += 1
            for i,v in enumerate([selected[0],*selected[2:]]):
                switches[i] += v is not first
            g,states = cached[first]
            initial = g,*states[threshold_index][0],*states[threshold_index][gap_index+1]
        else:
            initial = anchor(first)
        if len(group)==1:
            for counter in counts:
                counter[initial*3] += 1
            continue
        limit = first.start+length
        pool = [k for k,item in group.items() if item.start<limit]
        for j,counter in enumerate(counts):
            if j:
                prefix = prefixes[j-1]+uid+b"|"
                values = {k:sha256(prefix+k).digest() for k in group}
            else:
                values = {k:item.rank for k,item in group.items()}
            full = group[min(group,key=values.get)]
            short = group[min(pool,key=values.get)]
            counter[anchor(full)+initial+anchor(short)] += 1
    original = Counter()
    for flag,*r,n in panel["cells"]:
        if flag:
            original[tuple(r[:15])] += n
    require(original==counts[0] and all(c.total()==len(profiles) for c in counts),
            "Alternative enumeration changed eligible histories")
    result = dict(name=panel["name"],ranks=[[[*k,n] for k,n in sorted(c.items())] for c in counts[1:]])
    if grid:
        cells = []
        for j,t in enumerate(thresholds):
            for i,g in enumerate(gaps,1):
                joint = Counter()
                for group_states,n in signatures.items():
                    # The first cohort applies to every rule. Retain no person, key or exact time.
                    key = (group_states[1][0],*(v for _,data in group_states for part in
                           (data[j][0],data[j][i]) for v in part))
                    joint[key] += n
                cells.append(dict(views=t,gap=g,counts=[[*k,n] for k,n in sorted(joint.items())]))
        require(switches[0]==panel["switches"][1] and switches[-1]==panel["switches"][2]
                and switches[1:]==sorted(switches[1:]) and switches[-1]<=switches[0],
                "Unexpected change in shared candidate sets")
        result["grid"] = dict(name=panel["name"],eligible=len(profiles),switches=switches,cells=cells)
    return result


def verify_inputs(specs,paths,hashes):
    stamps = {}
    for spec in specs:
        for name in spec["files"]:
            file = Path(paths[name])
            ensure_unlinked(file)
            require(file.is_absolute() and file.name==name and digest_file(file)==hashes[name],"Data version changed")
            stamps[file] = (file.stat().st_size,file.stat().st_mtime_ns)
    return stamps


def collect(plan,previous,obs,paths,hashes,spans=None):
    cfg,extra = plan["config"],plan["challenge"]
    specs = [*cfg["panels"],extra["external"]]
    grid = None
    if spans is not None:
        require(isinstance(spans,list) and spans and all(type(d) is int and d>0 for d in spans)
                and spans==sorted(set(spans)) and spans[-1]==extra["opportunity"],
                "End the increasing entry durations at the common eligibility window")
        grid = (spans,cfg["thresholds"],cfg["gaps"])
    stamps = verify_inputs(specs,paths,hashes)
    blocked = set()
    panels = obs["challenge"]["panels"]
    output = [alternatives(s,p,paths,previous["observations"]["cohorts"],extra,blocked,i==len(specs)-1,grid)
              for i,(s,p) in enumerate(zip(specs,panels,strict=True))]
    require(all(stamp==(f.stat().st_size,f.stat().st_mtime_ns) for f,stamp in stamps.items()),
            "Input changed during assignment")
    return output

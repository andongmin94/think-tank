"""Recount nested event histories for crossed inactivity and exposure rules."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, UTC
import gzip
from hashlib import sha256
from io import TextIOWrapper
import sys
from zipfile import ZipFile

from journal_values import require

DAY = 86400
NEVER = 10**19


def inputs(cfg, previous):
    ext = cfg["external"]
    for key in ("gaps","thresholds"):
        require(cfg[key] == sorted(set(cfg[key])) and cfg[key]
                and all(type(v) is int and v > 0 for v in cfg[key]), "Use distinct positive thresholds")
    require(type(cfg["minimum"]) is int and cfg["minimum"] > 0 and len(ext["columns"]) == 3
            and len(set(ext["columns"])) == 3 and type(ext["scale"]) is int and ext["scale"] >= 1
            and 0 < ext["days"][0] < ext["days"][1] and len(ext["days"]) == 2
            and len(ext["boundaries"]) == 3 and ext["boundaries"] == sorted(set(ext["boundaries"])),
            "Check the pooled series definition")
    require(previous["observations"]["matches"] == 0, "Recount prior exclusions before varying the rules")
    return {ext["file"]:None}


class History:
    __slots__ = ("start","key","rank","views","purchase","gaps","last")

    def __init__(self,time,key,rank,gaps):
        self.start = self.last = time
        self.key, self.rank = key, rank
        self.views = []
        self.purchase = NEVER
        self.gaps = [NEVER]*len(gaps)

    def record(self, time, action, gaps, maximum):
        dt = time-self.last
        if dt >= gaps[0]:
            for i,limit in enumerate(gaps):
                if dt >= limit and self.gaps[i] == NEVER:
                    self.gaps[i] = time
        self.last = time
        if action == 1 and len(self.views) < maximum:
            self.views.append(time)
        if action == 2 and self.purchase == NEVER:
            self.purchase = time

    def signature(self, split, windows, thresholds):
        # Reduce times to ordinal states before pooling. No keys or event timestamps persist.
        pre = self.purchase
        states = []
        for t in thresholds:
            v = self.views[t-1] if len(self.views) >= t else NEVER
            def pair(cut, crossing=v):
                return tuple(2*int(crossing < edge)+int(pre < edge)+int(pre <= crossing < edge)
                             for edge in (min(self.start+w,cut) for w in windows))
            states.append((pair(NEVER),*[pair(g) for g in self.gaps]))
        return (int(self.start >= split), tuple(states))


def summarize(pairs, cfg, spec, scale=1, *, pooled=False):
    start,mid,_ = map(datetime.fromisoformat,spec["boundaries"])
    split = (mid-start).days*DAY*scale
    windows = [w*DAY*scale for w in spec["days"]]
    thresholds = cfg["thresholds"]
    counts = Counter()
    gaps = [[0,0] for _ in cfg["gaps"]]
    switched = 0
    for old,first in pairs:
        left = old.signature(split,windows,thresholds)
        right = left if old is first else first.signature(split,windows,thresholds)
        require(left[0] >= right[0] and old.start >= first.start, "The chronological entry moved later")
        counts[left,right] += 1
        switched += old is not first
        for i,cut in enumerate(old.gaps):
            gaps[i][0] += cut < old.start+windows[1]
            gaps[i][1] += first.gaps[i] < first.start+windows[1]
    scenarios = []
    for j,t in enumerate(thresholds):
        for i,g in enumerate(cfg["gaps"]):
            cells = Counter()
            for ((a,x),(b,y)),n in counts.items():
                key = (a,*x[j][0],*x[j][i+1])
                if not pooled:
                    key += (b,*y[j][0],*y[j][i+1])
                cells[key] += n
            scenarios.append(dict(threshold=t, gap=g, affected=gaps[i][:1 if pooled else 2],
                                  cells=[[*k,n] for k,n in sorted(cells.items())]))
    return dict(name=spec["name"], boundaries=spec["boundaries"], days=spec["days"], switched=switched,
                units=counts.total(), pooled=pooled, scenarios=scenarios)


def keyed(files, panel, base, cohort, cfg):
    start,_,end = map(datetime.fromisoformat,base["boundaries"])
    stop = (end-start).days*DAY
    follow = stop+max(base["days"])*DAY
    gaps = [x*DAY for x in cfg["gaps"]]
    maximum = max(cfg["thresholds"])
    events = {cohort["view"].encode():1,cohort["outcome"].encode():2}
    people, earlier, days = {}, set(), set()
    stamp = None
    now = -NEVER
    for name in panel["files"]:
        opener = gzip.open if name.endswith(".gz") else open
        with opener(files[name],"rb") as stream:
            header = next(stream).strip().split(b",")
            require(header[:2] == [b"event_time",b"event_type"] and header[-2:] == [b"user_id",b"user_session"],
                    "Select UTC events with ID and session key")
            for line in stream:
                if b'"' in line or line[19:24] != b" UTC," or line.count(b",") != len(header)-1:
                    raise ValueError("Use normalized time-ordered event files")
                if line[:19] != stamp:
                    stamp = line[:19]
                    at = int((datetime.fromisoformat(stamp.decode("ascii"))-start).total_seconds())
                    require(at >= now, "Unordered event input")
                    now = at
                    days.add(now//DAY)
                _,uid,key = line.rstrip(b"\r\n").rsplit(b",",2)
                if not uid:
                    continue
                if now < 0:
                    require(panel["period"] == "Holdout", "Unexpected pre-entry events")
                    earlier.add(uid)
                    continue
                if not key or uid in earlier:
                    continue
                pair = people.get(uid)
                if pair is None:
                    if now >= stop:
                        continue
                    item = History(now,key,sha256(uid+b"|"+key).digest(),gaps)
                    pair = people[uid] = [item,item]
                elif key != pair[0].key and now < stop:
                    rank = sha256(uid+b"|"+key).digest()
                    if rank < pair[0].rank:
                        pair[0] = History(now,key,rank,gaps)
                        if now == pair[1].start:
                            pair[1] = pair[0]
                action = events.get(line[24:line.index(b",",24)],0)
                if key == pair[0].key:
                    pair[0].record(now,action,gaps,maximum)
                if pair[1] is not pair[0] and key == pair[1].key:
                    pair[1].record(now,action,gaps,maximum)
    require(now >= follow-1 and set(range(follow//DAY)) <= days, "Incomplete event follow-up")
    return summarize(people.values(),cfg,base)


def pooled(path, cfg, cohort, exclude=()):
    spec = cfg["external"]
    scale = spec["scale"]
    start,_,stop = [int(datetime.fromisoformat(t).replace(tzinfo=UTC).timestamp())*scale
                    for t in spec["boundaries"]]
    unit = scale*DAY
    end = stop+max(spec["days"])*unit
    gaps = [x*unit for x in cfg["gaps"]]
    maximum = max(cfg["thresholds"])
    labels = spec.get("events", {key:cohort[key] for key in ("view","outcome")})
    events = {labels["view"]:1,labels["outcome"]:2}
    require(len(events) == 2, "Distinguish the two event types")
    observed = Counter()
    groups,coverage = defaultdict(list),set()
    low,high,n = NEVER,-NEVER,0
    with ZipFile(path) as z, z.open(spec["member"]) as source, TextIOWrapper(source,encoding="utf-8-sig",newline="") as stream:
        reader = csv.reader(stream,strict=True)
        header = next(reader)
        t,u,e = (header.index(k) for k in spec["columns"])
        for row in reader:
            require(len(row) == len(header) and row[u], "Check event columns and ID availability")
            uid = row[u].encode()
            if uid in exclude:
                continue
            at = int(row[t])
            action = events.get(row[e],0)
            observed[action] += 1
            groups[uid].append((at,action))
            coverage.add((at-start)//unit)
            low,high,n = min(low,at),max(high,at),n+1
    require(observed[1] and observed[2], "Check the external view and outcome event labels")
    require(low <= start and high >= end-1 and set(range((end-start)//unit)) <= coverage,
            "The pooled series does not cover the required observation days")
    totals = Counter()
    def rows():
        for sequence in groups.values():
            sequence.sort()
            first = sequence[0][0]
            if first < start or first >= stop:
                totals["prior" if first < start else "later"] += 1
                continue
            row = History(first-start,None,None,gaps)
            for time,event in sequence:
                row.record(time-start,event,gaps,maximum)
            yield row,row
    result = summarize(rows(),cfg,spec,scale,pooled=True)
    result.update(start_day=low//unit, end_day=high//unit, event_count=n, visitors=len(groups),
                  excluded_before=totals["prior"], excluded_after=totals["later"],
                  views=observed[1], outcomes=observed[2])
    return result,set(groups)


def overlap(path, ids):
    """Return aggregate literal matches and observed calendar days, never a cross-site identity map."""
    hits = set()
    earliest, latest = b"9999-12-31",b"0000-00-00"
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path,"rb") as f:
        header = f.readline().strip().split(b",")
        if b"user_pseudo_id" in header:
            u,t = header.index(b"user_pseudo_id"),header.index(b"event_timestamp")
            with TextIOWrapper(f,encoding="utf8",newline="") as stream:
                lower,upper = NEVER,-NEVER
                for row in csv.reader(stream):
                    if row[u] == "user_pseudo_id":
                        continue
                    uid = row[u].strip().encode()
                    if uid in ids:
                        hits.add(uid)
                    at = int(row[t])//1_000_000//DAY
                    lower,upper = min(lower,at),max(upper,at)
                return hits,lower,upper
        require(header[-2:] == [b"user_id",b"user_session"], "Unrecognized link fields")
        for line in f:
            uid = line.rsplit(b",",2)[-2]
            if uid in ids:
                hits.add(uid)
            day = line[:10]
            if day < earliest:
                earliest = day
            if day > latest:
                latest = day
    return (hits, *[int(datetime.fromisoformat(d.decode()).replace(tzinfo=UTC).timestamp())//DAY
                    for d in (earliest,latest)])


def collect(cfg, previous, files):
    cohort = previous["observations"]["cohorts"]
    result = []
    for panel,stored in zip(cfg["panels"],previous["followup"]["observations"],strict=True):
        base = next(x for x in previous["observations"]["samples"]
                    if (x["name"],x["period"]) == (panel["name"],panel["period"]))
        print("Recounting",base["name"],file=sys.stderr,flush=True)
        item = keyed(files,panel,base,cohort,cfg)
        anchor = next(x for x in item["scenarios"] if x["threshold"] == cohort["threshold"]
                      and x["gap"]*1440 == base["minutes"])
        require(anchor["cells"] == stored["cells"] and anchor["affected"] == stored["gaps"]
                and item["switched"] == stored["switched"], "The paired reference panel changed")
        result.append(item)
    external = cfg["external"]["file"]
    extra, ids = pooled(files[external],cfg,cohort)
    collisions = set()
    audit = []
    for name,path in sorted(files.items()):
        if name != external:
            hits,lo,hi = overlap(path,ids)
            collisions.update(hits)
            audit.append([name,lo,hi,len(hits)])
            print("Checked source",len(audit),file=sys.stderr,flush=True)
    records = dict(panels=[*result,extra], overlaps=len(collisions), archives=audit)
    if collisions:
        filtered,kept = pooled(files[external],cfg,cohort,collisions)
        require(not kept.intersection(collisions) and len(kept)+len(collisions)==len(ids),
                "Inconsistent exclusion of common codes")
        records["disjoint"] = filtered
    return records

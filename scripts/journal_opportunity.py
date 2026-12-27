"""Compare entry policies with equal time to enter. Persist only joint ordinal counts."""
from collections import Counter
from datetime import datetime
import gzip
from hashlib import sha256

from journal_gaps import DAY, NEVER
from journal_values import require


def validate(cfg, extra, data):
    panel = extra["external"]
    dates = list(map(datetime.fromisoformat, panel["boundaries"]))
    require(len(dates) == 3 and dates == sorted(set(dates)) and all(d.isoformat()[:10] == s
            for d, s in zip(dates, panel["boundaries"], strict=True)), "Use three distinct UTC dates")
    require(all(type(extra[k]) is int and extra[k] > 0 for k in ("gap", "threshold", "opportunity", "ranks"))
            and extra["gap"] in cfg["gaps"] and extra["threshold"] in cfg["thresholds"]
            and min((b-a).days for a,b in zip(dates[:-1],dates[1:],strict=True)) >= extra["opportunity"]
            and 1 <= extra["ranks"] <= 64, "Keep a common anchor and a complete entry opportunity")
    names = panel["files"]
    require(names and len(set(names)) == len(names) and set(names) <= set(data)
            and not any(set(names).intersection(row["files"]) for row in cfg["panels"]),
            "Choose an additional keyed source with distinct recorded files")


class Entry:
    __slots__ = ("key","rank","start","last","outcome","cut","hits","unique","cross","capped","viewed")

    def __init__(self, key, rank, now):
        self.key, self.rank, self.start, self.last = key, rank, now, now
        self.hits = self.unique = 0
        self.cross = self.capped = self.viewed = self.outcome = self.cut = NEVER

    def add(self, now, action, gap, threshold):
        if self.cut == NEVER and now-self.last >= gap:
            self.cut = now
        self.last = now
        if action == 2 and self.outcome == NEVER:
            self.outcome = now
        if action == 1:
            self.hits += 1
            if self.hits == threshold:
                self.cross = now
            if self.viewed != now:
                self.viewed = now
                self.unique += 1
                if self.unique == threshold:
                    self.capped = now

    def state(self, split, windows, cap):
        crossing = self.capped if cap else self.cross
        def category(end):
            return int(self.outcome < end) + 2*int(crossing < end) + int(self.outcome <= crossing < end)
        return (int(self.start >= split), *(category(min(self.start+w,cut))
                for cut in (NEVER,self.cut) for w in windows))


def assign(entries, uid, key, now, stop, span):
    """Keep the smallest ranks over the full period, first timestamp and fixed opportunity."""
    current = entries.get(uid)
    if now >= stop:
        return current
    if current is None:
        entry = Entry(key, sha256(uid+b"|"+key).digest(), now)
        entries[uid] = [entry]*3
        return entries[uid]
    full, first, short = current
    if full.key == key:
        return current
    rank = sha256(uid+b"|"+key).digest()
    use = (rank < full.rank, first.start == now and rank < first.rank,
           now < first.start + span and rank < short.rank)
    if any(use):
        entry = Entry(key, rank, now)
        for j, take in enumerate(use):
            if take:
                current[j] = entry
    return current


def recount(spec, panel, files, cohort, extra, blocked, *, external):
    first, mid, last = map(datetime.fromisoformat, panel["boundaries"])
    split, stop = (mid-first).days*DAY, (last-first).days*DAY
    span, gap = extra["opportunity"]*DAY, extra["gap"]*DAY
    windows = [w*DAY for w in panel["days"]]
    types = {cohort["view"].encode():1, cohort["outcome"].encode():2}
    entries, seen, earlier, days = {}, set(), set(), set()
    stamp, now, rows = None, -NEVER, 0
    for name in spec["files"]:
        opener = gzip.open if name.endswith(".gz") else open
        with opener(files[name], "rb") as stream:
            header = next(stream).strip().split(b",")
            require(header[:2] == [b"event_time",b"event_type"] and header[-2:] == [b"user_id",b"user_session"],
                    "Use ordered UTC events with session codes")
            for line in stream:
                rows += 1
                if line[19:24] != b" UTC," or b'"' in line or line.count(b",") != len(header)-1:
                    raise ValueError(f"Unexpected event format in {name} at cumulative row {rows}")
                if line[:19] != stamp:
                    stamp = line[:19]
                    at = int((datetime.fromisoformat(stamp.decode("ascii"))-first).total_seconds())
                    require(at >= now, f"Events out of order in {name} at cumulative row {rows}")
                    now = at
                    days.add(now//DAY)
                _, uid, key = line.rstrip(b"\r\n").rsplit(b",",2)
                if not uid:
                    continue
                if now < 0:
                    earlier.add(uid)
                    continue
                if not key:
                    continue
                if now < stop:
                    seen.add(uid)
                    if uid in earlier or (external and uid in blocked):
                        continue
                    if b"|" in key or b"|" in uid:
                        raise ValueError("Ambiguous key encoding")
                selected = assign(entries,uid,key,now,stop,span)
                if selected is None:
                    continue
                a, b, c = selected
                action = types.get(line[24:line.index(b",",24)],0)
                if a.key == key and now < a.start+windows[-1]:
                    a.add(now,action,gap,extra["threshold"])
                if b is not a and b.key == key and now < b.start+windows[-1]:
                    b.add(now,action,gap,extra["threshold"])
                if c is not a and c is not b and c.key == key and now < c.start+windows[-1]:
                    c.add(now,action,gap,extra["threshold"])
    require(now >= stop+windows[-1]-1 and set(range(min(0,min(days)),(stop+windows[-1])//DAY)) <= days,
            "Missing entry, lookback or follow-up dates")
    prior_count = len(seen & earlier)
    earlier.clear()
    excluded = len(seen) - prior_count - len(entries)
    require(excluded >= 0 and (external or excluded == 0), "Inconsistent exclusions")
    if external:
        require(not blocked.intersection(entries), "A selected code occurs in the earlier panels")
    else:
        blocked.update(entries)
    cells, identity = Counter(), Counter()
    switches = [0]*3
    gaps = [0]*3
    for full, initial, limited in entries.values():
        complete = initial.start+span <= (split if initial.start < split else stop)
        require(full.start >= initial.start and initial.start <= limited.start < initial.start+span
                and (not complete or (limited.start >= split) == (initial.start >= split)),
                "Unequal entry opportunity")
        identity[full.state(split,windows,False)+initial.state(split,windows,False)] += 1
        items = (full,initial,limited) if complete else (full,initial)
        signature = tuple(v for cap in (False,True) for item in items for v in item.state(split,windows,cap))
        cells[(int(complete),*signature)] += 1
        switches[0] += full.key != initial.key
        if complete:
            switches[1] += full.key != initial.key
            switches[2] += limited.key != initial.key
        for i,item in enumerate(items):
            gaps[i] += item.cut < item.start+windows[-1]
    if not external:
        anchor = next(r for r in panel["scenarios"] if r["threshold"] == extra["threshold"]
                      and r["gap"] == extra["gap"])
        require(anchor["cells"] == [[*key,n] for key,n in sorted(identity.items())]
                and len(entries) == panel["units"] and gaps[:2] == anchor["affected"],
                "Independent entry counts differ from the paired source")
    return dict(name=spec["name"], boundaries=panel["boundaries"], days=panel["days"], rows=rows,
                prior_days=-min(days), eligible=len(seen), prior=prior_count, common=excluded,
                units=len(entries), switches=switches, gaps=gaps, cells=[[*k,n] for k,n in sorted(cells.items())])


def collect(cfg, extra, base, files, observations):
    validate(cfg, extra, files)
    cohort, blocked = base["observations"]["cohorts"], set()
    reference = observations["panels"][:-1]
    output = [recount(s,p,files,cohort,extra,blocked,external=False)
              for s,p in zip(cfg["panels"],reference,strict=True)]
    spec = extra["external"]
    panel = dict(spec, days=reference[0]["days"])
    require(all(x["days"] == panel["days"] for x in reference), "Match the follow-up horizons")
    output.append(recount(spec,panel,files,cohort,extra,blocked,external=True))
    return dict(panels=output, distinct_reference_codes=len(blocked))

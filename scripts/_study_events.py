"""Independent log reduction for the common study workflow, including within-key gap checks."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
import gzip
import hashlib
from pathlib import Path
import statistics
import sys

from _publication_files import digest_file, ensure_unlinked
from event_prepare import DAY, NEVER, check_plan, encode


def validate(plan):
    check_plan(plan["data"])
    gaps = plan["gaps_minutes"]
    if (not isinstance(gaps, list) or not 2 <= len(gaps) <= 12
            or any(type(v) is not int or not 1 <= v <= 5256000 for v in gaps) or gaps != sorted(set(gaps))):
        raise ValueError("Provide two to twelve increasing inactivity limits in minutes")
    if "history" in plan:
        History(plan)


class History:
    """Restart at a later date. Follow the first observed key per unit, with or without a clean lookback."""

    def __init__(self, plan):
        data, check = plan["data"], plan["history"]
        if (not isinstance(check, dict) or set(check) - {"boundaries", "lookback_days", "context"}
                or not isinstance(check.get("boundaries"), list) or len(check["boundaries"]) != 3
                or type(check.get("lookback_days")) is not int or check["lookback_days"] < 1
                or not isinstance(check.get("context", ""), str)):
            raise ValueError("Specify a later three-date window, positive lookback_days and optional context column")
        origin = datetime.fromisoformat(data["boundaries"][0])
        dates = [datetime.fromisoformat(v) for v in check["boundaries"]]
        self.start, self.split, self.end = [(date-origin).days*DAY for date in dates]
        self.back = check["lookback_days"]*DAY
        if (any(date.date().isoformat() != v for date, v in zip(dates, check["boundaries"], strict=True))
                or self.start < self.back or self.start >= self.split
                or self.split - self.start != self.end - self.split
                or dates[-1] > datetime.fromisoformat(data["boundaries"][-1])):
            raise ValueError("Require equal later cohorts with complete prior history inside the entry range")
        self.context = check.get("context", "")
        self.threshold = data["thresholds"][0]
        self.last, self.entries, self.before_second = {}, {}, {}
        self.second = -1

    def observe(self, user, session, now, action, view, purchase):
        if self.second != now:
            self.before_second.clear()
            self.second = now
        previous = self.last.get(user, -NEVER)
        if previous == now:
            previous = self.before_second[user]
        else:
            self.before_second[user] = previous
            self.last[user] = now
        if now < self.start:
            return previous
        unit = self.entries.get(user)
        if unit is None:
            if now >= self.end:
                return previous
            # Same origin and key in the unrestricted and history-screened analyses.
            unit = self.entries[user] = [now, session, 0, NEVER, NEVER, now - previous > self.back]
        if unit[1] == session:
            if action == view:
                unit[2] += 1
                if unit[2] == self.threshold:
                    unit[4] = now
            elif action == purchase and unit[3] == NEVER:
                unit[3] = now
        return previous

    def tables(self, windows):
        cells = Counter()
        for unit in self.entries.values():
            cells[(*states(unit, self.split, windows, unit[4]), int(unit[5]))] += 1
        self.entries.clear()
        self.last.clear()
        return encode(cells)


def scan(path, rows, origin, end, thresholds, actions, limits, previous, days, history=None):
    ensure_unlinked(path)
    stat = path.stat()
    checksum = digest_file(path)
    opener = gzip.open if path.suffix == ".gz" else open
    first = last_stamp = None
    events = missing = missing_outcomes = longest = 0
    view, purchase = actions
    stop = len(limits) + 6
    with opener(path, "rb") as stream:
        header = stream.readline().rstrip(b"\r\n").split(b",")
        if (len(set(header)) != len(header) or header[:2] != [b"event_time", b"event_type"]
                or header[-2:] != [b"user_id", b"user_session"]):
            raise ValueError("Expected distinct columns event_time,event_type,...,user_id,user_session")
        context = None
        if history and history.context:
            if history.context.encode() not in header[2:-2]:
                raise ValueError("Expected a context column distinct from time, action and identifiers")
            context = header.index(history.context.encode())
        for events, line in enumerate(stream, 1):
            fields = line.rstrip(b"\r\n").split(b",")
            if len(fields) != len(header) or b'"' in line:
                raise ValueError(f"Expected simple UTC CSV on row {events+1}")
            stamp, action = fields[0], fields[1]
            if stamp != last_stamp:
                if len(stamp) != 23 or not stamp.endswith(b" UTC"):
                    raise ValueError("Expected a UTC timestamp with second resolution")
                instant = datetime.fromisoformat(stamp[:19].decode("ascii"))
                now = int((instant - origin).total_seconds())
                if now < previous or instant.isoformat(" ").encode() != stamp[:19]:
                    raise ValueError("Expected chronological logs starting at the first boundary")
                if first is None:
                    first = now
                longest = max(longest, now - previous)
                days.add(now // DAY)
                last_stamp, previous = stamp, now
            user, session = fields[-2:]
            if not user or not session:
                missing += 1
                missing_outcomes += action == purchase
                continue
            if b"|" in user or b"|" in session:
                raise ValueError("Ambiguous key separator")
            if history:
                seen = history.observe(user, session, now, action, view, purchase)
                value = fields[context] if context is not None else b""
            key = user + b"|" + session
            record = rows.get(key)
            if record is None:
                if now >= end:
                    continue
                # start, last, views, purchase, largest gap, largest gap by primary crossing,
                # first event beyond each inactivity limit, then threshold crossing times
                record = rows[key] = [now, now, 0, NEVER, 0, 0] + [NEVER] * (len(limits) + len(thresholds))
                if history:
                    record.extend([b"", None, False])
            gap = now - record[1]
            if history and record[stop] == NEVER:
                # Keep only flags at the largest gap through the first threshold crossing.
                if gap > record[4]:
                    record[-2] = (value == record[-3]) if value and record[-3] else None
                    record[-1] = record[1] < seen < now
                record[-3] = value
            record[1] = now
            if gap > record[4]:
                record[4] = gap
                for i, limit in enumerate(limits, 6):
                    if gap >= limit and record[i] == NEVER:
                        record[i] = now
            if action == view:
                record[2] += 1
                cut = thresholds.get(record[2])
                if cut is not None:
                    record[stop + cut] = now
                    if cut == 0:
                        record[5] = record[4]
            elif action == purchase and record[3] == NEVER:
                record[3] = now
    if not events or path.stat().st_mtime_ns != stat.st_mtime_ns or path.stat().st_size != stat.st_size:
        raise ValueError("Empty or changing source")
    return dict(rows=events, missing=missing, missing_purchases=missing_outcomes, sha256=checksum,
                start=first, end=previous, longest=longest)


def states(r, split, windows, crossing, cutoff=NEVER):
    # Count membership from threshold and outcome times. The cutoff event is outside the episode.
    pair = [int(r[0] >= split)]
    for seconds in windows:
        until = min(cutoff, r[0] + seconds)
        bought = r[3] < until
        high = crossing < until
        pair.append(2 * high + bought + int(bought and high and r[3] <= crossing))
    return tuple(pair)


def reduce(folder, plan, src):
    data = plan["data"]
    validate(plan)
    origin, split, end = map(datetime.fromisoformat, data["boundaries"])
    split, end = (split - origin).days * DAY, (end - origin).days * DAY
    windows = [n * DAY for n in data["days"]]
    limits = [n * 60 for n in plan["gaps_minutes"]]
    thresholds = {v: j for j, v in enumerate(data["thresholds"])}
    actions = data["view"].encode(), data["purchase"].encode()
    rows, files, days = {}, [], set()
    history = History(plan) if "history" in plan else None
    previous = 0
    for filename in src["files"]:
        info = scan(Path(folder) / filename, rows, origin, end, thresholds, actions, limits, previous, days, history)
        files.append(info)
        previous = info["end"]
        print(f"{src['label']} {len(files)}/{len(src['files'])} ({info['rows']})", file=sys.stderr, flush=True)
    required = end + windows[1]
    if previous < required - 1 or set(range(required // DAY)) - days:
        raise ValueError("Observation window is incomplete or has an empty calendar day")
    base = len(limits) + 6
    extra = {}
    if history:
        extra["later"] = history.tables(windows)
        migration, continuity = Counter(), Counter()
    people = {}
    every, first = Counter(), Counter()
    for key, r in rows.items():
        user = key.split(b"|", 1)[0]
        rank = hashlib.sha256(key).digest()
        pair = states(r, split, windows, r[base])
        every[pair] += 1
        if user not in people:
            first[pair] += 1
            people[user] = [rank, r, [pair]]
        else:
            person = people[user]
            person[2].append(pair)
            if rank < person[0]:
                person[:2] = rank, r
    rows.clear()
    grids = [Counter() for _ in thresholds]
    restricted = [Counter() for _ in limits]
    spans = defaultdict(list)
    profiles = Counter()
    multiple = tied = 0
    latest = 0
    for _, r, options in people.values():
        latest = max(latest, r[0])
        multiple += len(options) > 1
        profiles[tuple(sorted(Counter(options).items()))] += 1
        for j, grid in enumerate(grids):
            grid[states(r, split, windows, r[base+j])] += 1
        m, a, b = states(r, split, windows, r[base])
        if history:
            migration[options[0][0], m] += 1
            if a <= 1 and b >= 2:
                continuity[a, b, -1 if r[-2] is None else int(r[-2]), int(r[-1])] += 1
        tied += r[base] == r[3] and r[3] < r[0] + windows[1]
        for j, cell in enumerate(restricted):
            _, x, y = states(r, split, windows, r[base], r[6+j])
            cell[m, a, b, x, y] += 1
        if a != b and a <= 1 and b >= 2:
            spans[a, b].append((r[5], r[base] - r[0], r[3] == r[base]))
    def utc(second):
        return (origin + timedelta(seconds=second)).isoformat(" ")
    for f in files:
        f.update(first=utc(f.pop("start")), last=utc(f.pop("end")))
    gaps = []
    for (a, b), group in sorted(spans.items()):
        pause, elapsed, ties = zip(*group, strict=True)
        gaps.append(dict(before=a, after=b, n=len(group), ties=sum(ties), median_seconds=statistics.median(pause),
                         min_seconds=min(pause), median_elapsed=statistics.median(elapsed),
                         interrupted=[sum(t >= limit for t in pause) for limit in limits]))
    if history:
        extra.update(migration=encode(migration), continuity=encode(continuity))
    return dict(files=files, selected=[encode(g) for g in grids], earliest=encode(first), every=encode(every), **extra,
                multiple=multiple, tied=tied, coverage_seconds=previous-latest, gaps=gaps,
                episodes=[encode(cell) for cell in restricted],
                profiles=[[[[*pair, times] for pair, times in choices], n] for choices, n in sorted(profiles.items())])

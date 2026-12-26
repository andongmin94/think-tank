"""Prepare paired purchase states from chronological UTC event files, without copying identifiers."""
from collections import Counter
from datetime import date, datetime
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys

from _publication_files import digest_file, ensure_unlinked
from autoresearch import lock_project, write_atomic
import research


DAY = 86400
NEVER = sys.maxsize


def check_plan(plan):
    if set(plan) != {"boundaries", "days", "thresholds", "sources", "references", "view", "purchase"}:
        raise ValueError("Expected boundaries, days, thresholds, sources, references, view and purchase")
    start, split, end = map(date.fromisoformat, plan["boundaries"])
    short, long = plan["days"]
    cuts = plan["thresholds"]
    if not (start < split < end and type(short) is type(long) is int and 0 < short < long <= 3650
            and isinstance(cuts, list) and 1 <= len(cuts) == len(set(cuts)) <= 10
            and all(type(k) is int and 0 < k <= 1000000 for k in cuts)):
        raise ValueError("Provide three increasing dates, two increasing days and unique positive thresholds")
    if plan["view"] == plan["purchase"] or any(not re.fullmatch(r"[\w-]{1,40}", plan[k], re.ASCII)
                                                for k in ("view", "purchase")):
        raise ValueError("Specify two distinct event names")
    sources = plan["sources"]
    if not isinstance(sources, list) or not 1 <= len(sources) <= 10:
        raise ValueError("Provide one to ten sources")
    files, labels = set(), set()
    for src in sources:
        if (set(src) != {"label", "files"} or not re.fullmatch(r"[\w][\w .-]{0,59}", src["label"])
                or src["label"].casefold() in labels or not isinstance(src["files"], list)
                or not 1 <= len(src["files"]) <= 120):
            raise ValueError("Use unique source labels and nonempty file lists")
        labels.add(src["label"].casefold())
        for name in src["files"]:
            if not re.fullmatch(r"[\w][\w .-]*\.csv(?:\.gz)?", name) or name.casefold() in files:
                raise ValueError("Each CSV or CSV.gz must be a distinct sibling of the plan")
            files.add(name.casefold())
    refs = plan["references"]
    if not isinstance(refs, list) or len(refs) > 30 or any(not isinstance(v, str) or not v.strip()
            or len(v) > 1200 or len(v.splitlines()) != 1 for v in refs):
        raise ValueError("Provide at most 30 single-line public reference notes")


def state(crossing, purchase, stop):
    if crossing >= stop:
        return int(purchase < stop)
    if purchase >= stop:
        return 2
    return 3 if crossing < purchase else 4


def scan(path, rows, origin, end, thresholds, view, purchase, previous):
    ensure_unlinked(path)
    before = path.stat()
    sha = digest_file(path)
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as stream:
        fields = stream.readline().rstrip(b"\r\n").split(b",")
        if fields[:2] != [b"event_time", b"event_type"] or fields[-2:] != [b"user_id", b"user_session"]:
            raise ValueError("Expected event_time,event_type,...,user_id,user_session")
        first = stamp = None
        now = previous
        missing = missing_sales = total = 0
        for total, line in enumerate(stream, 1):
            # Unquoted, single-line records. Skip product metadata without decoding or retaining it.
            if b'"' in line or line[19:24] != b" UTC," or line.count(b",") != len(fields) - 1:
                raise ValueError(f"Expected unquoted UTC CSV on row {total + 1}")
            if line[:19] != stamp:
                stamp = line[:19]
                instant = datetime.fromisoformat(stamp.decode("ascii"))
                if instant.isoformat(" ").encode() != stamp:
                    raise ValueError("Expected YYYY-MM-DD HH:MM:SS UTC")
                now = int((instant - origin).total_seconds())
                if now < previous:
                    raise ValueError("Files must be in chronological order starting at the first boundary")
                if first is None:
                    first = now
                previous = now
            action = line[24:line.index(b",", 24)]
            _, user, session = line.rstrip(b"\r\n").rsplit(b",", 2)
            if not user or not session:
                missing += 1
                missing_sales += action == purchase
                continue
            if b"|" in user or b"|" in session:
                raise ValueError("Identifiers must not contain a pipe")
            key = user + b"|" + session
            record = rows.get(key)
            if record is None:
                if now >= end:
                    continue
                record = rows[key] = [now, 0, NEVER] + [NEVER] * len(thresholds)
            if action == view:
                record[1] += 1
                idx = thresholds.get(record[1])
                if idx is not None:
                    record[idx] = now
            elif action == purchase and record[2] == NEVER:
                record[2] = now
        after = path.stat()
        if not total or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError("Empty or changing log")
    return dict(sha256=sha, rows=total, first_second=first, last_second=now, missing=missing,
                missing_purchases=missing_sales)


def encode(counter):
    return [[*key, n] for key, n in sorted(counter.items())]


def summarize(rows, split, seconds, cuts):
    people = {}
    every = Counter()
    for key, record in rows.items():
        who = key.partition(b"|")[0]
        rank = hashlib.sha256(key).digest()
        start, _, purchase, cross = record[:4]
        pair = (int(start >= split), *(state(cross, purchase, start + t) for t in seconds))
        every[pair] += 1
        person = people.get(who)
        if person is None:
            people[who] = [rank, record, [pair]]
        else:
            person[2].append(pair)
            if rank < person[0]:
                person[:2] = rank, record
    rows.clear()
    first, profiles = Counter(), Counter()
    grids = [Counter() for _ in cuts]
    for _, record, options in people.values():
        start, _, purchase = record[:3]
        first[options[0]] += 1
        for i, grid in enumerate(grids):
            grid[int(start >= split), *(state(record[i+3], purchase, start + t) for t in seconds)] += 1
        profiles[tuple(sorted(Counter(options).items()))] += 1
    return dict(selected=[encode(g) for g in grids], earliest=encode(first), every=encode(every),
                profiles=[[[[*pair, times] for pair, times in choices], n] for choices, n in sorted(profiles.items())])


def reduce_source(folder, src, plan):
    origin, split, end = map(datetime.fromisoformat, plan["boundaries"])
    split = (split - origin).days * DAY
    end = (end - origin).days * DAY
    seconds = [d * DAY for d in plan["days"]]
    cuts = {k: i + 3 for i, k in enumerate(plan["thresholds"])}
    rows, files = {}, []
    previous = 0
    for name in src["files"]:
        info = scan(folder / name, rows, origin, end, cuts, plan["view"].encode(), plan["purchase"].encode(), previous)
        previous = info["last_second"]
        files.append(info)
        print(f"{src['label']} {len(files)}/{len(src['files'])} ({info['rows']} events)", file=sys.stderr, flush=True)
    if files[0]["first_second"] >= DAY or previous < end + seconds[-1] - 1:
        raise ValueError("Logs must cover the first day and the entire final follow-up")
    return dict(files=files, **summarize(rows, split, seconds, cuts))


def prepare(project, path):
    ensure_unlinked(path)
    plan = json.loads(path.read_text(encoding="utf-8-sig"))
    check_plan(plan)
    target = project / "events" / "counts.json"
    ensure_unlinked(target)
    if target.exists():
        raise ValueError("This project already has event counts. Use a new project for a fresh reduction.")
    question = research.read_project(project / "research.json")["question"]
    code = digest_file(Path(__file__))
    sources = [reduce_source(path.parent, src, plan) for src in plan["sources"]]
    if code != digest_file(Path(__file__)) or plan != json.loads(path.read_text(encoding="utf-8-sig")):
        raise ValueError("Plan or reducer changed during preparation")
    if len({f["sha256"] for s in sources for f in s["files"]}) != sum(len(s["files"]) for s in sources):
        raise ValueError("Duplicate log contents")
    data = dict(version=1, plan=plan, question=question, reducer=code, sources=sources)
    target.parent.mkdir(exist_ok=True)
    write_atomic(target, json.dumps(data, ensure_ascii=False, allow_nan=False).encode(), new=True)
    return {"prepared": True, "rows": sum(f["rows"] for s in sources for f in s["files"])}


def locked(project):
    path = project / "research.json"
    ensure_unlinked(path)
    stream = path.open("rb")
    try:
        lock_project(stream)
    except Exception:
        stream.close()
        raise
    return stream


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--plan", type=Path, required=True)
    args = parser.parse_args()
    with locked(args.project):
        print(json.dumps(prepare(args.project, args.plan)))

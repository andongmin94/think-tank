"""Local, prespecified follow-up on disjoint input files and observation IDs."""
from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
from pathlib import Path
import sys

from _publication_files import digest_file, ensure_unlinked
from autoresearch import digest
from event_prepare import DAY, NEVER, encode
from events import read
import _event_analysis as event
import _study_stats as stats
import _study_units as units
from _study_events import states
import research
from study_prepare import write


def resolve_source(folder, filename):
    if not isinstance(filename, str) or not filename or Path(filename).name != filename or ":" in filename:
        raise ValueError("Expected a sibling data file")
    path = folder / filename
    ensure_unlinked(path)
    return path


def checked(path):
    record = read(path)
    signature = record.pop("sha256")
    if signature != digest(record):
        raise ValueError(f"Edited record: {path.name}")
    return dict(record, sha256=signature)


def baseline(reg):
    folder = Path(reg["spec"]["base"]) / "study"
    obs = checked(folder / "observations.json")
    if obs["sha256"] != reg["observations"]:
        raise ValueError("Different original observations")
    for name, expected in reg["files"].items():
        path = resolve_source(folder, name)
        if digest_file(path) != expected:
            raise ValueError(f"Original study changed: {name}")
    return folder, obs


def register(project, path):
    folder = project / "study"
    if folder.exists() and any(folder.iterdir()):
        raise ValueError("Register in an empty study")
    spec = read(path)
    if (set(spec) != {"base", "replication", "sources", "prediction", "references"}
            or not Path(spec["base"]).is_absolute() or not isinstance(spec["prediction"], str)
            or not spec["prediction"].isprintable() or not 1 <= len(spec["prediction"]) <= 900
            or not isinstance(spec["references"], list) or len(spec["references"]) > 16
            or any(not isinstance(v, str) or not v.isprintable() or len(v) > 600 for v in spec["references"])):
        raise ValueError("Provide a base project, replication design, sources, public prediction and references")
    base = Path(spec["base"]) / "study"
    obs = checked(base / "observations.json")
    analysis = checked(base / "analysis.json")
    if analysis["observations"] != obs["sha256"]:
        raise ValueError("Mismatched original study")
    plan, rule = obs["plan"], spec["replication"]
    data = dict(plan["data"], sources=spec["sources"])
    names = ["analysis.json", "literature.json"]
    if "history" in plan:
        names.append("counts.md")
    if plan["design"] == "events":
        from event_prepare import check_plan
        if set(rule) - {"secondary"} != {"boundaries", "gap_minutes"} or type(rule["gap_minutes"]) is not int:
            raise ValueError("Fix the entry windows and one inactivity rule before analysis")
        check_plan(dict(data, boundaries=rule["boundaries"]))
        dates = [datetime.fromisoformat(x) for x in rule["boundaries"]]
        last = max(datetime.fromisoformat(f["last"]) for src in obs["sources"] for f in src["files"])
        if (dates[0] <= last or dates[1]-dates[0] != dates[2]-dates[1]
                or not 0 < rule["gap_minutes"] < data["days"][1]*1440
                or any(t.date().isoformat() != v for t, v in zip(dates, rule["boundaries"], strict=True))):
            raise ValueError("Require strictly later equal entry windows and a gap shorter than follow-up")
        secondary = rule.get("secondary", {})
        labels = {v["label"] for v in spec["sources"]}
        if not isinstance(secondary, dict) or not set(secondary) <= labels:
            raise ValueError("Secondary schedules must identify named sources")
        for alt in secondary.values():
            if set(alt) != {"days", "boundaries"}:
                raise ValueError("Specify alternate horizons and entry dates")
            check_plan(dict(data, **alt))
            a, b, c = map(datetime.fromisoformat, alt["boundaries"])
            if a <= last or b-a != c-b or rule["gap_minutes"] >= alt["days"][1]*1440:
                raise ValueError("Secondary schedule overlaps earlier data or lacks comparable windows")
    else:
        if rule != {"unit_policy": "disjoint"}:
            raise ValueError("Independent measurements require disjoint unit IDs")
        units.validate(dict(plan, data=data))
    old = {f for src in plan["data"]["sources"] for f in src["files"]}
    if any(f in old for src in spec["sources"] for f in src["files"]):
        raise ValueError("Prior and follow-up inputs overlap")
    original = {}
    for name in names:
        original[name] = digest_file(resolve_source(base, name))
    entry = dict(spec=spec, observations=obs["sha256"], files=original, report_format="adaptive",
                 question=research.read_project(project / "research.json")["question"],
                 registered=datetime.now(timezone.utc).isoformat())
    entry["sha256"] = digest(entry)
    folder.mkdir(exist_ok=True)
    write(folder / "registration.json", entry)
    return entry


def source_ids(path, plan):
    opener = gzip.open if path.suffix == ".gz" else open
    if plan["design"] == "events":
        with opener(path, "rb") as stream:
            next(stream)
            for row in stream:
                uid = row.rsplit(b",", 2)[1]
                if uid:
                    yield uid
    else:
        with opener(path, "rt", encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                uid = row[plan["data"]["unit"]].strip()
                if uid:
                    yield uid


def original_ids(folder, obs):
    seen = set()
    for config, group in zip(obs["plan"]["data"]["sources"], obs["sources"], strict=True):
        for name, f in zip(config["files"], group["files"], strict=True):
            path = resolve_source(folder, name)
            before = path.stat()
            if digest_file(path) != f["sha256"]:
                raise ValueError("Original raw data no longer match")
            seen.update(source_ids(path, obs["plan"]))
            if path.stat().st_mtime_ns != before.st_mtime_ns or path.stat().st_size != before.st_size:
                raise ValueError("Original input changed during the scan")
        print(f"Checked prior IDs for {config['label']}", file=sys.stderr, flush=True)
    return seen


def event_sample(folder, cfg, data, rule, seen, *, count_gaps=False, starts=None, across=False,
                 collect=None, prefix=None):
    origin, split, end = map(datetime.fromisoformat, rule["boundaries"])
    split, end = (split-origin).days*DAY, (end-origin).days*DAY
    windows = [v*DAY for v in data["days"]]
    limit = rule["gap_minutes"]*60
    threshold = data["thresholds"][0]
    view, outcome = data["view"].encode(), data["purchase"].encode()
    chosen, overlap, days, files = {}, set(), set(), []
    now, previous = -1, None
    for name in cfg["files"]:
        path = resolve_source(folder, name)
        indexes = collect.get(name, ()) if collect else ()
        info = path.stat()
        checksum = digest_file(path)
        opener = gzip.open if name.endswith(".gz") else open
        missing = n = 0
        with opener(path, "rb") as stream:
            header = stream.readline().strip().split(b",")
            if (header[:2] != [b"event_time", b"event_type"] or header[-2:] != [b"user_id", b"user_session"]
                    or len(set(header)) != len(header)):
                raise ValueError("Expected the same normalized event columns")
            for n, line in enumerate(stream, 1):
                if (b'"' in line or line[19:24] != b" UTC," or line.count(b",") != len(header)-1):
                    raise ValueError(f"Invalid UTC CSV row {n+1}")
                if line[:19] != previous:
                    previous = line[:19]
                    stamp = datetime.fromisoformat(previous.decode("ascii"))
                    second = int((stamp-origin).total_seconds())
                    if (stamp.isoformat(" ").encode() != previous or
                            (second < 0 and prefix is None) or (days and second < now)):
                        raise ValueError("Expected ordered observations starting in the follow-up period")
                    now = second
                    days.add(now//DAY)
                _, uid, key = line.rstrip(b"\r\n").rsplit(b",", 2)
                if uid:
                    for index in indexes:
                        index.add(uid)
                    if now < 0:
                        prefix.add(uid)
                        continue
                if not uid or not key:
                    missing += 1
                    continue
                if b"|" in uid or b"|" in key:
                    raise ValueError("Ambiguous user or record key")
                if across:
                    # Keep the selected start time, then pool all keys on that same ID.
                    if uid not in starts or now < starts[uid]:
                        continue
                    key = b"*"
                unit = chosen.get(uid)
                if unit is None or unit[1] != key:
                    if now >= end:
                        continue
                    if uid in seen or (prefix is not None and uid in prefix):
                        overlap.add(uid)
                        continue
                    # A displaced key cannot become the minimum again.
                    rank = hashlib.sha256(uid+b"|"+key).digest()
                    if unit is not None and rank >= unit[7]:
                        continue
                    unit = chosen[uid] = [now, key, 0, NEVER, NEVER, NEVER, now, rank]
                if now-unit[6] >= limit and unit[5] == NEVER:
                    unit[5] = now
                unit[6] = now
                action = line[24:line.index(b",", 24)]
                if action == view:
                    unit[2] += 1
                    if unit[2] == threshold:
                        unit[4] = now
                elif action == outcome and unit[3] == NEVER:
                    unit[3] = now
        if not n or info.st_mtime_ns != path.stat().st_mtime_ns or info.st_size != path.stat().st_size:
            raise ValueError("Empty or changing follow-up file")
        files.append(dict(sha256=checksum, rows=n, missing=missing))
        print(f"{cfg['label']} {len(files)}/{len(cfg['files'])} ({n})", file=sys.stderr, flush=True)
    if now < end + windows[1]-1 or set(range((end+windows[1])//DAY))-days:
        raise ValueError("Follow-up ends too early or has missing calendar days")
    if not chosen or not seen.isdisjoint(chosen):
        raise ValueError("No eligible disjoint sample")
    cells = Counter()
    for unit in chosen.values():
        m, a, b = states(unit, split, windows, unit[4])
        _, x, y = states(unit, split, windows, unit[4], unit[5])
        cells[m, a, b, x, y] += 1
    if starts is not None:
        if across:
            if len(chosen) != len(starts) or any(starts[k] != u[0] for k,u in chosen.items()):
                raise ValueError("Pooling keys changed the observed units or their start times")
        else:
            starts.update((k,u[0]) for k,u in chosen.items())
    seen.update(chosen)
    result = dict(label=cfg["label"], files=files, excluded=len(overlap), retained=len(chosen),
                  pairs=encode(cells), last=(origin+timedelta(seconds=now)).isoformat(" "))
    if count_gaps:
        result["gaps"] = sum(u[5] < u[0]+windows[1] for u in chosen.values())
    if prefix is not None:
        result["prior"] = len(prefix)
    return result


def reduce(project, path):
    folder = project / "study"
    reg = checked(folder / "registration.json")
    spec = reg["spec"]
    if spec != read(path) or (folder / "validation.json").exists():
        raise ValueError("Use the registered plan once in its original study")
    _, obs = baseline(reg)
    plan = obs["plan"]
    seen = original_ids(path.parent, obs)
    old_n = len(seen)
    groups = []
    for config in spec["sources"]:
        if plan["design"] == "events":
            alt = spec["replication"].get("secondary", {}).get(config["label"], {})
            rule = dict(spec["replication"], **alt)
            result = event_sample(path.parent, config, dict(plan["data"], **alt), rule, seen)
            result.update(days=alt.get("days", plan["data"]["days"]), boundaries=rule["boundaries"],
                          secondary=bool(alt))
        else:
            ids = set()
            for name in config["files"]:
                ids.update(source_ids(resolve_source(path.parent, name), plan))
            if not seen.isdisjoint(ids):
                raise ValueError("Measurement ID overlap. Supply a disjoint sample")
            seen.update(ids)
            result = dict(label=config["label"], **units.reduce(path.parent, plan, config))
        groups.append(result)
    hashes = [f["sha256"] for group in obs["sources"] + groups for f in group["files"]]
    if len(hashes) != len(set(hashes)) or read(path) != spec:
        raise ValueError("Duplicate file or plan changed")
    result = dict(registration=reg["sha256"], original_units=old_n, samples=groups)
    result["sha256"] = digest(result)
    write(folder / "validation.json", result)
    return result


def event_result(src):
    from _study_history import describe

    samples = [Counter(), Counter()]
    for m, a, b, x, y, n in src["pairs"]:
        samples[0][m, a, b] += n
        samples[1][m, x, y] += n
    comparisons = []
    for table in samples:
        event.table(encode(table))
        if table.total() != src["retained"]:
            raise ValueError("Validation units do not reconcile")
        comparisons.append(dict(describe(table), counts=encode(table)))
    if comparisons[0]["groups"] != comparisons[1]["groups"]:
        raise ValueError("The inactivity rule changed group membership")
    bootstrap = None
    strata = stats.cohort_strata(samples[0])
    if min(t.total() for t in strata) >= 2 and comparisons[0]["estimate"] is not None:
        bootstrap = stats.resample(strata, stats.fast_c)
    return dict(label=src["label"], rows=sum(f["rows"] for f in src["files"]),
                missing=sum(f["missing"] for f in src["files"]), excluded=src["excluded"],
                retained=src["retained"], days=src["days"], boundaries=src["boundaries"],
                last=src["last"], secondary=src["secondary"], bootstrap=bootstrap,
                original=comparisons[0], restricted=comparisons[1])


def read_results(project, reg, obs, path=None):
    record = checked(project / "study" / "validation.json")
    spec = reg["spec"]
    if record["registration"] != reg["sha256"]:
        raise ValueError("Follow-up was recorded under a different plan")
    if path:
        if read(path) != spec:
            raise ValueError("The registered follow-up changed")
        for groups, configs in ((obs["sources"],obs["plan"]["data"]["sources"]),
                                (record["samples"],spec["sources"])):
            for cfg, src in zip(configs,groups,strict=True):
                for name, info in zip(cfg["files"],src["files"],strict=True):
                    if digest_file(resolve_source(path.parent,name)) != info["sha256"]:
                        raise ValueError("A raw file changed")
    design = obs["plan"]["design"]
    results = []
    for cfg, src in zip(spec["sources"],record["samples"],strict=True):
        if cfg["label"] != src["label"]:
            raise ValueError("Unexpected validation source")
        if design == "events":
            results.append(event_result(src))
        else:
            results.append(dict(label=src["label"], rows=sum(f["rows"] for f in src["files"]),
                                **stats.analyze_units(src, design == "paired", len(record["samples"]))))
    return dict(spec=spec, registered=reg["registered"], digest=reg["sha256"], report_format=reg.get("report_format"),
                original_units=record["original_units"], results=results)


def history_counts(folder, obs, rows):
    """Bind independent key counts to their cohort totals and recalculate the exclusion table."""
    from _study_history import later_groups
    import re

    tables = (folder / "counts.md").read_text(encoding="utf8")
    if obs["sha256"] not in tables:
        raise ValueError("Key counts do not identify the original study")
    by_label = {}
    for src, x in zip(obs["sources"], rows, strict=True):
        start = "\n## " + x["label"] + "\n"
        if tables.count(start) != 1:
            raise ValueError("Missing cohort selection counts")
        block = tables.split(start)[1].split("\n### Exclusions")[0]
        keys = re.findall(r"^\| ([AB]) \| (\d+) \| (\d+) \| (\d+) \|$",block,re.M)
        if [r[0] for r in keys] != ["A","B"]:
            raise ValueError("Invalid key selection counts")
        active, _ = later_groups(src)
        h = x["history"]
        summary = []
        for i,(label, same, replaced, moved) in enumerate(keys):
            same, replaced, moved = int(same), int(replaced), int(moved)
            if same+replaced != h["migration"][i][i] or moved != h["migration"][i][1-i]:
                raise ValueError("Inconsistent within-cohort key replacement counts")
            n = h["restarted"]["groups"][i]
            excluded = n-h["screened"]["groups"][i]
            if sum(v for (j,_,_),v in active.items() if i == j) != excluded:
                raise ValueError("Inconsistent history exclusions")
            summary.append(dict(cohort=label, same=same, replaced=replaced, moved=moved, entered=n,
                                excluded=excluded, removed=active[i,1,4]))
        by_label[x["label"]] = summary
    return by_label


def load(project, path=None):
    reg = checked(project / "study" / "registration.json")
    if research.read_project(project / "research.json")["question"] != reg["question"]:
        raise ValueError("The registered question changed")
    folder, obs = baseline(reg)
    validation = read_results(project, reg, obs, path)
    rows = checked(folder / "analysis.json")["rows"]
    if "history" in obs["plan"]:
        validation["history_counts"] = history_counts(folder, obs, rows)
    return dict(obs, question=reg["question"], validation=validation), folder


def summaries(validation):
    from _study_paper import precise
    lines = []
    extension = validation.get("extension")
    for row in validation["results"] + ([extension["row"]] if extension else []):
        if "original" not in row:
            lines.append(f"{row['label']} · 겹치지 않는 단위 {row['units']:,}개 · B−A {precise(row['estimate'])}")
            continue
        tag = "변경된 기간의 보조 분석" if row["secondary"] else "동일 추적 기간"
        if extension and row is extension["row"]:
            tag = "기존 파일에서 후속 진입" if extension["mode"] == "archive" else "새 파일에서 후속 진입"
        lines.append(f"{row['label']} · {tag} {row['days'][0]}일 / {row['days'][1]}일 · "
                     f"중복 ID {row['excluded']:,}개 제외 · {row['retained']:,}개 유지 · "
                     f"C {precise(row['original']['estimate'])}%p · 공백 적용 {precise(row['restricted']['estimate'])}%p")
    return lines

"""Reduce long-form measurements to independent units or within-unit differences."""
from collections import Counter
import csv
import gzip
import math
import re
from statistics import fmean

from _publication_files import ensure_unlinked, digest_file


def validate(plan):
    data = plan["data"]
    if set(data) != {"sources", "unit", "group", "groups", "value", "measure", "references"}:
        raise ValueError("Specify unit, group, groups, value, measure, sources and references")
    for names, n in [([data["unit"], data["group"], data["value"]], 3), (data["groups"], 2)]:
        if (not isinstance(names, list) or len(names) != n or len(set(names)) != n
                or any(not isinstance(s, str) or not s.strip() or len(s) > 100 or not s.isprintable() for s in names)):
            raise ValueError("Provide distinct column names and exactly two group labels")
    sources, labels, files = data["sources"], set(), set()
    if not isinstance(sources, list) or not 1 <= len(sources) <= 10:
        raise ValueError("Provide one to ten sources")
    for src in sources:
        if (set(src) != {"label", "files"} or not re.fullmatch(r"[\w][\w .-]{0,59}", src["label"])
                or src["label"].casefold() in labels or not isinstance(src["files"], list)
                or not 1 <= len(src["files"]) <= 120):
            raise ValueError("Provide distinct source labels and CSV files")
        labels.add(src["label"].casefold())
        for name in src["files"]:
            if not re.fullmatch(r"[\w][\w .-]*\.csv(?:\.gz)?", name) or name.casefold() in files:
                raise ValueError("Expected a distinct CSV or CSV.gz beside the plan")
            files.add(name.casefold())
    refs = data["references"]
    if (not isinstance(data["measure"], str) or not data["measure"].strip() or len(data["measure"]) > 80
            or not isinstance(refs, list) or len(refs) > 30 or
            any(not isinstance(s, str) or not s.strip() or len(s) > 1200 for s in refs)):
        raise ValueError("Expected a measurement unit and public source notes")


def reduce(folder, plan, src):
    data = plan["data"]
    paired = plan["design"] == "paired"
    bins = [{}, {}]
    files = []
    for name in src["files"]:
        path = folder / name
        ensure_unlinked(path)
        sha = digest_file(path)
        opener = gzip.open if name.endswith(".gz") else open
        with opener(path, "rt", encoding="utf-8-sig", newline="") as f:
            source = csv.DictReader(f, strict=True)
            fields = source.fieldnames
            if not fields or len(set(fields)) != len(fields) or not {data[k] for k in ("unit", "group", "value")} <= set(fields):
                raise ValueError("Missing or duplicate measurement columns")
            count = missing_id = missing_value = 0
            for count, row in enumerate(source, 1):
                if None in row or None in row.values():
                    raise ValueError("Invalid row width")
                uid, group, raw = (row[data[k]].strip() for k in ("unit", "group", "value"))
                if group not in data["groups"]:
                    raise ValueError("Unexpected group label")
                j = data["groups"].index(group)
                if not uid:
                    missing_id += 1
                    continue
                if not paired and uid in bins[1-j]:
                    raise ValueError("A unit is in both independent groups")
                values = bins[j].setdefault(uid, [])
                if not raw:
                    missing_value += 1
                    continue
                try:
                    x = float(raw)
                    if not math.isfinite(x):
                        raise ValueError()
                except ValueError as exc:
                    raise ValueError(f"Invalid measurement on data row {count}") from exc
                values.append(x)
        if not count or digest_file(path) != sha:
            raise ValueError("Empty or changing data")
        files.append(dict(sha256=sha, rows=count, missing_id=missing_id, missing_value=missing_value))
    usable = [{key for key, values in g.items() if values} for g in bins]
    complete = [usable[0] & usable[1]] * 2 if paired else usable
    if min(map(len, complete)) < 2:
        raise ValueError("Need at least two independent units per group or two complete pairs")
    # Save only grouped values and multiplicities. Never persist unit identifiers.
    rows = []
    for j, keys in enumerate(complete):
        if paired and j:
            break
        freq = Counter()
        for k in keys:
            values = [bins[i][k] for i in (0, 1)] if paired else [bins[j][k]]
            freq[tuple(v for group in values for v in (fmean(group), len(group)))] += 1
        rows.append([[*key, n] for key, n in sorted(freq.items())])
    units = len(complete[0] | complete[1])
    return dict(files=files, samples=rows, units=units, excluded=len(set(bins[0]) | set(bins[1]))-units,
                repeated=sum(len(bins[j][k]) > 1 for j in range(2) for k in complete[j]))

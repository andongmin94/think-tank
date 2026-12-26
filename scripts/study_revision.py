"""Extend a reviewed event study without reusing its account stages or changing its records."""
from collections import Counter
from datetime import date, datetime, timezone
import math
from pathlib import Path

from _publication_files import digest_file
from autoresearch import digest
from event_prepare import check_plan
from events import read
import research
import _study_stats as stats
from study_prepare import write
import study_replication as rep


RULES = {
    "negative": ("C below zero", "음의 방향"),
    "positive": ("C above zero", "양의 방향"),
    "absolute_at_most": ("absolute C at most {limit} pp", "절댓값 {limit}%p 이하"),
    "earlier_higher": ("higher A than B transition rate from state 1 to 4", "초기 집단의 1→4 전이율 우세"),
    "attenuation": ("smaller absolute C after the gap limit", "공백 제한 후 절댓값 감소"),
}


def verdict(row, rule, limit):
    full = row["original"]
    value, limited = full["estimate"], row["restricted"]["estimate"]
    if rule == "earlier_higher":
        a, b = full["buyers"]
        m, n = full["at_risk"]
        return a*n > b*m if min(m, n) else None
    if value is None:
        return None
    if rule == "absolute_at_most":
        return abs(value) <= limit
    if rule == "attenuation":
        return abs(limited) < abs(value) if limited is not None else None
    if rule not in ("positive", "negative"):
        raise ValueError("Unknown prediction rule")
    return value > 0 if rule == "positive" else value < 0


def conditions(spec, prior, extra=None):
    checks = [(r, spec["prior_checks"].get(r["label"], []), "prior") for r in prior]
    checks.append((extra, spec["checks"], spec["mode"]))
    result = []
    for row, rules, stage in checks:
        for code in rules:
            en, ko = (s.format(limit=spec["magnitude"]) for s in RULES[code])
            result.append(dict(stage=stage, label=row["label"] if row else spec["source"],
                               rule=code, en=en, ko=ko, days=row["days"] if row else [],
                               met=verdict(row, code, spec["magnitude"]) if row else None))
    return result


def paired_checks(pairs, rules):
    """Use one joint draw for both linkage rules, preserving both horizons of each ID."""
    joint = Counter({tuple(record[:-1]): record[-1] for record in pairs})
    if len(joint) != len(pairs) or any(n <= 0 for n in joint.values()):
        raise ValueError("Duplicate or invalid joint transition")
    strata = stats.cohort_strata(joint)

    def difference(draw):
        def crossing(group):
            n = sum(k for (_, a, *_), k in group.items() if a == 1)
            return sum(k for (_, a, b, *_), k in group.items() if a == 1 and b == 4)/n
        return 100*(crossing(draw[0])-crossing(draw[1]))

    def change(draw):
        a, b = Counter(), Counter()
        for group in draw:
            for (m, i, j, x, y), k in group.items():
                a[m,i,j] += k
                b[m,x,y] += k
        return abs(stats.fast_c(stats.cohort_strata(b))) - abs(stats.fast_c(stats.cohort_strata(a)))

    results = []
    for kind, fn in (("earlier_higher", difference), ("attenuation", change)):
        if kind not in rules:
            continue
        try:
            estimate = fn(strata)
        except ZeroDivisionError:
            continue
        boot = stats.resample(strata, fn) if min(c.total() for c in strata) >= 2 else None
        results.append(dict(rule=kind, estimate=estimate, bootstrap=boot))
    return results


def linked(folder):
    names = ("registration.json", "validation.json", "review.json", "followup.json", "paper.md",
             "reassess.json", "reassess.request.json")
    return {n: digest_file(rep.resolve_source(folder, n)) for n in (*names, "fulltext.json")
            if n in names or (folder / n).exists()}


def register(project, spec):
    keys = {"previous", "source", "mode", "boundaries", "prior_checks", "checks", "magnitude",
            "availability", "references"}
    if spec.get("mode") == "later":
        keys.add("files")
    if (set(spec) != keys or spec["mode"] not in ("archive", "later")
            or not Path(spec["previous"]).is_absolute()
            or not isinstance(spec["availability"], str) or not spec["availability"].isprintable()
            or not 1 <= len(spec["availability"]) <= 800):
        raise ValueError("Provide the previous reviewed project, coverage and fixed event checks")
    previous = Path(spec["previous"])
    obs, _ = rep.load(previous)
    old = previous / "study"
    plan = obs["plan"]
    if plan["design"] != "events":
        raise ValueError("Later entry cohorts require an event study")
    data = plan["data"]
    validation = obs["validation"]
    valid = {row["label"] for row in validation["results"]}
    if spec["source"] not in valid or spec["source"] not in {s["label"] for s in data["sources"]}:
        raise ValueError("Use a source in both the original study and its follow-up")
    if (not isinstance(spec["prior_checks"], dict) or not set(spec["prior_checks"]) <= valid
            or type(spec["magnitude"]) not in (int, float) or not math.isfinite(spec["magnitude"])
            or spec["magnitude"] < 0):
        raise ValueError("Invalid prediction labels or magnitude")
    for rules in [spec["checks"], *spec["prior_checks"].values()]:
        if (not isinstance(rules, list) or not rules or not set(rules) <= RULES.keys()
                or len(set(rules)) != len(rules) or {"positive", "negative"} <= set(rules)):
            raise ValueError("Use distinct, compatible prediction rules")
    sources = data["sources"] if spec["mode"] == "archive" else [dict(label=spec["source"], files=spec["files"])]
    check_plan(dict(data, sources=sources, boundaries=spec["boundaries"], references=spec["references"]))
    a, b, c = map(date.fromisoformat, spec["boundaries"])
    if ([d.isoformat() for d in (a,b,c)] != spec["boundaries"] or b-a != c-b
            or a < date.fromisoformat(max(data["boundaries"][2], plan.get("history", data)["boundaries"][2]))):
        raise ValueError("Use equal entry windows after the original and restarted entry cohorts")
    if spec["mode"] == "archive":
        src = next(x for cfg, x in zip(data["sources"], obs["sources"], strict=True)
                   if cfg["label"] == spec["source"])
        if c.isoformat() > src["files"][-1]["last"][:10] or not any(
                f["first"][:10] == a.isoformat() for f in src["files"]):
            raise ValueError("Start at a source file boundary and end entry within the original archive")
    elif any(a.isoformat() <= row["last"][:10] for row in validation["results"]):
        raise ValueError("New-file validation must begin after the earlier follow-up files")
    record = dict(spec=spec, linked=linked(old), question=research.read_project(project/"research.json")["question"],
                  registered=datetime.now(timezone.utc).isoformat())
    record["sha256"] = digest(record)
    (project/"study").mkdir(exist_ok=True)
    write(project/"study"/"registration.json", record)


def parent(project, reg):
    previous = Path(reg["spec"]["previous"])
    if (linked(previous/"study") != reg["linked"]
            or research.read_project(project/"research.json")["question"] != reg["question"]):
        raise ValueError("The linked study or question changed")
    obs, base = rep.load(previous)
    return previous, dict(obs, question=reg["question"]), base


def inputs(previous, obs):
    before = obs["plan"]["data"]["sources"]
    extra = obs["validation"]["spec"]["sources"]
    later = rep.checked(previous/"study"/"validation.json")["samples"]
    for cfg, sample in zip(before+extra, obs["sources"]+later, strict=True):
        for name, meta in zip(cfg["files"], sample["files"], strict=True):
            yield cfg["label"], name, meta


def reduce(project, path, reg, previous, obs):
    spec = reg["spec"]
    target = project/"study"/"validation.json"
    if read(path) != spec or target.exists():
        raise ValueError("Use the unchanged registered plan only once")
    start = spec["boundaries"][0]
    archive = spec["mode"] == "archive"
    seen, names, hashes = set(), [], {}
    for label, name, meta in inputs(previous, obs):
        raw = rep.resolve_source(path.parent, name)
        if digest_file(raw) != meta["sha256"]:
            raise ValueError("Earlier raw data no longer match")
        hashes[name] = meta["sha256"]
        if not archive or ("last" in meta and meta["last"][:10] < start):
            seen.update(rep.source_ids(raw, obs["plan"]))
        elif "first" in meta and meta["first"][:10] < start:
            raise ValueError("A prior file crosses the new entry boundary")
        elif label == spec["source"]:
            names.append(name)
    # In archive mode entrants occur inside the original files. The previous validation
    # excluded every ID from those files, including all such entrants.
    if not archive:
        names = spec["files"]
    n = len(seen)
    rule = dict(boundaries=spec["boundaries"], gap_minutes=obs["validation"]["spec"]["replication"]["gap_minutes"])
    sample = rep.event_sample(path.parent, dict(label=spec["source"], files=names), obs["plan"]["data"], rule, seen)
    digests = [f["sha256"] for f in sample["files"]]
    if archive and digests != [hashes[name] for name in names]:
        raise ValueError("Reused file digest changed during sampling")
    if not archive and set(hashes.values()).intersection(digests):
        raise ValueError("New files duplicate earlier data")
    if len(set(digests)) != len(digests) or read(path) != spec:
        raise ValueError("Duplicate file or changed plan")
    sample.update(days=obs["plan"]["data"]["days"], boundaries=spec["boundaries"], secondary=False)
    rep.event_result(sample)
    record = dict(registration=reg["sha256"], sample=sample, screened=n)
    record["sha256"] = digest(record)
    write(target, record)


def load(project, reg, previous, obs, path=None):
    record = rep.checked(project/"study"/"validation.json")
    spec = reg["spec"]
    if record["registration"] != reg["sha256"]:
        raise ValueError("The new sample belongs to a different registration")
    if path:
        if read(path) != spec:
            raise ValueError("The revision plan changed")
        files = [(name, f) for _, name, f in inputs(previous, obs)]
        if spec["mode"] == "later":
            files.extend(zip(spec["files"], record["sample"]["files"], strict=True))
        for name, meta in files:
            if digest_file(rep.resolve_source(path.parent, name)) != meta["sha256"]:
                raise ValueError("A raw file changed")
    row = rep.event_result(record["sample"])
    v = obs["validation"]
    v["extension"] = dict(row=row, mode=spec["mode"], registered=reg["registered"], digest=reg["sha256"],
                          screened=record["screened"], availability=spec["availability"],
                          paired=paired_checks(record["sample"]["pairs"], spec["checks"]),
                          pairs=record["sample"]["pairs"],
                          references=spec["references"], checks=conditions(spec, v["results"], row))
    return obs

"""Predeclare and test a later event-linkage comparison on disjoint recorded IDs."""
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path

from _publication_files import digest_file
from _event_paper import prose
from autoresearch import digest
from event_prepare import check_plan
from events import read
import _event_analysis as event
import study_linkage as linkage
from study_prepare import write
import study_replication as rep


def archive(previous, obs, samples):
    data = obs["plan"]["data"]
    validation = obs.get("validation", {})
    groups = list(zip(data["sources"], obs["sources"], strict=True))
    ends = [src["files"][-1]["last"] for src in obs["sources"]]
    if validation:
        groups.extend(zip(validation["spec"]["sources"], samples, strict=True))
        ends.extend(s["last"] for s in samples)
        if validation.get("extension", {}).get("mode") == "later":
            spec = rep.checked(previous/"study/registration.json")["spec"]
            sample = rep.checked(previous/"study/validation.json")["sample"]
            groups.append((spec, sample))
            ends.append(sample["last"])
    files = {}
    for config, src in groups:
        for name, meta in zip(config["files"], src["files"], strict=True):
            if name in files and files[name] != meta["sha256"]:
                raise ValueError("Earlier file names must be unambiguous")
            files[name] = meta["sha256"]
    return files, max(ends)


def definitions(spec, obs, end):
    if (set(spec) != {"linkage","target","source","files","boundaries","direction","dominant",
                      "description","references"} or spec["direction"] not in ("decrease","increase")
            or spec["dominant"] not in ("exposure","outcome")
            or not isinstance(spec["description"], str) or not spec["description"].isprintable()
            or not 1 <= len(spec["description"]) <= 1200):
        raise ValueError("Declare the expected direction, leading component and source definitions")
    data = obs["plan"]["data"]
    labels = {s["label"] for s in data["sources"]}
    if spec["target"] not in labels:
        raise ValueError("Choose an original comparison target")
    check_plan(dict(data, sources=[dict(label=spec["source"], files=spec["files"])],
                    boundaries=spec["boundaries"], references=spec["references"]))
    start, split, stop = map(date.fromisoformat, spec["boundaries"])
    if start <= date.fromisoformat(end[:10]) or split-start != stop-split:
        raise ValueError("Use two equal windows after all previous observation calendars")
    focal = next(x for x in linkage.focal(obs) if x["period"]=="Original" and x["name"]==spec["target"])
    return dict(days=data["days"], threshold=data["thresholds"][0], gap_minutes=focal["minutes"],
                view=data["view"], outcome=data["purchase"])


def register(project, path, spec, question, obs, files, end, *, reviewed=None):
    fixed = definitions({k:v for k,v in spec.items() if k!="reviewed"}, obs, end)
    hashes = {n: digest_file(rep.resolve_source(path.parent,n)) for n in spec["files"]}
    if (files.keys() & hashes.keys() or len(set(hashes.values())) != len(hashes)
            or set(files.values()).intersection(hashes.values())):
        raise ValueError("Use distinct new files")
    record = dict(spec=spec, question=question, fixed=fixed, end=end, files=hashes,
                  parent=receipts(Path(spec["linkage"])), registered=datetime.now(timezone.utc).isoformat())
    if reviewed:
        record["reviewed"] = reviewed
    folder = project/"study"
    folder.mkdir(exist_ok=True)
    write(folder/"registration.json", dict(record, sha256=digest(record)))


def receipts(parent):
    return {n: digest_file(rep.resolve_source(parent/"study",n)) for n in
            ("linkage.json","paper.md","reassess.json","reassess.request.json")} | {"question":digest_file(parent/"research.json")}


def scan(path, expected, candidates):
    if digest_file(path) != expected:
        raise ValueError("Earlier raw file changed")
    before = path.stat()
    hits = candidates.intersection(rep.source_ids(path, {"design":"events"}))
    if path.stat().st_mtime_ns != before.st_mtime_ns or path.stat().st_size != before.st_size:
        raise ValueError("Raw data changed during ID checks")
    return hits


def overlap(path, reg, obs, files):
    ids = set()
    for name in reg["spec"]["files"]:
        source = rep.resolve_source(path.parent,name)
        if digest_file(source) != reg["files"][name]:
            raise ValueError("New raw file changed")
        ids.update(rep.source_ids(source,obs["plan"]))
    if not ids:
        raise ValueError("No candidate IDs")
    seen = set()
    # Only return intersecting identifiers. No identifier list is serialized into project records.
    with ProcessPoolExecutor(max_workers=min(3,len(files))) as pool:
        jobs = [pool.submit(scan,rep.resolve_source(path.parent,n),sha,ids) for n,sha in files.items()]
        for job in jobs:
            seen.update(job.result())
    return len(ids), seen


def reduce(project, path, reg, obs, files):
    target = project/"study/validation.json"
    spec = reg["spec"]
    if target.exists() or read(path) != spec:
        raise ValueError("Use the unchanged registered holdout once")
    candidates, seen = overlap(path,reg,obs,files)
    intersections = len(seen)
    rule = dict(boundaries=spec["boundaries"],gap_minutes=reg["fixed"]["gap_minutes"])
    sample = rep.event_sample(path.parent,dict(label=spec["source"],files=spec["files"]),
                              obs["plan"]["data"],rule,seen, count_gaps=True)
    if ([f["sha256"] for f in sample["files"]] != [reg["files"][n] for n in spec["files"]]
            or spec != read(path)):
        raise ValueError("Holdout inputs changed during validation")
    sample.update(days=reg["fixed"]["days"], boundaries=spec["boundaries"], secondary=False)
    rep.event_result(sample)
    record = dict(registration=reg["sha256"], sample=sample, candidates=candidates, matches=intersections)
    write(target, dict(record, sha256=digest(record)))


def pool_keys(project, path, reg, obs, files):
    folder = project/"study"
    spec = reg["spec"]
    if ((folder/"revise.request.json").exists() or (folder/"pooled.json").exists() or read(path)!=spec):
        raise ValueError("Use the frozen holdout plan once before writing")
    saved = rep.checked(folder/"validation.json")
    if saved["registration"]!=reg["sha256"]:
        raise ValueError("Wrong holdout registration")
    # If no raw ID matched, the unchanged files require no exclusions.
    seen = overlap(path,reg,obs,files)[1] if saved["matches"] else set()
    starts = {}
    rule = dict(boundaries=spec["boundaries"],gap_minutes=reg["fixed"]["gap_minutes"])
    cfg = dict(label=spec["source"],files=spec["files"])
    for across in (False, True):
        sample = rep.event_sample(path.parent,cfg,obs["plan"]["data"],rule,seen.copy(),
                                  count_gaps=True,starts=starts,across=across)
        sample.update(days=reg["fixed"]["days"], boundaries=spec["boundaries"], secondary=False)
        if sample["files"]!=saved["sample"]["files"] or (not across and sample!=saved["sample"]):
            raise ValueError("Holdout observations changed")
    record = dict(validation=saved["sha256"], pairs=sample["pairs"], gaps=sample["gaps"])
    write(folder/"pooled.json",dict(record,sha256=digest(record)))


def checks(spec, x=None):
    sign = -1 if spec["direction"]=="decrease" else 1
    component = spec["dominant"]
    direction = "감소" if sign<0 else "증가"
    stream = "노출" if component=="exposure" else "결과"
    delta = x["delta"] if x else None
    contribution = x[component] if x else None
    directed = sign*delta>0 if delta is not None else None
    majority = None if contribution is None else directed and sign*(2*contribution-delta)>0
    return [dict(stage="holdout", label=spec["source"], days=x["days"] if x else [], ko=description,met=met)
            for description,met in [(f"부호를 유지한 C {direction}", directed),
                                    (f"{direction}하면서 {stream} 기여가 변화의 절반 초과", majority)]]


def attach(project, reg, obs, files, path):
    spec = reg["spec"]
    saved = rep.checked(project/"study/validation.json")
    if saved["registration"] != reg["sha256"]:
        raise ValueError("Wrong holdout registration")
    if path:
        if read(path) != spec:
            raise ValueError("Holdout plan changed")
        for name, sha in (files | reg["files"]).items():
            if digest_file(rep.resolve_source(path.parent,name)) != sha:
                raise ValueError("A holdout input changed")
    sample = saved["sample"]
    row = rep.event_result(sample)
    x = dict(name=row["label"], period="Holdout", days=row["days"], minutes=reg["fixed"]["gap_minutes"],
             focal=True, **linkage.compare(sample["pairs"], event.table(row["original"]["counts"]),
                                            event.table(row["restricted"]["counts"])))
    obs["linkage"]["checks"].append(x)
    obs["holdout"] = dict(reg=reg, row=row, files=len(files), candidates=saved["candidates"],
                          matches=saved["matches"], gaps=sample["gaps"], checks=checks(spec,x))
    pooled = project/"study/pooled.json"
    if pooled.exists():
        extra = rep.checked(pooled)
        r = rep.event_result(dict(sample,pairs=extra["pairs"]))
        if extra["validation"]!=saved["sha256"] or row["original"]["groups"]!=r["original"]["groups"]:
            raise ValueError("Pooled keys are from a different holdout")
        obs["holdout"]["pooled_gaps"] = extra["gaps"]
        obs["linkage"]["checks"].append(dict(
            name=row["label"],period="Exploratory",days=row["days"],minutes=x["minutes"],focal=True,
            **linkage.compare(extra["pairs"],event.table(r["original"]["counts"]),
                              event.table(r["restricted"]["counts"]))))


def audit(info, reg, holdout=None):
    spec = reg["spec"]
    same = spec["target"]==spec["source"]
    info.update(registered=reg["registered"], validation_mode="temporal" if same else "external",
                prediction=f"{spec['target']} → {spec['source']} · 기존 자료 종료 {reg['end']} UTC · "
                           f"새 진입 시작 {spec['boundaries'][0]} · 공백 {reg['fixed']['gap_minutes']:,}분",
                predictions=info["predictions"]+(holdout["checks"] if holdout else checks(spec)))
    if holdout:
        row = holdout["row"]
        info["replication"].append(
            f"기존 {holdout['files']}개 파일과 대조한 ID {holdout['candidates']:,}개 중 "
            f"{holdout['matches']:,}개 일치 · 진입 제외 {row['excluded']:,}개 · "
            f"최종 {row['retained']:,}개 중 기존 ID 0개 · 추적 중 공백 도달 {holdout['gaps']:,}개")
        if not holdout["gaps"]:
            info["replication"].append("공백에 도달한 키가 없어 규칙을 바꿀 기회가 없었습니다. 동등성의 증거로 볼 수 없습니다.")
        if "pooled_gaps" in holdout:
            info["replication"].append(f"사후 탐색 · 진입 시각을 고정하고 같은 ID의 다른 키도 포함하면 "
                                       f"공백 도달 {holdout['pooled_gaps']:,}개 · 사전 판정에서 제외")


def finding(h, x):
    spec = h["reg"]["spec"]
    direction = spec["direction"]
    dominant = spec["dominant"]
    status = {True:"met", False:"not met", None:"undefined"}
    a,b = (status[p["met"]] for p in h["checks"])
    kind = "later" if spec["source"]==spec["target"] else "external"
    text = (f"In {prose(spec['source'])} ({kind}), J was {linkage.number(x['delta'])}. "
            f"The criterion for the predicted {direction} was {a}. "
            f"The joint criterion requiring a majority contribution from {dominant} was {b}.")
    if not h["gaps"]:
        text += " No selected key spanned the qualifying gap."
    if "pooled_gaps" in h:
        text += " Pooling keys within ID was exploratory."
    return text


def sections(obs):
    h = obs["holdout"]
    r, reg = h["row"], h["reg"]
    spec, fixed = reg["spec"], reg["fixed"]
    name, target = prose(spec["source"]), prose(spec["target"])
    a,b,c = spec["boundaries"]
    short,long = fixed["days"]
    sign = "negative" if spec["direction"]=="decrease" else "positive"
    x = next(v for v in linkage.focal(obs) if v["period"]=="Holdout")
    scope = (f"This tests a later period in {target}." if name==target else
             f"This tests transfer from {target} to {name}. It cannot establish temporal replication "
             f"in {target}. Identifier strings from different systems cannot identify shared people.")
    prior_label = "Reference files" if "opportunities" in obs else "Prior files"
    excluded = ("distinct IDs with a usable key in the entry windows and an earlier record. "
                "This count includes returning keys first seen before entry opened"
                if "opportunities" in obs else "otherwise eligible entrants")
    header = "### Test on a separate observation calendar"
    if "opportunities" in obs:
        header += " from the reference study"
    quality = (f"We read {r['rows']:,} rows including pre-entry history." if "opportunities" in obs else
               f"Of {r['rows']:,} rows, {r['missing']:,} lacked a usable key.")
    sections = [header,
            f"We froze this plan locally on {reg['registered'][:10]} UTC before computing the new "
            "contrasts. This is a local record, not a public registration. "+scope,
            prose(spec["description"]),
            f"{prior_label} ended on {reg['end']} UTC. Entry began on {a}, split on {b} and ended before "
            f"{c}. Events extended to {r['last']} UTC. Every required day was represented. We kept "
            f"the threshold of {fixed['threshold']} events, {short} and {long} days of follow-up, "
            f"the key selection rule and an inactivity limit of {linkage.gap(x['minutes'])}. "
            f"The first criterion requires a strictly {sign} J. The second requires that sign and "
            f"the {spec['dominant']} contribution in the same direction exceeding half the magnitude of J. "
            "We evaluate unrounded values. Zero meets neither criterion. Missing denominators yield "
            "an undefined estimate. These are directional checks rather than tests of equivalence.",
            f"{quality} We checked {h['candidates']:,} "
            f"distinct nonempty ID strings against all {h['files']} prior files. We found {h['matches']:,} "
            f"matches and excluded {r['excluded']:,} {excluded}. The {r['retained']:,} retained "
            f"IDs included no previous ID. Cohorts A and B contained {r['original']['groups'][0]:,} and "
            f"{r['original']['groups'][1]:,} respectively. A qualifying gap ended within the longer "
            f"follow-up for {h['gaps']:,} selected keys.",
            finding(h,x)+(" Without an opportunity for the rules to differ, the contrast is fixed by "
                          "the available records. It cannot resolve sensitivity in longer-lived keys."
                          if not h["gaps"] else " A comparison with few changing classifications is imprecise.")]
    if "pooled_gaps" in h:
        y = next(v for v in linkage.focal(obs) if v["period"]=="Exploratory")
        sections += ["### Exploratory pooling of keys",
                     f"After inspecting that result we kept each of the {r['retained']:,} selected IDs "
                     "and its original entry second. We included events from every valid key of that ID "
                     "at or after that second. We recomputed the first outcome, threshold crossing and "
                     f"gaps on the combined timeline. Now {h['pooled_gaps']:,} IDs encountered a qualifying "
                     f"gap and J was {linkage.number(y['delta'])} points. Pooling changes the measured "
                     "history. This exploratory estimate cannot satisfy either frozen criterion."]
    return sections

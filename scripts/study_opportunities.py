"""Recount actual gap opportunities on the original risk sets, then screen an external sample."""
from pathlib import Path
import sys

from _publication_files import digest_file
from autoresearch import digest
from events import read
import study_replication as rep
import study_linkage as linkage
import study_holdout as holdout
from study_prepare import write


def previous(spec):
    parent = Path(spec["reviewed"])
    if not parent.is_absolute():
        raise ValueError("Select a completed validation")
    folder = parent/"study"
    reg = rep.checked(folder/"registration.json")
    earlier = reg["spec"]
    if ("reviewed" in earlier or earlier["linkage"]!=spec["linkage"] or earlier["target"]!=spec["target"]
            or spec["source"] in (spec["target"],earlier["source"])):
        raise ValueError("Use a different source for the same reviewed comparison")
    saved = rep.checked(folder/"validation.json")
    if saved["registration"]!=reg["sha256"]:
        raise ValueError("Previous holdout changed")
    names = ["registration.json","validation.json","paper.md","reassess.json","reassess.request.json"]
    if (folder/"pooled.json").exists():
        names.append("pooled.json")
    return reg,saved,{n:digest_file(rep.resolve_source(folder,n)) for n in names}


def bind(project, path, spec, question, obs, files, end):
    prior,_,links = previous(spec)
    if spec["source"] in {src["label"] for src in obs["plan"]["data"]["sources"]}:
        raise ValueError("An external comparison requires a different source")
    fixed = holdout.definitions({k:v for k,v in spec.items() if k!="reviewed"},obs,end)
    if fixed!=prior["fixed"]:
        raise ValueError("Retain the earlier horizons, threshold and gap")
    combined = files | prior["files"]
    holdout.register(project,path,spec,question,obs,combined,end,reviewed=links)


def recount(root, obs, previous_project, samples, files):
    data = obs["plan"]["data"]
    v = obs.get("validation",{})
    ext = v.get("extension",{})
    original, pre_entry, later = set(), set(), set()
    names, counts = [], []
    pending = [x for x in linkage.focal(obs)]
    if ext:
        config = rep.checked(previous_project/"study/registration.json")["spec"]
        cutoff = config["boundaries"][0]
        if config["mode"]=="later":
            names = config["files"]

    def record(cfg, boundaries, days, seen, collect):
        x = pending.pop(0)
        rule = dict(boundaries=boundaries, gap_minutes=x["minutes"])
        table = rep.event_sample(root,cfg,dict(data,days=days),rule,seen,count_gaps=True,collect=collect)
        for name,meta in zip(cfg["files"],table["files"],strict=True):
            if files[name]!=meta["sha256"]:
                raise ValueError("Earlier source contents changed")
        if (sorted(table["pairs"])!=sorted(x["pairs"]) or table["retained"]!=x["units"]
                or x["changed"]>table["gaps"] or x["name"]!=cfg["label"]):
            raise ValueError("Recount differs from the frozen joint table for "+cfg["label"])
        counts.append(dict(period=x["period"], name=x["name"], minutes=x["minutes"],
                           gaps=table["gaps"], units=x["units"], changed=x["changed"]))
        print("Reconciled",cfg["label"],x["period"],table["gaps"],file=sys.stderr,flush=True)

    for cfg,sample in zip(data["sources"],obs["sources"],strict=True):
        collect = {}
        for n,m in zip(cfg["files"],sample["files"],strict=True):
            collect[n] = [original]
            if ext.get("mode")=="archive":
                if m["last"][:10]<cutoff:
                    collect[n].append(pre_entry)
                elif cfg["label"]==config["source"]:
                    names.append(n)
        record(cfg,data["boundaries"],data["days"],set(),collect)
    if v:
        for cfg,s in zip(v["spec"]["sources"],samples,strict=True):
            record(cfg,s["boundaries"],s["days"],original,{n:[later] for n in cfg["files"]})
            if ext.get("mode")=="archive" and cfg["label"]==config["source"]:
                names.extend(cfg["files"])
        original.update(later)
        later.clear()
    if ext:
        seen = pre_entry if config["mode"]=="archive" else original
        record(dict(label=config["source"],files=names),config["boundaries"],data["days"],seen,
               {n:[original] for n in names} if config["mode"]=="later" else {})
    if pending:
        raise ValueError("A comparison was not recounted")
    return counts, original


def reduce(project, path, reg, previous_project, obs, samples, files):
    target = project/"study/validation.json"
    spec = reg["spec"]
    earlier,_,links = previous(spec)
    if target.exists() or read(path)!=spec or links!=reg["reviewed"]:
        raise ValueError("Use the unchanged external plan once")
    minutes = reg["fixed"]["gap_minutes"]
    counts, seen = recount(path.parent,obs,previous_project,samples,files)
    for name,sha in earlier["files"].items():
        raw = rep.resolve_source(path.parent,name)
        if digest_file(raw)!=sha:
            raise ValueError("Comparator input changed")
        seen.update(rep.source_ids(raw,obs["plan"]))
    ids = set()
    for name in spec["files"]:
        ids.update(rep.source_ids(rep.resolve_source(path.parent,name),obs["plan"]))
    overlap = seen.intersection(ids)
    del seen
    matches = len(overlap)
    rule = dict(boundaries=spec["boundaries"],gap_minutes=minutes)
    sample = rep.event_sample(path.parent,dict(label=spec["source"],files=spec["files"]),
                              obs["plan"]["data"],rule,overlap,count_gaps=True,prefix=set())
    if [m["sha256"] for m in sample["files"]]!=[reg["files"][n] for n in spec["files"]] or read(path)!=spec:
        raise ValueError("New file or plan changed")
    sample.update(days=reg["fixed"]["days"],boundaries=spec["boundaries"],secondary=False)
    rep.event_result(sample)
    if not sample["gaps"]:
        raise ValueError("No selected key had a qualifying gap within follow-up")
    result = dict(registration=reg["sha256"],sample=sample,candidates=len(ids),matches=matches,counts=counts)
    write(target,dict(result,sha256=digest(result)))


def contributions(x):
    """Recreate each four-way within-key draw with the same joint state counts and seed."""
    from collections import Counter
    import _study_stats as stats

    joint = Counter({tuple(row[:-1]):row[-1] for row in x["pairs"]})
    strata = stats.cohort_strata(joint)
    if x["exposure"] is None or min(s.total() for s in strata)<2:
        return dict(exposure=None, outcome=None, difference=None)
    states = {}
    for k in joint:
        _,a,b,g,h = k
        e,o = linkage.hybrid(a,g)
        f,p = linkage.hybrid(b,h)
        states[k] = ((a,b),(e,f),(o,p),(g,h))

    def effect(draw, component):
        contrasts = [0.0]*4
        for group,counts in enumerate(draw):
            tables = [[[0]*5,[0]*5] for _ in range(4)]
            for k,n in counts.items():
                for t,(a,b) in zip(tables,states[k],strict=True):
                    t[0][a]+=n
                    t[1][b]+=n
            for j,table in enumerate(tables):
                for time,(lo,lp,hi,hp,moved) in enumerate(table):
                    low,high = lo+lp,hi+hp
                    if not low or not high:
                        raise ZeroDivisionError
                    # Exact shift in the gap from moving outcome-first units from high to low.
                    shift = -100*moved*(hi/(high*(high+moved))+lo/(low*(low+moved)))
                    contrasts[j] += shift if group==time else -shift
        u,e,o,g = contrasts
        # Under equal sharing of the interaction the two allocations differ by E - O.
        # Evaluate this on each *joint* draw. Subtracting interval endpoints is invalid.
        if component == "difference":
            return e-o
        return ((e-u)+(g-o))/2 if component=="exposure" else ((o-u)+(g-e))/2

    output = {}
    for part in ("exposure","outcome","difference"):
        target = x["exposure"] - x["outcome"] if part == "difference" else x[part]
        if abs(effect(strata,part)-target)>1e-9:
            raise ValueError("Component did not reconcile with paired event counts")
        output[part] = stats.resample(strata,lambda draw,p=part:effect(draw,p))
    return output


def margins(pairs):
    """Trace changing rates to denominators even if no new outcome-first crossing occurs."""
    from collections import Counter
    from fractions import Fraction
    rows = []
    for rule, start in (("continued", 1), ("limited", 3)):
        for m in range(2):
            transitions = Counter()
            for row in pairs:
                if row[0] == m:
                    transitions[row[start], row[start + 1]] += row[-1]
            for t in (0, 1):
                counts = [sum(n for k,n in transitions.items() if k[t] == s) for s in range(5)]
                a,b,c,d,e = counts
                # Full and pre-outcome counts, in high and low exposure groups.
                cells = [[d+e,c+d+e], [b,a+b], [d,c+d], [b+e,a+b+e]]
                shift = None
                if all(n for y,n in cells):
                    full, low, pre, pre_low = (Fraction(y,n) for y,n in cells)
                    shift = float(100*((pre-pre_low)-(full-low)))
                rows.append(dict(rule=rule, group="AB"[m], time=t, states=counts,
                                 crossings=transitions[1,4], cells=cells, shift=shift))
    return rows


def single_deletions(x,spec):
    """One deletion per joint cell represents all IDs with exactly those paired states."""
    from collections import Counter
    expected = holdout.checks(spec,x)
    if any(t["met"] is None for t in expected):
        return None
    flips,missing = [0,0],[0,0]
    values = []
    for i,cell in enumerate(x["pairs"]):
        full,limited = Counter(),Counter()
        pairs = []
        for j,(m,a,b,c,d,n) in enumerate(x["pairs"]):
            n -= i==j
            if n:
                full[m,a,b]+=n
                limited[m,c,d]+=n
                pairs.append([m,a,b,c,d,n])
        change = linkage.compare(pairs,full,limited,bootstrap=False)
        if change["delta"] is not None:
            values.append(change["delta"])
        after = holdout.checks(spec,dict(change,days=x["days"]))
        for j,answer in enumerate(after):
            if answer["met"] is None:
                missing[j]+=cell[-1]
            elif answer["met"]!=expected[j]["met"]:
                flips[j]+=cell[-1]
    return dict(flips=flips,missing=missing,span=[min(values),max(values)] if values else None)


def attach(project,reg,obs,files,path):
    spec = reg["spec"]
    prior,old,links = previous(spec)
    if (reg["reviewed"]!=links or prior["parent"]!=reg["parent"] or reg["fixed"]!=prior["fixed"]):
        raise ValueError("The two tests must retain their reviewed source and rules")
    saved = rep.checked(project/"study/validation.json")
    if saved["registration"]!=reg["sha256"] or saved["sample"]["gaps"]<=0:
        raise ValueError("Missing qualifying within-key gaps")
    counts = saved["counts"]
    for x,item in zip(linkage.focal(obs),counts,strict=True):
        if any(item[k]!=x[k] for k in ("name","minutes","period","units","changed")):
            raise ValueError("Gap report does not match the selected observations")
        x["gaps"] = item["gaps"]
    holdout.attach(Path(spec["reviewed"]),prior,obs,files,None)
    earlier = obs.pop("holdout")
    for x in linkage.focal(obs):
        if x["period"]=="Holdout":
            x.update(period="Earlier",gaps=earlier["gaps"])
        elif x["period"]=="Exploratory":
            x["gaps"] = earlier["pooled_gaps"]
    holdout.attach(project,reg,obs,files|prior["files"],path)
    x = linkage.focal(obs)[-1]
    if x["period"]!="Holdout":
        raise ValueError("Pooling is not allowed for the further comparison")
    x["gaps"] = saved["sample"]["gaps"]
    for v in linkage.focal(obs):
        if not v["changed"]<=v["gaps"]<=v["units"]:
            raise ValueError("Impossible opportunity count")
        v["components"] = contributions(v)
        if v["period"]=="Holdout" or (v["period"]=="Original" and v["name"]==spec["target"]):
            v["deletions"] = single_deletions(v,spec)
    obs["opportunities"] = dict(earlier=earlier,prefix=saved["sample"]["prior"],
        overlap=max(prior["spec"]["boundaries"][0],spec["boundaries"][0])<=
        min(old["sample"]["last"][:10],saved["sample"]["last"][:10]))


def aggregate(obs, reg):
    """Return the paired counts and public cohort definitions without paths or raw records."""
    settings = reg["spec"]
    cohorts = dict(boundaries=obs["plan"]["data"]["boundaries"],
                   threshold=reg["fixed"]["threshold"], view=reg["fixed"]["view"],
                   outcome=reg["fixed"]["outcome"], target=settings["target"],
                   direction=settings["direction"], dominant=settings["dominant"],
                   earlier=obs["opportunities"]["earlier"]["reg"]["spec"]["boundaries"],
                   holdout=settings["boundaries"], overlap=obs["opportunities"]["overlap"])
    dates = dict(Original=cohorts["boundaries"], Holdout=cohorts["holdout"],
                 Earlier=cohorts["earlier"], Exploratory=cohorts["earlier"])
    validation = obs.get("validation",{})
    if validation.get("extension"):
        dates["Internal"] = dates["Further"] = validation["extension"]["row"]["boundaries"]
    counts = []
    for x in linkage.focal(obs):
        entry = dates.get(x["period"])
        if entry is None:
            entry = next(r["boundaries"] for r in validation["results"] if r["label"]==x["name"])
        cells = {k:x[k] for k in ("name","period","days","minutes","gaps","pairs")}
        counts.append(dict(boundaries=entry, **cells))
    return dict(cohorts=cohorts, paired_counts=counts)


def bounds(boot):
    interval = (boot or {}).get("interval")
    return " to ".join(map(linkage.number,interval)) if interval else "withheld"


def audit(info,obs,rows):
    extra = obs["opportunities"]
    old = extra["earlier"]
    info["validation_mode"]="opportunities"
    info["predictions"][-2:-2] = [dict(p,stage="comparator") for p in old["checks"]]
    calendar = "일부 겹침" if extra["overlap"] else "분리"
    info["prediction"] = info["prediction"].replace("기존 자료 종료","기준 연구 종료")
    info["replication"].append(
        f"검증 원본에서 진입일 전 관측한 ID {extra['prefix']:,}개를 제외 대상으로 지정 · "
        f"기준 연구와 관측 기간 분리 · 직전 비교 자료와 {calendar}")
    for row in rows:
        q = row["redraw"]["quantiles"]
        info["linkage"].append(
            f"{row['label']} · C의 출처 간 보정 정규구간 {bounds(dict(interval=row['interval']))} · "
            f"ID 재표집 범위 {bounds(row['bootstrap'])} · "
            f"ID 고정 후 키 재선택 {bounds(dict(interval=q[::2] if q else None))}".replace(
                "withheld","산출 보류").replace(" to ","~"))


def earlier_context(obs):
    from _event_paper import prose
    previous = obs["opportunities"]
    prior = previous["earlier"]
    row = prior["row"]
    ext = obs["holdout"]
    label = prose(row["label"])
    a,b,c = row["boundaries"]
    overlap = ("overlap" if previous["overlap"] else "are disjoint")
    pooled = (f" After inspecting this result, we held each selected ID and its entry second fixed "
              f"and pooled subsequent events across all keys on the same ID. This created "
              f"{prior['pooled_gaps']:,} qualifying ID timelines. We report that exploratory analysis "
              "separately and exclude it from the fixed tests." if "pooled_gaps" in prior else "")
    return ["### Earlier external comparison and calendar overlap",
            f"At {label}, entry ran from {a} until just before {c}, with a split on {b}. "
            f"The last event was at {row['last']} UTC. "+prose(prior["reg"]["spec"]["description"]),
            f"The {row['retained']:,} retained IDs covered {row['days'][0]} and {row['days'][1]} days. "
            +holdout.finding(prior,next(x for x in linkage.focal(obs) if x["period"]=="Earlier"))+pooled,
            f"The new external test uses a different source from {label}. Their observation periods "
            f"{overlap}. Entry in the new test began after all original and follow-up files for the "
            "reference study ended. This separates it from the reference calendar. It does not guarantee "
            "independence of underlying people or shared calendar shocks. We excluded exact ID matches "
            f"against the earlier archives including {label}. We also excluded every ID recorded "
            f"before entry opened in the new archive ({previous['prefix']:,} distinct IDs). "
            f"The exclusion counts can overlap. The new comparison strictly uses one selected key "
            f"per ID. The plan required a gap of at least {linkage.gap(ext['reg']['fixed']['gap_minutes'])} "
            "on a selected key during follow-up. No keys were pooled for this test."]


def tables(obs,rows):
    from _event_paper import prose
    cases = linkage.focal(obs)
    opportunities = ["| Sample | Limit | Keys | Gap | Changed |","|:---|---:|---:|---:|---:|"]
    components = ["| Sample | Exposure | Outcome |","|:---|:---|:---|"]
    stress = []
    for x in cases:
        label = prose(x["name"])+" · "+x["period"]
        opportunities.append(f"| {label} | {linkage.gap(x['minutes'])} | {x['units']:,} | "
                             f"{x['gaps']:,} | {x['changed']:,} |")
        limits = x["components"]
        components.append(f"| {label} | {bounds(limits['exposure'])} | {bounds(limits['outcome'])} |")
        if x.get("deletions"):
            d=x["deletions"]
            high = [sum(n for g,a,b,c,e,n in x["pairs"] if g==m and t(a,b)>=2)
                    for t in (lambda a,b:a,lambda a,b:b) for m in (0,1)]
            stress.append(f"For {label}, unrestricted high-exposure counts in A and B were "
                          f"{high[0]:,} and {high[1]:,} at the short horizon and {high[2]:,} and "
                          f"{high[3]:,} at the long horizon. Across {x['units']:,} possible omissions "
                          f"the range of defined J was {bounds(dict(interval=d['span']))}. "
                          f"The numbers of omissions that changed the directional and joint decisions "
                          f"were {d['flips'][0]:,} and {d['flips'][1]:,}, respectively. Undefined results numbered "
                          f"{d['missing'][0]:,} and {d['missing'][1]:,}, respectively.")
    selection = ["| Original | Adjusted normal | ID bootstrap | Key reselection |","|:---|:---|:---|:---|"]
    for r in rows:
        q=r["redraw"]["quantiles"]
        selection.append(f"| {prose(r['label'])} | {bounds(dict(interval=r['interval']))} | "
                         f"{bounds(r['bootstrap'])} | {bounds(dict(interval=q[::2] if q else None))} |")
    return ["### Opportunity for linkage to change classification",
            "The Gap column counts selected keys with two consecutive recorded events separated by at "
            "least the stated limit, with the later event strictly inside the longer window. Changed "
            "counts the subset whose classification differed at either horizon. Counts refer to distinct "
            "IDs, even with several gaps. Earlier denotes the previous external comparison. Only its "
            "Exploratory row combines keys within ID after the fixed entry time. Holdout is the new "
            "external test. Counts on these rows include the entire eligible sample, not just gap cases.",
            "\n".join(opportunities),
            "### Uncertainty in the two contributions to J",
            "These pointwise 95% percentile ranges in percentage points use the same within-cohort ID "
            "draws for both contributions. Each draw preserves the joint state at both horizons under "
            "both rules and reconstructs the two single-stream cutoffs. The components add to J on "
            "each draw. Their percentile endpoints need not add. A range is withheld when the statistic "
            "is constant or fewer than 95% of the draws are defined. Sparse changes limit interpretation.",
            "\n".join(components),
            "### Post hoc single-ID influence",
            "After viewing the results, we omitted each ID once from all four rules, holding all "
            "other selections fixed. Each joint cell represents as many equivalent omissions as its "
            "count. We applied the external criteria retrospectively to the reference sample for this "
            "diagnostic only. These extrema are not confidence limits.",*stress,
            "### Three summaries for the original C",
            "All values are percentage points. Only the normal intervals adjust for multiple sources. "
            "The paired ID bootstrap gives pointwise ranges. Reselecting a key within each fixed ID "
            "measures sensitivity to key choice under a different sampling rule.",
            "\n".join(selection)]

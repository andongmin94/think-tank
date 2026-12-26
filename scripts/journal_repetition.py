"""Repeat a measurement comparison with new source files and disjoint recorded unit identifiers."""
from pathlib import Path

from _publication_files import digest_file
from events import read
import journal_measurements as measurements
import _study_stats as stats
from journal_values import require, number
from study_replication import resolve_source, source_ids


def new_design(cfg,reg):
    plan=reg["plan"]["config"]
    return dict(plan,data=dict(plan["data"],sources=cfg["sources"]))


def validate(cfg,reg,source,root):
    require(set(cfg)-{"selection"}=={"original","sources","direction"} and cfg["direction"] in ("increase","decrease")
            and Path(cfg["original"]).is_absolute(),"Select the registered measurement plan and comparison direction")
    original=Path(cfg["original"])
    require(read(original)==reg["plan"] and
            measurements.validate(reg["plan"]["config"],original.parent)==reg["files"],
            "The original measurement inputs changed")
    names={s["label"].casefold() for s in reg["plan"]["config"]["data"]["sources"]}
    new=new_design(cfg,reg)
    files=measurements.validate(new,root)
    if "selection" in cfg:
        import journal_selection
        require(original.parent==root,"Keep matched scores together")
        extra=journal_selection.source_files(root,cfg["selection"])
        require(set(files).isdisjoint(extra),"Use separate source matrices and derived scores")
        files.update(extra)
    require(not any(s["label"].casefold() in names for s in cfg["sources"]),"Use distinct follow-up labels")
    return files


def settings(cfg):
    result=dict(follow_up_sources=[s["label"] for s in cfg["sources"]],direction=cfg["direction"])
    if "selection" in cfg:
        import journal_selection
        result["selection_code_sha256"]=digest_file(Path(journal_selection.__file__))
    return result


def measure(cfg,reg,source,root):
    original=Path(cfg["original"])
    plan=reg["plan"]["config"]
    seen=set()
    for name in reg["files"]:
        seen.update(source_ids(resolve_source(original.parent,name),plan))
    for item in cfg["sources"]:
        ids=set()
        for file in item["files"]:
            ids.update(source_ids(resolve_source(root,file),plan))
        require(seen.isdisjoint(ids),"A follow-up unit identifier was already observed")
        seen.update(ids)
    result=measurements.measure(new_design(cfg,reg),root)
    if "selection" in cfg:
        import journal_selection
        result["selection"]=journal_selection.paired_checks(root,cfg["selection"],plan,cfg["sources"])
    return result


def analyze(cfg,reg,source,values):
    plan=new_design(cfg,reg)
    report=measurements.analyze(plan,values)
    sign=1 if cfg["direction"]=="increase" else -1
    summary=[]
    for row,src in zip(stats.analyze(dict(plan=plan,**values)),values["sources"],strict=True):
        strata,_,_=stats.unit_samples(src,plan["design"]=="paired")
        summary.append(dict(source=row["label"],sizes=row["groups"],means=row["means"],
                            variance_of_means=[stats.moments(x)[1] for x in strata],
                            estimate=row["estimate"],met=row["estimate"]*sign>0))
    n=sum(x["met"] for x in summary)
    outcome=f"The mean difference showed the specified {cfg['direction']} in {n} of {len(summary)} additional samples."
    report["tables"][0]["title"]="Additional samples, means and differences"
    report["tables"][1]["title"]="Additional samples under alternative analyses"
    report["supplement"][0]["title"]="Screening in additional samples"
    methods=[]
    if "selection" in cfg:
        import journal_selection
        report["tables"].insert(0,journal_selection.loss_table(values["selection"]))
        report["supplement"].append(journal_selection.controls(values["selection"]))
        methods=journal_selection.BOUNDS
    return dict(report,public=summary,abstract=outcome,results=[outcome],
                methods=["We applied the same aggregation and comparison to additional files after excluding "
                         "any reuse of recorded unit identifiers across the initial and additional samples "
                         "or between additional samples. A repeated identifier would have stopped the run. "
                         "Absence of matching identifiers does not establish that units were distinct across "
                         "systems. Normal intervals were adjusted across the additional samples separately.",*methods],
                checks=["No repeated identifiers between initial and additional files.",
                        "First additional estimate "+number(summary[0]["estimate"])])

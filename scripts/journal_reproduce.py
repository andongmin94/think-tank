"""Rebuild S1 measurements using local data, without a project, model, network or author files."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from _publication_files import digest_file, ensure_unlinked
from autoresearch import digest
from events import read
import journal_analysis as analysis
import journal_followup as followup
from journal_values import require
import journal_verify as verify
from study_replication import resolve_source


def inputs(path):
    require(path is not None,"Choose a local file list for this comparison")
    ensure_unlinked(path)
    plan=read(path)
    folder=Path(plan.get("directory",path.resolve().parent))
    require(folder.is_absolute() and folder.is_dir(),"Select the local data directory")
    ensure_unlinked(folder)
    return folder,plan


def archives(folder,plan):
    files=plan["files"]
    require(isinstance(files,list) and 1<=len(files)<=120,"List the local input files")
    index={}
    for name in files:
        value=digest_file(resolve_source(folder,name))
        require(value not in index,"Repeated file contents")
        index[value]=name
    return index


def continuous(s1,path):
    import journal_measurements as units
    import journal_sensitivity as sensitivity
    import _study_stats as stats
    folder,plan=inputs(path)
    require(folder==path.resolve().parent,"Place the measurement list beside the input files")
    data=dict(s1["config"],sources=plan["sources"],references=[])
    cfg=dict(design=data.pop("design"),data=data)
    original=units.validate(cfg,folder)
    require(Counter(original.values())==Counter(s1["inputs_sha256"]),"Different measurement inputs")
    measured=units.measure(cfg,folder)
    summary=units.analyze(cfg,measured)
    tables=summary["tables"]
    validation_files=0
    if "validation" in s1["protocol"]:
        import journal_validation
        import journal_trials
        spec=s1["protocol"]["validation"]
        frozen=journal_validation.inputs(folder,spec)
        challenge=journal_trials.assess(folder,cfg,frozen)
        if "reporting" in s1:
            import journal_reporting
            recomputed=journal_reporting.measure(folder,frozen,s1["reporting"]["spec"])
            require(recomputed==s1["reporting"],"The case-level directional results differ")
            _,extra_tables=journal_reporting.tables(recomputed,journal_trials.report(challenge),frozen["decisions"],
                                                    s1["measurements"],challenge["supplement"])
            challenge["supplement"]=journal_reporting.replace(challenge["supplement"],extra_tables)
        require(s1["validation"]==journal_trials.report(challenge)
                and s1["validation_rules"]==challenge["note"]
                and all(t in s1["support"] for t in challenge["supplement"]),
                "Different validation outcomes or risk tables")
        tables.extend(challenge["tables"])
        validation_files=len(spec["files"])+1
    if "exhibits" in s1["protocol"]:
        import journal_exhibits as exhibits
        report=exhibits.read_tables(s1["protocol"]["exhibits"],folder,original)
        tables.extend(report["tables"])
        require(all(t in s1["support"] for t in report["supplement"]), "Different supporting aggregate tables")
    if s1.get("additional_check"):
        tables.append(sensitivity.measurements(cfg,measured,s1["additional_check"]))
    for source,actual in zip(measured["sources"],s1["moments"],strict=True):
        strata,margins,_=stats.unit_samples(source,cfg["design"]=="paired")
        require([stats.moments(x)[0] for x in margins]==actual["means"] and
                [stats.moments(x)[1] for x in strata]==actual["variance_of_means"],"Different sample moments")
    n=len(original)+validation_files
    details=dict(primary_samples=len(measured["sources"]))
    if extra:=s1.get("followup"):
        import journal_repetition as repeat
        reg=dict(plan=dict(config=cfg),files=original)
        spec=dict(sources=plan["followup"],direction=extra["settings"]["direction"],original=str(path.resolve()))
        new=units.validate(repeat.new_design(spec,reg),folder)
        if "selection_code_sha256" in extra["settings"]:
            import journal_selection as selection
            spec["selection"]=plan["selection"]
            new.update(selection.source_files(folder,spec["selection"]))
        settings=repeat.settings(spec)
        require(settings.keys()==extra["settings"].keys() and
                all(v==extra["settings"][k] for k,v in settings.items() if k!="selection_code_sha256"),
                "Different additional samples")
        require(Counter(new.values())==Counter(extra["inputs"]) and set(new.values()).isdisjoint(original.values()),
                "Different or repeated additional inputs")
        raw=repeat.measure(spec,reg,None,folder)
        report=repeat.analyze(spec,reg,None,raw)
        if "selection" in raw:
            scores=raw["selection"]
            matrix=read(resolve_source(folder,plan["selection"]))
            rows=next((t["rows"] for t in s1["support"] if t["title"]=="Input definitions"),[])
            if any(row[0]=="Selection protocol" for row in rows):
                require(all(row in rows for row in selection.definition(matrix,scores["original"])),
                        "Different score matrices, selection settings or control values")
            require(selection.controls(scores) in s1["support"],"Incorrect auxiliary score summaries")
            for phase in scores:
                details[phase+"_units"]=scores[phase]["units"]
        require(digest(report["public"])==digest(extra["observations"]),"Different additional estimates")
        tables.extend(report["tables"])
        n+=len(new)
        details["additional_samples"]=len(raw["sources"])
    for actual,reported in zip(tables,s1["measurements"],strict=True):
        require(actual["columns"]==reported["columns"] and actual["rows"]==reported["rows"],
                "Different table values or intervals")
    return dict(details,files=n)


def recalculate(s1,path):
    kind=s1["protocol"]["kind"]
    if kind=="measurements":
        return continuous(s1,path)
    cfg=s1["config"]
    extra=s1.get("followup")
    files={}
    folder=None
    if kind=="oscillators":
        require(not path and not s1["inputs_sha256"],"Oscillators need no external files")
    else:
        folder,plan=inputs(path)
        files=archives(folder,plan)
        if kind=="linkage":
            import journal_raw_events
            return dict(journal_raw_events.reproduce(s1,folder,files),files=len(files))
        require(kind=="thresholds","Unknown analysis")
        primary=s1["inputs_sha256"]
        require(Counter(files.keys())==Counter([*primary.values(),*(extra["inputs"] if extra else [])]),
                "Select every input ZIP exactly once. A file is missing, unexpected or changed.")
        cfg=dict(cfg,datasets=[dict(row,file=files[primary[row["file"]]]) for row in cfg["datasets"]])
    module=analysis.adapter(kind)
    raw=analysis.raw(module,cfg,folder,kind)
    require(digest(raw)==digest(s1["observations"]),"Primary observations differ")
    n=len(raw["panels" if kind=="thresholds" else "rows"])
    details=dict(primary_samples=n,files=len(files))
    if extra:
        spec=extra["settings"]
        reg=dict(plan=dict(config=cfg))
        method=followup.adapter(kind)
        if kind=="thresholds":
            records=[]
            for row,item in zip(spec["datasets"],s1["followup_files"],strict=True):
                require(row["name"]==item["dataset"] and item["sha256"] in extra["inputs"],
                        "Different follow-up archive assignment")
                records.append(dict(row,file=files[item["sha256"]],member=item["member"]))
            spec=dict(spec,datasets=records,citations=s1["datasets"][-len(records):])
        method.validate(spec,reg,None,folder)
        result=method.measure(spec,reg,None,folder)
        require(digest(result)==digest(extra["observations"]),"Additional observations differ")
        details["additional_samples"]=len(result)
    return details


def reproduce(supplement,path=None):
    ensure_unlinked(supplement)
    s1=read(supplement)
    verify.verify(s1)
    kind=s1["protocol"]["kind"]
    same_code=s1["analysis_code_sha256"]==analysis.study_code(kind,s1["protocol"])
    if extra:=s1.get("followup"):
        same_code=same_code and extra["analysis_code_sha256"]==digest_file(Path(followup.adapter(kind).__file__))
        if kind=="measurements" and "selection_code_sha256" in extra["settings"]:
            import journal_selection
            same_code=same_code and extra["settings"]["selection_code_sha256"]==digest_file(Path(journal_selection.__file__))
    results=recalculate(s1,path)
    return dict(study=kind,**results,identical_recorded_code=same_code,observations_matched=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("supplement",type=Path)
    parser.add_argument("--plan",type=Path,help="JSON listing locally selected data files")
    args=parser.parse_args()
    try:
        print(json.dumps(reproduce(args.supplement,args.plan),allow_nan=False))
    except (OSError,ValueError,TypeError,KeyError,IndexError,ArithmeticError,StopIteration) as e:
        sys.exit("Reproduction failed. "+str(e))

"""Freeze a question and design before measurement. Keep raw input separate from the author packet."""
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
from random import Random

from _publication_files import digest_file, ensure_unlinked
from autoresearch import digest, write_atomic
from events import read
from journal_values import require
import research
from study_prepare import write
from study_replication import checked, resolve_source


def signed(path, **values):
    write(path, dict(values, sha256=digest(values)))


def validate(plan, root):
    require(set(plan)-{"exhibits","validation"}=={"kind","config","hypothesis","alternative","test","limits","data","human_data"}
            and (not {"exhibits","validation"}.intersection(plan) or plan["kind"]=="measurements"),
            "Provide the study kind, config, hypothesis, alternative, test, limits, data and human_data")
    for field in ("hypothesis","alternative","test","limits","data"):
        item = plan[field]
        require(isinstance(item,str) and 12 <= len(item) <= 3000 and item.isprintable(),
                f"Check the public {field} description")
    require(type(plan["human_data"]) is bool, "Identify human-derived data for ethics checks")
    cfg = plan["config"]
    method = adapter(plan["kind"])
    if plan["kind"]=="oscillators":
        method.validate(cfg)
        return {}
    if plan["kind"]=="thresholds":
        method.validate(cfg)
        return {s["file"]: digest_file(resolve_source(root,s["file"])) for s in cfg["datasets"]}
    if plan["kind"]=="linkage":
        return method.validate(cfg)
    if "validation" in plan:
        import journal_validation
        require(isinstance(plan["validation"],dict) and cfg["design"]=="paired",
                "Use a validation lock with a paired measurement plan")
        journal_validation.inputs(root,plan["validation"])
    return method.validate(cfg, root)


def adapter(kind):
    if kind=="oscillators":
        import journal_oscillators as method
    elif kind=="thresholds":
        import journal_thresholds as method
    elif kind=="measurements":
        import journal_measurements as method
    elif kind=="linkage":
        import journal_linkage as method
    else:
        raise ValueError("Unknown measurement method")
    return method


def code(kind):
    names = ["journal_"+kind]
    if kind=="oscillators":
        names.extend(("_two_body","_three_body"))
    elif kind=="linkage":
        names.extend(("study_linkage","study_opportunities","_event_analysis","_study_stats"))
    elif kind=="measurements":
        names.extend(("_study_stats","_study_units"))
    if kind in ("linkage","measurements") and not hasattr(Random, "binomialvariate"):
        names.append("_binomial")
    return {name: digest_file(Path(__file__).with_name(name+".py")) for name in names}


def study_code(kind,record):
    active=code(kind)
    if "validation" in record:
        for module in ("journal_trials","journal_validation","retained_series"):
            active[module]=digest_file(Path(__file__).with_name(module+".py"))
    if "exhibits" in record:
        active=dict(active,journal_exhibits=digest_file(Path(__file__).with_name("journal_exhibits.py")))
    return active


def register(project, path):
    file = project/"journal"/"protocol.json"
    ensure_unlinked(file)
    require(not file.exists(),"A study is already registered. Select a fresh project.")
    question = research.read_project(project/"research.json")["question"]
    plan = read(path)
    import journal_validation
    locked=journal_validation.binding(file.parent,question,plan.get("validation"))
    files = validate(plan,path.parent)
    require(len(files)==len(set(files.values())), "Duplicate input content")
    if "exhibits" in plan:
        import journal_exhibits as exhibits
        exhibits.artifacts(plan["exhibits"], file.parent)
        exhibits.read_tables(plan["exhibits"], path.parent, files)
    file.parent.mkdir(exist_ok=True)
    scope={"interval_scope":"explicit_levels"} if plan["kind"]=="measurements" else {}
    if locked:
        scope["validation_locked"]=locked
    signed(file, question=question, plan=plan, files=files,**scope,
           registered=datetime.now(timezone.utc).isoformat())


def raw(method, cfg, root, kind):
    if kind=="oscillators":
        return method.measure(cfg)
    return method.measure(cfg,root)


def current(folder,kind,source,*,replayed=False):
    """A newer implementation needs a matching fresh run. Preserve the original measurement record."""
    active=study_code(kind,source.get("values",{}))
    if source["code"]==active:
        return True
    return replay_matches(folder/"replay.json",source["sha256"],active,replayed)


def replay_matches(proof,observations,active,replayed):
    ensure_unlinked(proof)
    match=dict(observations=observations,code=active)
    if proof.exists():
        saved=checked(proof)
        if all(saved[k]==v for k,v in match.items()):
            return True
    if replayed:
        match["verified"]=datetime.now(timezone.utc).isoformat()
        data=json.dumps(dict(match,sha256=digest(match)),sort_keys=True).encode()
        write_atomic(proof,data,new=False)
        return True
    return False


def analysis_tables(method,plan,values):
    result=method.analyze(plan["config"],values)
    if "validation" in plan:
        import journal_trials
        journal_trials.attach(result,values["validation"])
    if "exhibits" in plan:
        import journal_exhibits
        journal_exhibits.attach(result,plan["exhibits"],values["exhibits"])
    return result


def inspect(project, command, path=None):
    folder = project/"journal"
    reg = checked(folder/"protocol.json")
    require(reg["question"]==research.read_project(project/"research.json")["question"],
            "The registered question changed")
    plan = reg["plan"]
    kind,cfg = plan["kind"],plan["config"]
    import journal_validation
    journal_validation.binding(folder,reg["question"],plan.get("validation"))
    method = adapter(kind)
    if "exhibits" in plan:
        import journal_exhibits as exhibits
        exhibits.artifacts(plan["exhibits"],folder)
    if path is not None:
        require(plan==read(path) and reg["files"]==validate(plan,path.parent),
                "The plan or its inputs no longer match registration")
    file = folder/"observations.json"
    ensure_unlinked(file)
    results = None
    if command in ("run","replay"):
        require(path is not None,"Select the registered plan beside its original inputs")
        if command=="run":
            require(not file.exists(),"Analysis is frozen. Use replay to compare measurements.")
        implementation = study_code(kind,plan)
        values = raw(method,cfg,path.parent,kind)
        if "validation" in plan:
            import journal_trials
            trial=journal_validation.inputs(path.parent,plan["validation"])
            values["validation"]=journal_trials.assess(path.parent,cfg,trial)
        if "exhibits" in plan:
            values["exhibits"]=exhibits.read_tables(plan["exhibits"],path.parent,reg["files"])
        require(implementation==study_code(kind,plan) and plan==read(path) and reg["files"]==validate(plan,path.parent),
                "The implementation or an input changed during measurement")
        if command == "run":
            results = analysis_tables(method,plan,values)
            signed(file, registration=reg["sha256"], code=implementation, python=platform.python_version(),
                   values=values)
    if not file.exists():
        require(command in ("verify","register"),"Run the registered experiment before continuing")
        return reg,None,None
    source = checked(file)
    require(source["registration"]==reg["sha256"], "The measurements belong to a different plan")
    if command=="replay":
        require(digest(values)==digest(source["values"]), "Fresh measurements differ from those on file")
    if results is None:
        results = analysis_tables(method,plan,source["values"])
    return reg,source,results

"""Freeze a question and design before measurement. Keep raw input separate from the author packet."""
from datetime import datetime, timezone
import json
from pathlib import Path
import platform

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
    require(set(plan)=={"kind","config","hypothesis","alternative","test","limits","data","human_data"},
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
    return {name: digest_file(Path(__file__).with_name(name+".py")) for name in names}


def register(project, path):
    file = project/"journal"/"protocol.json"
    ensure_unlinked(file)
    require(not file.exists(),"A study is already registered. Select a fresh project.")
    question = research.read_project(project/"research.json")["question"]
    plan = read(path)
    files = validate(plan,path.parent)
    require(len(files)==len(set(files.values())), "Duplicate input content")
    file.parent.mkdir(exist_ok=True)
    scope={"interval_scope":"within_phase"} if plan["kind"]=="measurements" else {}
    signed(file, question=question, plan=plan, files=files,**scope,
           registered=datetime.now(timezone.utc).isoformat())


def raw(method, cfg, root, kind):
    if kind=="oscillators":
        return method.measure(cfg)
    return method.measure(cfg,root)


def current(folder,kind,source,*,replayed=False):
    """A newer implementation needs a matching fresh run. Preserve the original measurement record."""
    active=code(kind)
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


def inspect(project, command, path=None):
    folder = project/"journal"
    reg = checked(folder/"protocol.json")
    require(reg["question"]==research.read_project(project/"research.json")["question"],
            "The registered question changed")
    plan = reg["plan"]
    kind,cfg = plan["kind"],plan["config"]
    method = adapter(kind)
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
        implementation = code(kind)
        values = raw(method,cfg,path.parent,kind)
        require(implementation==code(kind) and plan==read(path) and reg["files"]==validate(plan,path.parent),
                "The implementation or an input changed during measurement")
        if command == "run":
            results = method.analyze(cfg,values)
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
        results = method.analyze(cfg,source["values"])
    return reg,source,results

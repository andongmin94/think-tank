"""A locally frozen follow-up on an existing scientific draft, before any blinded assessment."""
from datetime import datetime, timezone
import json
from pathlib import Path

from _publication_files import digest_file, ensure_unlinked
from autoresearch import digest
from events import read, sha
import journal_analysis as analysis
from journal_values import require
from study_replication import checked, resolve_source

COMMANDS=("plan-followup","followup","replay-followup")


def adapter(kind):
    if kind=="linkage":
        import journal_entry as method
    elif kind=="oscillators":
        import journal_shape as method
    elif kind=="thresholds":
        import journal_transfer as method
    else:
        import journal_repetition as method
    return method


def file_map(root,files):
    require(0<len(files)<=100 and len(set(files))==len(files),"Provide distinct inputs")
    checks={name:digest_file(resolve_source(root,name)) for name in files}
    require(len(set(checks.values()))==len(files),"Duplicate follow-up inputs")
    return checks


def identity(folder,reg,source,article,path,method):
    ensure_unlinked(path)
    plan=read(path)
    require(set(plan)=={"kind","hypothesis","criterion","limits","config"}
            and plan["kind"]==reg["plan"]["kind"] and all(
                isinstance(plan[key],str) and 12<=len(plan[key])<=1500 and plan[key].isprintable()
                for key in ("hypothesis","criterion","limits")),"Specify the prediction, rule and scope of the follow-up")
    files=method.validate(plan["config"],reg,source,path.parent)
    if plan["kind"]!="linkage":
        require(set(files.values()).isdisjoint(reg["files"].values()),"The follow-up reuses an original input")
    return dict(plan=plan,files=files,observations=source["sha256"],primary=sha(article),
                code=digest_file(Path(method.__file__)))


def selection_code(folder,spec,active):
    """Keep the score engine used in the original prompts, including already exported studies."""
    if "selection_code_sha256" in spec:
        return spec["selection_code_sha256"]
    manifest=folder/"bundle.json"
    ensure_unlinked(manifest)
    if not manifest.exists():
        return active
    supplement=folder/"S1_File.json"
    ensure_unlinked(supplement)
    require(checked(manifest)["files"][supplement.name]==digest_file(supplement),"Edited supplement")
    return read(supplement)["followup"]["settings"]["selection_code_sha256"]


def prepare(folder,reg,source,article,command,path):
    file=folder/"followup-plan.json"
    observed=folder/"followup.json"
    for item in (file,observed):
        ensure_unlinked(item)
    if command=="plan-followup":
        require(not file.exists() and not (folder/"review.request.json").exists(),
                "Register one follow-up before independent assessment")
        method=adapter(reg["plan"]["kind"])
        record=identity(folder,reg,source,article,path,method)
        cfg=record["plan"]["config"]
        if "selection" in cfg:
            record["selection_code_sha256"]=method.settings(cfg)["selection_code_sha256"]
        analysis.signed(file,registered=datetime.now(timezone.utc).isoformat(),**record)
    if not file.exists():
        require(not observed.exists(),"Missing follow-up registration")
        return None,None
    method=adapter(reg["plan"]["kind"])
    spec=checked(file)
    require(spec["observations"]==source["sha256"] and spec["primary"]==sha(article)
            and spec["code"]==digest_file(Path(method.__file__)),
            "The initial measurements, primary text or follow-up method changed")
    cfg=spec["plan"]["config"]
    active=method.settings(cfg)["selection_code_sha256"] if "selection" in cfg else None
    recorded=selection_code(folder,spec,active) if active else None
    if not observed.exists():
        require(active==recorded,"The registered score engine changed before measurement")
    if command in ("followup","replay-followup"):
        require((command=="replay-followup")==observed.exists(),"Choose followup for a new run or replay-followup to compare")
        expected={k:v for k,v in spec.items() if k not in ("sha256","registered","selection_code_sha256")}
        require(expected==identity(folder,reg,source,article,path,method),"Changed follow-up plan or inputs")
        new=method.measure(spec["plan"]["config"],reg,source,path.parent)
        # Check the JSON representation readers actually receive, including nested count arrays.
        new=json.loads(json.dumps(new,allow_nan=False))
        require(expected==identity(folder,reg,source,article,path,method),"Inputs changed while collecting follow-up")
        if active:
            require(active==method.settings(cfg)["selection_code_sha256"],"Score engine changed during calculation")
        method.analyze(spec["plan"]["config"],reg,source,new)
        if command=="followup":
            analysis.signed(observed,registration=spec["sha256"],values=new)
        else:
            require(digest(new)==digest(checked(observed)["values"]),"Follow-up measurements changed")
    if not observed.exists():
        return spec,None
    saved=checked(observed)
    require(saved["registration"]==spec["sha256"],"Follow-up results refer to another plan")
    if active!=recorded:
        current=analysis.replay_matches(folder/"followup-replay.json",saved["sha256"],active,
                                        command=="replay-followup")
        require(current or command in ("verify","replay","reproduce","check-texts"),
                "The score engine changed. Use replay-followup with the registered plan.")
        spec=dict(spec,selection_code_sha256=recorded,current_code=current)
    return spec,saved["values"]


def attach(reg,source,results,spec,values,book):
    plan=spec["plan"]
    method=adapter(plan["kind"])
    extra=method.analyze(plan["config"],reg,source,values)
    detail=dict(design={k:v for k,v in plan.items() if k!="config"},local_record=spec["registered"],
                inputs=list(spec["files"].values()),analysis_code_sha256=spec["code"],
                settings=method.settings(plan["config"]),observations=extra.pop("public"))
    if "selection_code_sha256" in spec:
        detail["settings"]["selection_code_sha256"]=spec["selection_code_sha256"]
    if "datasets" in extra:
        book["datasets"]=[*book.get("datasets",[]),*extra["datasets"]]
    return dict(results,followup=detail,followup_methods=[
        f"After analyzing the original data, we recorded an additional comparison locally on {spec['registered'][:10]} UTC "
        "before running it. This was a follow-up to the original analysis. "+plan["hypothesis"],
        plan["criterion"],*extra["methods"],plan["limits"]],
        abstract=results["abstract"]+" "+extra["abstract"],tables=results["tables"]+extra["tables"],
        results=results["results"]+extra["results"],supplement=results["supplement"]+extra["supplement"],
        audit=results["audit"]+extra["audit"],checks=results["checks"]+extra["checks"])

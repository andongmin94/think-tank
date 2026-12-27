"""Open a new revision against a reproduced, immutable prior study."""
from datetime import datetime, timezone
from pathlib import Path

from _publication_files import digest_file, ensure_unlinked
from events import read
from autoresearch import digest
from journal_analysis import signed
from journal_values import require
import research
from study_replication import checked


def utc():
    return datetime.now(timezone.utc).isoformat()


def project_packages():
    """Paper Factory starts with -S. Use only the selected interpreter's private environment."""
    import sys
    import sysconfig
    if sys.flags.no_site and sys.prefix != sys.base_prefix:
        packages = sysconfig.get_path("purelib")
        if packages not in sys.path:
            sys.path.append(packages)


def reproduced_revision(folder, inputs):
    """Verify an exported revision with the installed readers. Never execute a supplied ZIP."""
    import journal_portable
    import journal_remeasure
    project_packages()
    manifest = checked(folder / "bundle.json")["files"]
    for name in ("paper.md", "paper.tex", "S1_File.json", "S2_Code.zip", "S3_Inputs.json"):
        file = folder / name
        ensure_unlinked(file)
        require(digest_file(file) == manifest[name], "Changed revision file: " + name)
    doc = read(folder / "S1_File.json")
    require(doc["article_sha256"] == manifest["paper.md"] and doc["package_sha256"] == manifest["S2_Code.zip"]
            and doc["content_sha256"] == journal_portable.content_hash(doc), "Inconsistent revision package")
    journal_portable.check(doc)
    if inputs:
        ensure_unlinked(inputs)
    proof = journal_portable.repeat(doc, read(inputs) if inputs else {})
    current = journal_remeasure.code(proof["study"], "challenge" in doc["protocol"])
    proof["identical_recorded_code"] = current == doc["analysis_code_sha256"]
    return dict(reproduction=proof, files=manifest, article_hash=doc["article_sha256"], kind=proof["study"])


def baseline(project, path):
    """Rebuild the previous S1 from selected raw files before planning any additional tests."""
    import journal
    folder = project / "journal"
    ensure_unlinked(folder)
    require(not folder.exists() or not any(folder.iterdir()), "Use a fresh research project for reanalysis")
    ensure_unlinked(path)
    spec = read(path)
    require(set(spec) == {"previous", "inputs"}, "Select a completed journal study and its input list")
    parent = Path(spec["previous"])
    inputs = Path(spec["inputs"]) if spec["inputs"] else None
    require(parent.is_absolute() and parent.resolve() != project.resolve()
            and (inputs is None or inputs.is_absolute()), "Use absolute, separate study and data paths")
    question = research.read_project(project / "research.json")["question"]
    prior = parent / "journal"
    for name in ("bundle.json", "S1_File.json"):
        ensure_unlinked(prior / name)
    fingerprint = digest_file(prior / "S1_File.json")
    status = (reproduced_revision(prior, inputs) if (prior / "baseline.json").exists()
              else journal.execute(parent, "reproduce", path=inputs))
    proof = status["reproduction"]
    require(proof["observations_matched"] and fingerprint == status["files"]["S1_File.json"]
            and fingerprint == digest_file(prior / "S1_File.json") and spec == read(path),
            "Reproduced study does not match the selected supplement")
    folder.mkdir(exist_ok=True)
    signed(folder / "baseline.json", previous=str(parent), question=question,
           supplement=fingerprint, article=status["article_hash"], kind=status["kind"],
           proof=proof, recorded=utc())
    return initial(checked(folder / "baseline.json"))


def initial(base):
    return dict(kind=base["kind"], article=base["question"], requests=0, token=None, references=0,
                records=0, errors=[], notes=["기존 원자료에서 재현한 결과로 별도 연구를 시작했습니다."],
                author_checks=[], next_stage="plan-revision", accepted_as_written=False,
                corrections_verified=False, current_code=True, baseline=base["proof"], revision=True)


def screen(plan, previous):
    """Check the planned comparison against the earlier study before freezing the new design."""
    from importlib import import_module
    from journal_remeasure import MODULES
    kind, cfg = plan["kind"], plan["config"]
    require(previous["protocol"]["kind"]==kind,"The study type differs from the source")
    expected = import_module(MODULES[kind][0]).inputs(cfg, previous)
    if kind=="linkage":
        panels=cfg["panels"]
        reference=previous["observations"]
        require(reference["cohorts"]["threshold"] in cfg["thresholds"] and panels
                and len(panels)==len(previous["followup"]["observations"]),
                "Retain the reference panels and exposure threshold in the sensitivity grid")
        for panel,old in zip(panels,previous["followup"]["observations"],strict=True):
            require(all(panel[k]==old[k] for k in ("name","period"))
                    and any((row["name"],row["period"])==(panel["name"],panel["period"])
                            and row["minutes"] in [1440*g for g in cfg["gaps"]]
                            for row in reference["samples"]), "Retain each reference window and gap")
        require(plan["human_data"],"Behavioral histories require a review of human data safeguards")
    elif kind=="measurements":
        columns=cfg["matrices"]
        labels=[x["label"] for x in columns["scores"]]
        require(len(set(labels))==len(labels)>=2 and columns["fixed"] in labels
                and len(expected)==len(labels)+2, "Name a fixed alternative and distinct matched candidates")
    elif kind=="thresholds":
        require(len(set(map(tuple,cfg["ranges"])))==len(cfg["ranges"])
                and len(expected)==len(previous["inputs_sha256"])+len(cfg["additional"]),
                "Use distinct intervals and input files")
    return sorted(expected)


def register(folder, base, path, previous):
    ensure_unlinked(path)
    target = folder / "revision-plan.json"
    ensure_unlinked(target)
    require(not target.exists(), "Start a new project to change a recorded design")
    plan = read(path)
    fields = {"hypothesis", "alternative", "test", "prior_knowledge", "limits", "data",
              "comparison", "ethics"}
    extension = previous.get("format") == "Think Tank revision S1"
    if extension:
        fields_extra = {"challenge"}
        require(plan["config"] == previous["protocol"]["config"],
                "Keep the verified comparison intact. Put new settings in challenge.")
        from journal_remeasure import validate
        validate(plan, previous)
    else:
        fields_extra = set()
    require(set(plan) == fields | {"kind", "config", "human_data"} | fields_extra and plan["kind"] == base["kind"]
            and type(plan["human_data"]) is bool and isinstance(plan["config"], dict)
            and all(isinstance(plan[key], str) and plan[key].isprintable()
                    and 12 <= len(plan[key]) <= 2400 for key in fields),
            "Identify prior knowledge, alternative, comparator, decision rule, scope and data risks")
    original = checked(Path(base["previous"]) / "journal" /
                       ("revision-plan.json" if extension else "protocol.json"))
    require(not original["plan"]["human_data"] or plan["human_data"], "Retain human data safeguards")
    screen(plan,previous["baseline"] if extension else previous)
    signed(target, baseline=base["sha256"], question=base["question"], plan=plan, registered=utc(),
           report_version=3 if extension else 2)


def reuse_scope(plan,previous,inputs=None):
    """Compare file contents and source-specific entry windows without reading or returning any IDs."""
    messages = []
    current = set(inputs.values()) if inputs is not None else set()
    shared = current & set(previous["inputs_sha256"].values())
    if current:
        messages.append(f"분석 입력 {len(current)}종 중 {len(shared)}종은 이전 연구와 파일 내용이 같습니다. "
                        "다른 분할이나 새 선택 규칙을 독립 자료로 해석하지 마세요.")
    elif inputs is not None:
        messages.append("수치 실험은 입력 파일 없이 계산합니다. 같은 계의 조건 변경과 새 물리계를 구분하세요.")
    exact = overlaps = 0
    if plan["kind"]=="linkage":
        target = plan["challenge"]["external"]
        dates = target["boundaries"]
        samples = previous["baseline"]["observations"]["samples"]
        windows = {tuple(item["boundaries"]) for item in samples if item["name"]==target["name"]}
        earlier = previous.get("protocol",{}).get("challenge",{}).get("external")
        if earlier and earlier["name"] == target["name"]:
            windows.add(tuple(earlier["boundaries"]))
        exact = int(tuple(dates) in windows)
        overlaps = sum(a<dates[-1] and dates[0]<b for a,_,b in windows)
        if overlaps:
            kind = "같습니다" if exact else "겹칩니다"
            messages.append(f"추가 표본의 모집 기간이 같은 출처의 이전 분석과 {kind}. "
                            "대상 코드를 일부 제외해도 처음 보는 기간으로 볼 수 없습니다.")
        messages.append("파일과 모집 기간 비교만으로 사람의 중복 여부나 추적 기간의 독립성은 확인되지 않습니다.")
    return dict(measured=inputs is not None,files=len(current),reused_files=len(shared),
                overlapping_windows=overlaps,identical_window=bool(exact),notes=messages)


def execute(project, command, path, consent, preview):
    folder = project / "journal"
    base = checked(folder / "baseline.json")
    project_packages()
    previous = Path(base["previous"]) / "journal/S1_File.json"
    ensure_unlinked(previous)
    require(digest_file(previous) == base["supplement"] and research.read_project(
        project / "research.json")["question"] == base["question"], "Question or baseline changed")
    state = initial(base)
    state["baseline_digest"] = base["supplement"]
    state["question_id"] = digest(" ".join(base["question"].casefold().split()))
    prior = read(previous)
    if command == "plan-revision":
        register(folder, base, path, prior)
    plan = folder / "revision-plan.json"
    ensure_unlinked(plan)
    if not plan.exists():
        require(command == "verify", "Record the new comparisons before measuring them")
        return state
    reg = checked(plan)
    require(reg["baseline"] == base["sha256"], "The design refers to a different source")
    design = reg["plan"]
    if "challenge" in design:
        state["reuse"] = reuse_scope(design, prior)
    state.update(next_stage="reanalyze", design=design["test"], prior_knowledge=design["prior_knowledge"],
                 comparison=design["comparison"], alternative=design["alternative"], limits=design["limits"],
                 data_risks=design["ethics"])
    if command == "plan-revision":
        return state
    if "challenge" in design:
        return analyze(folder, base, prior["baseline"], reg, state, command, path, consent, preview, prior)
    return analyze(folder, base, prior, reg, state, command, path, consent, preview)


def analyze(folder, base, previous, reg, state, command, path, consent, preview, reproduced=None):
    import journal_remeasure as method
    file = folder / "revision-data.json"
    replay = folder / "revision-replay.json"
    for f in (file, replay):
        ensure_unlinked(f)
    kind = base["kind"]
    if command in ("reanalyze", "replay-revision"):
        import sys
        ensure_unlinked(path)
        create = command == "reanalyze"
        require(file.exists() != create, "Measure once before replay")
        code = method.code(kind, reproduced is not None)
        values = method.measure(reg["plan"], previous, read(path), reproduced if create else None)
        require(method.code(kind, reproduced is not None) == code and reg == checked(folder / "revision-plan.json"),
                "Analysis code or design changed during execution")
        if create:
            signed(file, protocol=reg["sha256"], python=sys.version.split()[0], code=code,
                   measured=utc(), **values)
        else:
            prior = checked(file)
            # An optional exclusion can add a sensitivity panel. Every original count must still match.
            extra = {}
            if kind == "linkage" and "disjoint" not in prior["observations"] and prior["observations"]["overlaps"]:
                extra["disjoint"] = values["observations"].pop("disjoint")
            require(all(values[key] == prior[key] for key in values) and prior["protocol"] == reg["sha256"],
                    "Reanalysis disagrees with recorded measurements or inputs")
            from autoresearch import write_atomic
            record = dict(data=prior["sha256"], code=code, extra=extra)
            if replay.exists():
                require(checked(replay)["extra"]==extra,"The additional exclusion panel changed")
            import json
            write_atomic(replay, json.dumps(dict(record, sha256=digest(record))).encode(), new=False)
    if not file.exists():
        require(command == "verify", "Run the new measurements first")
        return state
    source = checked(file)
    require(source["protocol"] == reg["sha256"], "Measurements belong to a different plan")
    if reproduced is not None:
        state["reuse"] = reuse_scope(reg["plan"],reproduced,source["inputs"])
    current = method.code(kind, reproduced is not None)
    match = current == source["code"]
    if replay.exists():
        proof = checked(replay)
        require(proof["data"] == source["sha256"],"Replay belongs to a different measurement")
        source = dict(source,observations={**source["observations"],**proof["extra"]},code=proof["code"])
        match |= proof["data"] == source["sha256"] and proof["code"] == current
    state.update(next_stage="evidence", current_code=match, measurement_id=digest(source["observations"]),
                 notes=[*state["notes"], "추가 비교와 민감도 분석에 쓴 입력과 계산 결과를 기록했습니다."])
    if command in ("reanalyze", "replay-revision"):
        return state
    require(match or command == "verify", "Replay the changed analysis before continuing")
    if reproduced is not None:
        source["notice"] = reproduced.get("third_party_notice") or reproduced.get("additional",{}).get("third_party_notice")
    return complete(folder, previous, reg, source, state, command, path, consent, preview)


def complete(folder, previous, reg, source, state, command, path, consent, preview):
    import journal_sources as literature
    import journal_revision as review
    import journal_verify
    plan = reg["plan"]
    result = review.report(plan,previous,source["observations"],version=reg.get("report_version",1))
    state.update(article=result["abstract"], criterion_met=result["criterion_met"], notes=result["audit"],
                 experiment=result["diagnostic"], baseline_verified=True, human_data=plan["human_data"])
    state["arithmetic"] = journal_verify.verify(previous)
    index = folder / "literature.json"
    evidence = folder / "evidence.json"
    refs = folder / "references.json"
    for f in (index,evidence,refs):
        ensure_unlinked(f)
    if command == "queries":
        queries = literature.search_plan(read(path))["queries"]
        require(not evidence.exists() and not index.exists(), "The literature is already selected")
        return dict(state,next_stage="search",preview="\n".join(queries),token=digest(queries))
    if command == "search":
        literature.search(folder,read(path),consent)
    if command in ("evidence","check-texts"):
        literature.attach(folder,path,reg["sha256"],verify=command=="check-texts")
    if not evidence.exists():
        require(command in ("verify","search"), "Attach full texts after checking study results")
        if index.exists():
            state["records"] = len(read(index)["records"])
        return state
    book = literature.bind(folder,reg["sha256"])
    state.update(references=len(book["works"]), records=book.get("total",0),next_stage="references")
    if command == "references":
        require(not (folder/"redraft.request.json").exists(), "Keep the cited edition fixed after drafting")
    literature.annotate(folder,book,path if command=="references" else None)
    if not refs.exists():
        require(command in ("verify","evidence","check-texts"), "Complete the source and data references")
        return state
    return review.execute(folder,previous,reg,source,result,book,state,command,path,consent,preview)

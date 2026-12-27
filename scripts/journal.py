"""Registered analysis, evidence-based writing, one blind internal assessment and targeted corrections."""
import argparse
import json
from pathlib import Path
import re
import sys

from _publication_files import ensure_unlinked
import _scholar_model as model
from autoresearch import digest
from event_prepare import locked
from events import read, sha
import journal_analysis as analysis
import journal_sources as literature
import journal_details as details
import journal_followup as followup
import journal_response as response
import journal_writing as writing
from journal_values import require, table
from study_replication import checked

INPUTS=("sensor-plan","sensor-reserve","sensor-run","sensor-check","sensor-paper","sensor-prepare",
        "venues","target","paired-check","refine","plan-validation","baseline","plan-revision","reanalyze","replay-revision","additional-analysis","register","run","replay","queries","search","evidence","check-texts","context","references","correct",
        "provenance","check-archives","prepare","author",*followup.COMMANDS)
PROSE=("write","revise","polish","integrate","respond")
REASSESS=("redraft","scrutinize","amend","referee","rereview","postcheck","evidence-review")


def changes(before,after):
    return {k:dict(before=v,after=after[k]) for k,v in before.items() if v!=after[k]}


def prompt_id(packet,schema):
    return digest(dict(prompt=packet, schema=schema))


def exploratory(folder,plan,extra,taken):
    """Add new public checks after the audit without editing the registered results."""
    import journal_exhibits
    require("validation" in plan and "exhibits" in plan
            and set(extra)=={"profiles","artifacts","methods","description","tables"}
            and extra["profiles"]==plan["validation"]["files"]["profiles"]
            and extra["tables"] and extra["artifacts"] and extra["methods"]
            and isinstance(extra["methods"],list)
            and not set(extra["artifacts"]).intersection(plan["exhibits"]["artifacts"])
            and all(isinstance(v,str) and v.strip() and v.isprintable()
                    for v in [extra["description"],*extra["methods"]]),
            "Use the original cases and separate files for exploratory comparisons")
    journal_exhibits.artifacts(extra,folder)
    titles=set(taken)
    for t in extra["tables"]:
        require(table(**t)==t and t["title"] not in titles and t["title"].strip()
                and all(v.isprintable() for v in (t["title"],t["note"])),
                "Use distinct names and complete aggregate tables for exploratory comparisons")
        titles.add(t["title"])


def provenance(folder,source,path,plan,results):
    """Document the public input mapping before revision. Never read from a user path in a prompt."""
    file=folder/"context.json"
    ensure_unlinked(file)
    if path:
        require(not (folder/"revise.request.json").exists() and not file.exists(),
                "Add public input descriptions once, before revision")
        rows=read(path)
        additions={}
        if isinstance(rows,dict):
            require(set(rows)=={"definitions","exploratory"},"Add the public inputs and separate exploratory checks")
            taken=[t["title"] for t in results["tables"]+results["supplement"]]+["Input definitions"]
            exploratory(folder,plan,rows["exploratory"],taken)
            additions["exploratory"]=rows["exploratory"]
            rows=rows["definitions"]
        require(isinstance(rows,list) and 1<=len(rows)<=100 and
                all(isinstance(r,list) and len(r)==3 and all(
                    isinstance(t,str) and 1<=len(t)<=1200 and t.isprintable() for t in r) for r in rows),
                "Supply a list of public source, field mapping and preprocessing descriptions")
        item=table("Input definitions",["Source","Fields","Processing"],rows,
                   "Descriptions of the public inputs and analytical transformations. No individual records.")
        analysis.signed(file,observations=source["sha256"],table=item,**additions)
    if file.exists():
        item=checked(file)
        require(item["observations"]==source["sha256"],"Input definitions no longer match observations")
        extra=item.get("exploratory")
        if extra and not path:
            import journal_exhibits
            journal_exhibits.artifacts(extra,folder)
        return item["table"],extra
    return None,None


def request_history(folder,stage,key):
    """An unanswered request may only be retried against the same input with a fresh token."""
    first=folder/(stage+".request.json")
    count=int(first.exists())+len(list(folder.glob(stage+".*.request.json")))
    for n in range(1,count+1):
        file=first if n==1 else folder/f"{stage}.{n}.request.json"
        ensure_unlinked(file)
        item=checked(file)
        require(item["stage"]==stage and item["input"]==key and item.get("attempt",1)==n,
                f"The {stage} request and the evidence no longer match")
    return count,digest(dict(input=key,stage=stage,attempt=count+1)) if count else key


def call(folder, stage, packet, schema, *, attempt=1):
    """Each explicit request stays recorded even if the transport fails. No automatic retries."""
    name=stage if attempt==1 else f"{stage}.{attempt}"
    path=folder/(name+".request.json")
    ensure_unlinked(path)
    token=prompt_id(packet,schema)
    require(not path.exists(),"An attempt was already registered. Inspect it before any new request.")
    flags={"ordered_citations":True} if stage=="review" and attempt==1 else {}
    analysis.signed(path,stage=stage,input=token,**flags,**({"attempt":attempt} if attempt>1 else {}))
    answer=model.request(packet,schema,folder.parent,batched=True,timeout=900)
    model.validate_response(answer,schema,batched=True)
    analysis.signed(folder/(stage+".json"),stage=stage,input=token,response=answer,
                    **({"attempt":attempt} if attempt>1 else {}))


def edit(narrative, record, supplement=(), *, apply=False):
    require(record["original"]==digest(narrative),"Editorial correction belongs to a different text")
    updated=dict(narrative)
    definitions=next((t["rows"] for t in supplement if t["title"]=="Input definitions"),[])
    columns={"fields":1,"processing":2} if definitions else {}
    for name,index in columns.items():
        updated[name]=[r[index] for r in definitions]
    require(1<=len(record["edits"])<=25,"Specify one or more corrections")
    for correction in record["edits"]:
        require(set(correction)=={"field","before","after"},"Specify an exact passage")
        field=correction["field"]
        src,dst=correction["before"],correction["after"]
        require(field in updated and all(isinstance(t,str) and t.strip() and t.isprintable()
                                           for t in (src,dst)) and src!=dst,"Use plain text corrections")
        rows=updated[field]
        parts=[rows] if isinstance(rows,str) else rows
        require(sum(p.count(src) for p in parts)==1,"The selected phrase must occur once")
        revised=[p.replace(src,dst) for p in parts]
        if field in columns:
            protected=r"https?://\S+|[a-fA-F0-9]{64}|[-+]?\d+(?:\.\d+)?"
            for old,new in zip(parts,revised,strict=True):
                require(old==new or (len(new)<=1200 and "|" not in new and
                        not re.fullmatch("[a-fA-F0-9]{64}",old) and
                        re.findall(protected,old)==re.findall(protected,new)),
                        "Keep the recorded numbers, digests and sources in the input descriptions")
        updated[field]=revised[0] if isinstance(rows,str) else revised
    edited={index:updated.pop(name) for name,index in columns.items()}
    model.validate_response(updated,writing.NARRATIVE,batched=True)
    if apply:
        for index,values in edited.items():
            for row,detail in zip(definitions,values,strict=True):
                row[index]=detail
    return updated


def advance(folder,reg,source,results,book,command,consent,*,edit_path=None,preview=False,carried=None,capture=None):
    answers={}
    before=None
    narrative=carried["narrative"] if carried else None
    article=reviewed=""
    errors=[]
    blocks=order=[]
    next_stage=token=packet=None
    action=False
    attempts=0
    interrupted=[]
    required=[]
    followup_current=True
    correction=folder/"correction.json"
    ensure_unlinked(correction)
    kind=reg["plan"]["kind"]
    if command=="correct":
        require(not (folder/"review.request.json").exists() and not correction.exists(),
                "Make an exact local correction once before the independent assessment")
    for stage in (("review",) if carried else writing.STAGES):
        path=folder/(stage+".json")
        attempt=folder/(stage+".request.json")
        for f in (path,attempt):
            ensure_unlinked(f)
        if stage=="polish" and not (errors or answers["check"]["issues"]):
            continue
        if stage=="integrate":
            spec,values=followup.prepare(folder,reg,source,article,command,edit_path)
            if spec is None:
                continue
            followup_current=spec.get("current_code",True)
            if values is None:
                next_stage="followup"
                break
            results=followup.attach(reg,source,results,spec,values,book)
        if stage in ("respond","resolve") and not required:
            break
        if (stage=="respond" and results.get("validation") and (command=="export" or (folder/"bundle.json").is_file())
                and not (folder/"respond.request.json").exists()):
            # Preserve the independently read version, including adverse findings.
            # A subsequent revision belongs in its own project.
            break
        if stage=="respond":
            results=response.enrich(folder,reg,results,answers["review"],command,edit_path)
            action |= command in ("provenance","check-archives")
        # Earlier signed inputs must retain their original wording through the blind assessment.
        if kind=="measurements" and (stage=="respond" or
                stage in ("write","integrate","review") and reg.get("interval_scope") in ("within_phase","explicit_levels")):
            results=details.describe_intervals(results,explicit=bool(carried) or reg.get("interval_scope")=="explicit_levels")
        if stage=="write" and results.get("exhibits"):
            results=details.assessment_methods(reg["plan"],results)
        if stage=="review":
            results=details.assessment_methods(reg["plan"],results)
            if carried or command=="refine" or (folder/"reporting.json").exists():
                import journal_refine
                if not carried:
                    results=details.describe_intervals(results)
                results=journal_refine.apply(folder,reg,results,command,edit_path,carried)
                action |= command=="refine"
            if command=="target" or (folder/"target.json").exists():
                import journal_target
                book.update(journal_target.attach(folder,edit_path,book,narrative,command=="target",results["tables"]))
                action |= command=="target"
            if command=="correct":
                record=dict(original=digest(narrative),edits=read(edit_path))
                revised=edit(narrative,record,results["supplement"])
                issues=writing.article(reg,source,results,book,revised)[1]
                issues.extend(writing.input_issues(reg,revised))
                require(not issues,"; ".join(issues))
                analysis.signed(correction,**record)
                action=True
            if correction.exists():
                narrative=edit(narrative,checked(correction),results["supplement"],apply=True)
            blocks,errors,order=writing.article(reg,source,results,book,narrative)
            if results.get("validation"):
                blocks=[(kind,re.sub(r"(?<=[?!])\. ", " ", value) if kind=="reference" else value)
                        for kind,value in blocks]
            errors.extend(writing.input_issues(reg,narrative))
            article=writing.render(blocks)
            if errors:
                require(not attempt.exists(),"An assessed text has broken references or sections")
                next_stage="correct"
                break
            reviewed=article
            before=narrative
            # Check the public numerical packet before spending an independent assessment.
            import journal_export as export
            export.journal_verify.verify(export.supplement(reg,source,book,results,order))
        if stage=="integrate":
            feedback=dict(expected_tables=len(results["tables"]),additional_design=results["followup"]["design"])
        elif stage in ("revise","polish"):
            feedback=dict(technical=answers["audit" if stage=="revise" else "check"],
                          formatting=errors,expected_tables=len(results["tables"]))
        elif stage in ("respond","resolve"):
            feedback=required
        else:
            feedback=None
        ordered=stage=="review" and (not attempt.exists() or checked(attempt).get("ordered_citations"))
        packet,schema=writing.request(stage,reg,source,results,book,article,narrative,feedback,
                                      changes(before,narrative) if stage=="resolve" else None,
                                      citation_order=order if ordered else None)
        signature=prompt_id(packet,schema)
        count,confirmation=request_history(folder,stage,signature)
        if command==stage:
            require(consent==confirmation,"The exact input requires fresh confirmation for each attempt")
            require(not path.exists(),"Stage already completed")
            call(folder,stage,packet,schema,attempt=count+1)
            count+=1
            action=True
        attempts+=count
        unanswered=count-int(path.exists())
        if unanswered>0:
            interrupted.append(f"{stage} 단계에서 응답 없이 끝난 요청 {unanswered}회도 사용량에 포함했습니다.")
        if not path.exists():
            next_stage,token=stage,confirmation
            break
        record=checked(path)
        require(count>0 and record["input"]==signature and record["stage"]==stage
                and record.get("attempt",1)==count,"Changed model response")
        answer=record["response"]
        model.validate_response(answer,schema,batched=True)
        answers[stage]=answer
        if stage in PROSE:
            if stage=="revise":
                literature.annotate(folder,book,edit_path if command=="references" else None)
                action |= command=="references"
            narrative=answer
            blocks,errors,order=writing.article(reg,source,results,book,narrative)
            if stage=="respond":
                errors.extend(writing.input_issues(reg,narrative))
            article=writing.render(blocks)
        elif stage=="audit":
            context,extra=provenance(folder,source,edit_path if command=="context" else None,reg["plan"],results)
            results=details.complete(reg,source,results,answer["experiment"],context)
            if extra:
                results["supplement"].extend(extra["tables"])
                results["methods"].append("We also ran exploratory checks after examining the validation outcomes. "
                                          "These changes do not enter the original decision rules.")
                results["methods"].extend(extra["methods"])
                results["package_note"]+=" "+extra["description"]
                results["exploratory"]=dict(profiles=extra["profiles"],artifacts=extra["artifacts"],
                    tables={t["title"]:digest(t) for t in extra["tables"]})
                results["checks"].append("Exploratory tables link to the original case file and separate code. "
                                         "The study-specific check must be run separately to verify their values.")
            action |= command=="context"
        elif stage=="check":
            if errors or answer["issues"]:
                results=details.technical_appendix(reg,source,results)
        elif stage=="review":
            required=response.issues(answer)
            if (answer["verdict"]=="accept")!=bool(not required):
                errors.append("The recommendation and required changes are inconsistent")
                next_stage="inconsistent"
                break
    if command in (*writing.STAGES,"refine","target","correct","context","references","provenance","check-archives"):
        require(action,"Finish the preceding stage first")
    for step in set(writing.STAGES)-answers.keys():
        require(not (folder/(step+".json")).exists(),"An earlier stage is missing")
        if step!=stage:
            require(not (folder/(step+".request.json")).exists(),"An earlier request is missing")
    flags=["저자 영문명·소속과 주소·교신 이메일 및 교신저자 ORCID 확인",
           "저자별 기여·이해관계·연구비와 AI 사용 내역 확인",
           "자료 및 분석 코드 제공 권한과 접근 방법", "투고 전 저자 전원의 최종 검토와 동의"]
    if reg["plan"]["human_data"]:
        flags.insert(0,"사람에게서 나온 자료의 심의·면제 근거와 공개 범위 확인")
    resolution=answers.get("resolve")
    review=answers.get("review")
    revision_ok=(resolution is not None and review["verdict"]!="reject" and
                 resolution["status"]=="resolved" and not resolution["remaining"])
    state=dict(next_stage=next_stage,token=token,requests=attempts,kind=kind,article=article,errors=errors,
               current_code=followup_current,
               followup="followup" in results,required=required,archives=len(results.get("archives",[])),
               reviewed_hash=sha(reviewed) if reviewed and review else None,
               article_hash=sha(article) if article else None,author_checks=flags,
               notes=[*results["audit"],*interrupted],review=review,resolution=resolution,experiment=results.get("diagnostic"),
               references=len(book["works"]),records=book.get("total",0),accepted_as_written=bool(
                   review and review["verdict"]=="accept" and not errors and article==reviewed),
               corrections_verified=revision_ok and not errors)
    if carried:
        state.update(refined=True,parent_article=carried["origin"]["article"],
                     previous_requests=carried["origin"]["requests"])
    if "target" in book:
        import journal_target
        state["target"]=journal_target.summary(book,blocks)
        state["notes"].append("투고지 추가 대조 · "+state["target"]["name"]+" · "
                              +str(len(state["target"]["evidence"]["comparisons"]))+"편 · 등록 후 문헌 확인")
    if "report_view" in results:
        import journal_reporting
        state["report_view"]=results["report_view"]
        state["report_tables"]=[t for t in results["supplement"] if t["title"] in (
            journal_reporting.DECISIONS,journal_reporting.DIRECTIONS,journal_reporting.SCOPE)]
    if capture is not None:
        capture.update(reg=reg,source=source,results=results,book=book,narrative=before)
    if preview and token:
        state["preview"]=packet
    if command in followup.COMMANDS:
        require(next_stage=="followup" or "followup" in results,"Finish the technical check and revision first")
    return state,blocks,order,results,answers


def execute(project, command, *, path=None, consent=None, preview=False, _capture=None):
    if command in ("venues","queries","search"):
        ensure_unlinked(path)
        if command=="venues" or "venues" in read(path):
            import journal_venue
            return journal_venue.find(project,command,path,consent)
    if command=="paired-check":
        from journal_robustness import local
        return local(path)
    folder=project/"journal"
    ensure_unlinked(folder)
    with locked(project):
        if command.startswith("sensor-") or (folder/"sensor-plan.json").exists():
            import journal_sensors
            return journal_sensors.execute(project,command,path,consent,preview)
        validation_lock=folder/"validation-plan.json"
        if command=="plan-validation" or (command=="verify" and validation_lock.is_file()
                                            and not (folder/"protocol.json").exists()):
            import journal_validation
            stamp=journal_validation.freeze(project,path) if command=="plan-validation" else checked(validation_lock)
            return dict(kind="measurements",next_stage="register",requests=0,article=stamp["question"],
                        validation_lock=stamp["sha256"],errors=[],notes=["외부 검증 기준 고정 · "+stamp["locked"]],
                        token=None,references=0,records=0,accepted_as_written=False,
                        corrections_verified=False,author_checks=[])
        if command=="baseline":
            import journal_round
            return journal_round.baseline(project,path)
        if (folder/"baseline.json").exists() or command in ("plan-revision","reanalyze","replay-revision"):
            import journal_round
            return journal_round.execute(project,command,path,consent,preview)
        require(command not in (*REASSESS,"additional-analysis"),"Choose a revision project for this stage")
        if command=="reproduce":
            require((folder/"bundle.json").is_file(),"Export and verify the supplement first")
        carried=None
        if (folder/"refinement.json").exists() or (command=="refine" and not (folder/"protocol.json").exists()):
            import journal_refine
            carried=journal_refine.inherit(project,command,path,_capture)
            reg,source,results=carried["reg"],carried["source"],carried["results"]
        else:
            if command=="register":
                analysis.register(project,path)
            reg,source,results=analysis.inspect(project,command,path if command in ("run","replay") else None)
        initial=dict(kind=reg["plan"]["kind"],requests=0,article="",errors=[],notes=[],token=None,
                     references=0,records=0,accepted_as_written=False,corrections_verified=False,author_checks=[])
        if "validation" in reg["plan"]:
            import journal_validation
            initial["validation_lock"]=reg["plan"]["validation"]["lock"]
            if results:
                initial["validation"]=journal_validation.display(results["validation"])
                initial["validation_detail"]=dict(parameters=results["validation"]["parameters"],
                                                  tables=source["values"]["validation"]["tables"])
        if source is None:
            return dict(initial,next_stage="run",article=reg["question"])
        if command=="queries":
            queries=literature.search_plan(read(path))["queries"]
            require(not (folder/"evidence.json").exists(),"Full texts already attached")
            return dict(initial,next_stage="search",article=results["abstract"],preview="\n".join(queries)) | {"token":digest(queries)}
        if command=="search":
            literature.search(folder,read(path),consent)
        if not carried and command in ("evidence","check-texts"):
            literature.attach(folder,path,reg["sha256"],verify=command=="check-texts",
                              prior=(results.get("validation") or {}).get("prior_work",[]))
        evidence=folder/"evidence.json"
        ensure_unlinked(evidence)
        if not carried and not evidence.exists():
            require(command in ("verify","replay","run","search"),"Attach verified full texts first")
            docs=folder/"literature.json"
            return dict(initial,article=results["abstract"],notes=results["audit"],next_stage="evidence",
                        records=len(read(docs)["records"]) if docs.exists() else 0)
        current=bool(carried) or analysis.current(folder,reg["plan"]["kind"],source,replayed=command=="replay")
        if command in (*writing.STAGES,*followup.COMMANDS,"context","references","correct","refine","target","export","provenance","prepare","author"):
            require(current,"The analysis code has changed. Reproduce the results before continuing.")
        book=carried["book"] if carried else literature.bind(folder,reg["sha256"])
        if command=="target":
            require(not book.get("target"),"This manuscript already has a selected journal")
        if "validation" in results:
            import journal_validation
            journal_validation.literature(results["validation"],book["works"])
        state,blocks,order,final,answers=advance(folder,reg,source,results,book,command,consent,
                                                edit_path=path,preview=preview,carried=carried,capture=_capture)
        if "validation" in results:
            state["validation_lock"]=initial["validation_lock"]
            state["validation"]=initial["validation"]
            state["validation_detail"]=initial["validation_detail"]
            if final.get("exploratory"):
                state["exploratory"]=final["exploratory"]
            state["comparisons"]=book.get("comparisons",[])
        state["current_code"] &= current
        state["measurement_id"]=digest(source["values"])
        state["question_id"]=digest(" ".join(reg["question"].casefold().split()))
        if reg["plan"]["kind"]=="thresholds" and command in ("replay","replay-followup"):
            import journal_frontier
            cfg=reg["plan"]["config"]
            if command=="replay":
                checks=journal_frontier.check_inputs(cfg,source["values"]["panels"],path.parent)
            else:
                follow=checked(folder/"followup-plan.json")["plan"]["config"]
                checks=journal_frontier.check_inputs(follow,final["followup"]["observations"],path.parent,
                                                      primary_interval=cfg["ranges"][0])
            state["candidate_check"]=checks
        state["exported"] = (folder/"bundle.json").is_file()
        if command=="export" or state["exported"]:
            import journal_export as export
            export.bundle(folder,state,reg,source,book,blocks,order,final,answers,create=command=="export")
            state["exported"]=True
        if command in ("prepare","author"):
            require(state["exported"],"Verify the anonymous article before preparing author files")
            ensure_unlinked(path)
            if "target" in state:
                import journal_submission
                state["author_material"]=journal_submission.prepare(state,blocks,reg["plan"]["human_data"],read(path),
                                                                     draft=command=="prepare")
            else:
                import journal_author
                require(command=="author","Choose a journal profile before making an author draft")
                state["author_material"]=journal_author.prepare(state,blocks,reg["plan"]["human_data"],read(path))
        if command=="reproduce":
            from journal_reproduce import reproduce
            proof=reproduce(folder/"S1_File.json",path)
            state["reproduction"]=proof
            unit={"linkage":"표본","measurements":"표본","oscillators":"계산 쌍","thresholds":"자료"}[proof["study"]]
            code="기록된 분석 코드와 일치" if proof["identical_recorded_code"] else "분석 코드 변경 후 같은 값 재현"
            counts=(f"과제 {proof['original_units']}개 · 후속 과제 {proof['additional_units']}개"
                    if "original_units" in proof else
                    f"{unit} {proof['primary_samples']}개 · 후속 {proof.get('additional_samples',0)}개")
            scope="사례별 예측과 측정값부터 재현" if "validation" in results else "원자료부터 재현"
            state["notes"]=[f"{scope} · 입력 파일 {proof['files']}개 · {counts} · {code}",*state["notes"]]
        if "candidate_check" in state:
            state["notes"]=[*state["notes"],f"별도 순위 계산으로 검증한 임계값 {checks['decisions']:,}개 · "
                             f"검증 표본 후보 {checks['validation_candidates']:,}개"]
        return state


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=[*INPUTS,"verify","export","reproduce",*writing.STAGES,*REASSESS])
    parser.add_argument("project",type=Path)
    parser.add_argument("--plan",type=Path)
    parser.add_argument("--allow-codex",metavar="PACKET_SHA256")
    parser.add_argument("--allow-search",metavar="QUERIES_SHA256")
    parser.add_argument("--preview",action="store_true")
    args=parser.parse_args(argv)
    if ((args.command!="reproduce" and (args.command in INPUTS)!=bool(args.plan))
            or (args.command in (*writing.STAGES,*REASSESS))!=bool(args.allow_codex)
            or (args.command=="search")!=bool(args.allow_search)
            or args.preview and args.command!="verify"):
        parser.error("Check the stage, plan and confirmation options")
    try:
        status=execute(args.project,args.command,path=args.plan,
                       consent=args.allow_codex or args.allow_search,preview=args.preview)
        print(json.dumps(status,allow_nan=False))
    except (ValueError,TypeError,OSError,KeyError,IndexError,ArithmeticError,StopIteration) as exc:
        print(json.dumps({"error":str(exc)}),file=sys.stderr)
        return 2
    return 0


if __name__=="__main__":
    sys.exit(main())

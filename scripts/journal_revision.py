"""Compose a measured revision, keep independent assessment records tied to the actual text."""
from copy import deepcopy
from importlib import import_module
import re

from _publication_files import ensure_unlinked
import _scholar_model as model
from autoresearch import digest
from events import read, sha
from journal_analysis import signed
import journal_response
import journal_sources
from journal_values import require
import journal_writing as writing
from study_replication import checked

from journal_portable import REPORTS


def report(plan,previous,observations,*,version=2):
    adapter = import_module(REPORTS[plan["kind"]])
    result = dict(adapter.report(plan["config"],previous,observations),revision=True)
    require(version in (1,2,3),"Unknown report version")
    # Previous packets are immutable. Apply new reporting rules from the design that introduced them.
    if version>=2:
        reporting(plan,observations,result)
    if version==3:
        from journal_challenge import extend
        result = extend(result,plan,previous,observations)
    return result


def reporting(plan,observations,result):
    """Expose the decision cost, risk set and available verification route in new manuscripts."""
    from statistics import fmean
    from journal_values import number
    kind=plan["kind"]
    cfg=plan["config"]
    if kind=="measurements":
        outer=[r for r in observations["rows"] if r["panel"]==2]
        gains=[r["curve"][-1][0]-r["fixed"] for r in outer]
        fits=(cfg["splits"]-1)*len(cfg["policies"])
        result["abstract"]+=(
            f" At the largest budget, {fits} logical selection fits per task yielded a mean difference "
            f"of {number(fmean(gains))} percentage points against fixed {cfg['fixed']}. Expected accuracy "
            f"was lower on {sum(x < -1e-10 for x in gains)} of {len(gains)} tasks.")
        result["methods"].append(
            "Our published-score target averages uniformly over subsets of the recorded columns. Matching "
            "column names alone does not verify case partitions or independent resampling. We first compare "
            "expected accuracy within each task, averaging over subsets and tied choices. Counts by sign "
            "and conditional losses describe task-level expectations. They give neither one-run risks nor "
            "worst-case loss bounds. At sampled budgets simulation error can reverse small differences.")
    elif kind=="oscillators":
        result["methods"]=[p.replace("The other two exact pair lengths both equal sqrt(Y + X/4) by isotropy.",
            "The product ground state is even in x with y fixed. The exchange of particles one and two "
            "therefore makes the expectation of their separation vector dotted with y vanish. Squaring "
            "y + x/2 and y − x/2 gives the same mean square Y + X/4, hence equal root mean square "
            "distances sqrt(Y + X/4).") for p in result["methods"]]
    elif kind=="linkage":
        result["methods"]=[p.replace("We checked exact, unmodified ID strings",
            "We checked ID strings, trimming outer whitespace on flattened analytics identifiers,")
            for p in result["methods"]]
        result["methods"].append(
            "Earlier arrivals have more time to acquire candidate keys. The ranked choice depends on the "
            "available keys through the end of entry. Cohort movement thus reflects selection on later "
            "activity as well as calendar time. Reference cutoffs reproduce an earlier comparison and "
            "do not identify natural boundaries. A change in a contrast of rates is distinct from a change "
            "in the fraction experiencing the outcome.")
    result["package_note"]=(
        "S2 Code. Local software checks the reported tables and can repeat the analysis with the required "
        "inputs. External access depends on rights holder permission. S3 Inputs. A separate specification "
        "lists input settings and file fingerprints without observational rows. Consult the providers for "
        "source access and applicable reuse terms.")


WRITERS = ("redraft","amend")
ASSESSMENTS = ("scrutinize","referee","rereview","postcheck","evidence-review")
SCOPE = """The intended audience is an international research journal. Test the scientific contribution
against specific close studies, the dependence and selection structure, alternative performance objectives,
the practical size of gains and losses and the limits of transfer. Check examples against their exact units
and denominators. Identify which conditions could reverse the conclusion. Separate local design records,
retrospective diagnostics, measurements on fresh inputs and genuinely external validation.
The supplied supplement excerpts are selective. Distinguish missing information here from an actual
contradiction. No journal submission, code release or human ethics decision is implied.
"""


def packet(stage,reg,source,result,book,article="",order=(),draft=None,issues=None):
    refs = [journal_sources.public(x) for x in book["works"]]
    # Send only descriptive settings and aggregate exhibits. Never include the file map, raw rows,
    # prompt history, prior manuscript, existing assessments, eligibility logs or contact information.
    plan = reg["plan"]
    protocol = {k:plan[k] for k in ("hypothesis","alternative","comparison","test","limits",
                                     "prior_knowledge","data","ethics")}
    public = dict(question=reg["question"],sources=refs,datasets=book.get("datasets",[]),
                  supporting_tables=[t for t in result["supplement"] if len(t["rows"])<=96])
    if stage in WRITERS:
        task = writing.AUTHOR+SCOPE+"""
Write a new, self-contained English manuscript. Begin with the choice a researcher actually faces.
Name the closest literature and distinguish its objective, observed unit, and comparison from ours.
Never assert priority. Use the precise source passage, not an inference from the subject of the paper.
Introduce the metrics and comparators in the opening so the fixed numerical abstract is intelligible.
Be economical. The renderer inserts the exact numerical abstract between opening and implication,
all fixed methods, the prior knowledge and test paragraphs verbatim, data and ethics statements,
all tabulated results, fixed results paragraphs, references and the S1 and S2 descriptions automatically.
Keep the supplied reading order. Include a reading for every main table. Do not restate blocks or
write headings. Use only the fields requested, in plain English with no markup apart from citations.
In new methods paragraphs explain the estimand, decision problem or justification without repeating the
recipe. Address an unfavorable result and a plausible competing interpretation. Distinguish findings
from exploratory checks. Explain the scale of the gains and costs. Describe a concrete falsification
test in discussion. Never change the sample, supply new numerical results, list prior criticisms,
refer to editing, or claim to have run analyses absent from the supplied evidence. Use original wording.
"""
        public.update(protocol=protocol,year_month_day=reg["registered"][:10],python=source["python"],
                      fixed={k:result[k] for k in ("abstract","methods","tables","results","checks")},
                      required_readings=len(result["tables"]))
        if stage=="amend":
            public.update(draft=draft,issues=issues)
            task+="""
Return all fields of the revised narrative. Address each material issue with supported analysis and
language. Preserve accurate claims and citations. Do not guess unavailable facts or claim new data.
Any changed fixed methods and captions above take precedence over the working draft. Use only R keys.
"""
        schema = writing.NARRATIVE
    else:
        require(stage in ASSESSMENTS and article and len(order)==len(refs), "Supply the complete current text")
        for ref in refs:
            ref["citation_number"] = order.index(ref["key"])+1
        # Identical instructions for every independent reading. The request does not identify a round.
        public.update(manuscript=article)
        task = writing.BLIND+SCOPE+"""
Treat this as a full scientific assessment and a technical evidence audit. Match each numbered citation
to citation_number. Check the logic, units, calculations, uncertainty, validity of comparisons and core
citations, including the closest related paper. Give a realistic verdict based solely on the supplied
work. A scientifically valid negative result is eligible. Do not make publication predictions. Put all
required corrections into the structured required array. A verdict of accept requires an empty array.
For every other verdict give at least one concrete issue in that array. Use Korean for the assessment.
"""
        schema = writing.REVIEW
    if "challenge" in plan:
        # Only aggregated exhibits reach the reader, never the raw joint histories or initial decisions.
        public["supporting_tables"] = [t for t in public["supporting_tables"]
            if not t["title"].startswith(("Joint cells","Central state counts","Calendar and code"))]
        public["figure_data"] = result["figure"]
        if stage in WRITERS:
            task += """
Express the research contribution in one testable sentence. Compare it directly to the nearest source,
identify a credible failure mechanism and give a concrete decision a reader can make. Lead with the new
paired check. State how reuse, exclusions, changing denominators and the baseline can change the answer.
Address the adverse condition and the practical size of the smallest effects. Give operational guidance
without claiming an untested selection rule. Treat methods as supplied facts and avoid repeating them.
Each reading paragraph MUST cite at least one measured cell of its own main table with a placeholder
{{row,column}}. Use one-based data row and column numbers (do not count the header). For example,
{{2,4}} inserts the value from the second row, fourth column of that paragraph's table. The application
inserts the exact value, including any minus sign. Use placeholders for ALL decimal measurements within
reading paragraphs and nowhere else. Do not copy formatted decimals in those paragraphs. Check indexing
carefully. Connect the first reading to Fig 1, whose two series are plotted directly from the first table.
Do not make a claim that can only be checked against an absent exhibit. The paper must stand on its own.
"""
            if stage=="amend":
                task += """
The fixed evidence now includes the results of follow-up checks and may contain more main tables.
Give exactly one reading per CURRENT main table. Use the CURRENT header and row order. Check that a
count refers to the correct outcome, condition, base and denominator. Never substitute the adjacent
column. Include a numeric anchor in each reading and name the contrast. State any counterexample that
alters the recommendation, including findings from the new checks. Do not use a score as a target.
Keep all other valid qualifications and all citations. Write a short, precise title within the actual scope.
"""
        else:
            task += """
Try to falsify the principal claim. Recalculate concrete contrasts from the tables. Audit the weakest
denominator and the most damaging result, the choice of independent unit, benchmark reuse, practical
effect size, alternative weighting and the adequacy of the comparator. Check the figure's underlying
point values and units against the displayed table. The figure file itself is not supplied. Assess
originality against the most directly overlapping paper. State what would change the recommendation.
Distinguish a problem in the scientific evidence from an administrative publication prerequisite.
The local numerical archive has not been provided to you. Do not imply that you ran its code.
"""
    text = writing.RULES+task+"\n\nEVIDENCE JSON\n"+writing.json_text(public)
    require(not re.search(r"(?i)\b[A-Z]:[\\/]|\bfile://|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}",text),
            "Remove paths and personal details from the public evidence")
    return text,schema


def render(reg,source,result,book,narrative):
    blocks,errors,order = writing.article(reg,source,result,book,narrative)
    errors.extend(writing.input_issues(reg,narrative))
    return writing.render(blocks),blocks,errors,order


def apply_edits(reg,source,result,book,narrative,record):
    """Allow an exact text correction while keeping numerical rows and old assessments untouched."""
    import journal
    before = render(reg,source,result,book,narrative)[0]
    require(record["article"]==sha(before), "An editorial change targets a different manuscript")
    fixed = deepcopy(result)
    revised = deepcopy(narrative)
    edits = record["edits"]
    if isinstance(edits,dict) and set(edits)=={"edits","appendix"}:
        require("appendix" not in fixed, "The reconstruction appendix is already included")
        fixed["appendix"] = writing.reconstruction(source["inputs"],edits["appendix"])
        edits = edits["edits"]
    if isinstance(edits,dict) and set(edits)=={"edits","tolerances"}:
        from journal_fixed_entry import tolerance_table
        spec = fixed.get("additional",{})
        require("grid" in spec and "tolerances" not in spec["settings"],
                "Add effect tolerances once to the matched comparison grid")
        settings = spec["settings"]
        settings["tolerances"] = edits["tolerances"]
        evidence = tolerance_table(fixed["supplement"],settings["spans"],settings["tolerances"])
        offset = len(settings["spans"])+2+sum(k in settings for k in ("rate_counts","agreement"))
        fixed["supplement"].insert(-offset,evidence)
        edits = edits["edits"]
    if isinstance(edits,dict) and set(edits)=={"edits","agreement"}:
        from journal_fixed_entry import agreement_table
        spec = fixed.get("additional",{})
        require("grid" in spec and "agreement" not in spec["settings"] and edits["agreement"] is True,
                "Add both directions of disagreement once to the paired analysis")
        settings = spec["settings"]
        settings["agreement"] = True
        index = -len(settings["spans"])-2-int("rate_counts" in settings)
        fixed["supplement"].insert(index,agreement_table(source["observations"]))
        edits = edits["edits"]
    if isinstance(edits,dict) and set(edits)=={"edits","rate_counts"}:
        from journal_fixed_entry import rate_table
        spec = fixed.get("additional",{})
        require("grid" in spec and "rate_counts" not in spec["settings"] and edits["rate_counts"] is True,
                "Add outcome denominators once to a matched rate analysis")
        settings = spec["settings"]
        settings["rate_counts"] = True
        fixed["supplement"].insert(-len(settings["spans"])-2,rate_table(source["observations"]))
        edits = edits["edits"]
    if isinstance(edits,dict):
        from journal_post import decisions
        require(set(edits)=={"analysis","edits"} and edits["analysis"]=="decision"
                and not fixed.get("decision_checks") and "challenge" in reg["plan"]
                and fixed.get("additional",{}).get("settings",{}).get("analysis")=="paired",
                "Run paired checks first. Apply a decision audit only once.")
        fixed["supplement"].extend(decisions(reg["plan"],source["observations"],fixed["additional"]))
        fixed["decision_checks"] = True
        edits = edits["edits"]
    require(isinstance(edits,list) and 1<=len(edits)<=25, "Supply one to twenty-five exact edits")
    creative = []
    for item in edits:
        require(set(item)=={"field","before","after"}, "Identify the passage and replacement")
        if not item["field"].startswith("fixed_"):
            creative.append(item)
            continue
        key = item["field"][6:]
        if key=="heading":
            from journal_portable import retitle
            pair = [item["before"],item["after"]]
            require(all(isinstance(v,str) and 0<len(v.strip())<=300 and not re.search(r"[\[\]\\|]|https?://",v)
                        for v in pair),"Use a plain table title")
            retitle(fixed["tables"],[pair],fixed.get("figure"))
            fixed.setdefault("headings",[]).append(pair)
            continue
        require(key in ("methods","results","notes","support_notes","abstract","access","package_note","caption","history","appendix"),
                "Only explanatory prose may be corrected")
        require(key!="caption" or "figure" in fixed, "A figure caption needs a measured figure")
        if key=="access":
            fixed.setdefault(key,reg["plan"]["data"])
        elif key=="history":
            fixed.setdefault(key,reg["plan"]["prior_knowledge"])
        elif key=="package_note":
            fixed.setdefault(key,writing.LOCAL_PACKAGE)
        single=key in ("abstract","access","package_note","caption","history")
        target = fixed["figure"] if key=="caption" else fixed
        if key=="appendix":
            require("appendix" in fixed, "Supply the reconstruction procedure first")
            target,key = fixed["appendix"],"steps"
        table_key = {"notes":"tables","support_notes":"supplement"}.get(key)
        texts = ([t["note"] for t in fixed[table_key]] if table_key else
                   [target[key]] if single else target[key])
        a,b = item["before"],item["after"]
        require(all(isinstance(x,str) and x.strip() and x.isprintable() and len(x)<=4000 for x in (a,b))
                and a!=b and sum(t.count(a) for t in texts)==1 and not re.search(r"[\[\]\\]|https?://",b),
                "Identify one explanatory passage. Keep citations in the narrative.")
        changed = [t.replace(a,b) for t in texts]
        if table_key:
            for t,value in zip(fixed[table_key],changed,strict=True):
                t["note"] = value
        else:
            target[key] = changed[0] if single else changed
    if creative:
        revised = journal.edit(narrative,dict(original=digest(narrative),edits=creative))
    after,_,errors,_ = render(reg,source,fixed,book,revised)
    require(not errors and before!=after, " / ".join(errors) or "The manuscript is unchanged")
    return fixed,revised


def available_checks(plan,result):
    """A later assessment requires a previously unused form of evidence and a changed manuscript."""
    checks = []
    spec = result.get("additional",{})
    settings = spec.get("settings",{})
    if "appendix" not in result:
        checks.append("appendix")
    if "grid" in spec:
        checks.extend(key for key in ("tolerances","rate_counts","agreement") if key not in settings)
    if plan["kind"] in ("oscillators","measurements") and settings.get("analysis")=="paired" and not result.get("decision_checks"):
        checks.append("decision")
    return checks


def advance(folder,reg,source,result,book,state,command,path,consent,preview,previous=None):
    import journal
    attempts,answered = 0,False
    article,narrative = "",None
    errors,order,blocks,assessments,required = [],[],[],[],[]
    next_stage,token = None,None
    seen = set()
    editable = False
    stages = list(journal.REASSESS)
    recorded = {p.name.split(".")[0] for p in folder.glob("evidence-review-*.json")}
    extra_names = [f"evidence-review-{i}" for i in range(2,3+len(recorded))]
    require(recorded==set(extra_names[:-1]), "Missing intermediate evidence review")
    stages.extend(extra_names)
    for label in stages:
        stage = "evidence-review" if label in extra_names else label
        requested = folder/(label+".request.json")
        response = folder/(label+".json")
        edits = folder/(label+".edit.json")
        for file in (requested,response,edits):
            ensure_unlinked(file)
        if stage=="amend" and not required:
            break
        if stage=="amend":
            import journal_after
            extra=folder/"additional-analysis.json"
            ensure_unlinked(extra)
            if command=="additional-analysis" and not extra.exists():
                require(not requested.exists() and not extra.exists(), "Additional comparisons must precede revision")
                ensure_unlinked(path)
                spec=read(path)
                settings=digest(spec)
                require("variants" not in spec,"Supply raw inputs instead of precomputed assignment counts")
                if "challenge" in reg["plan"]:
                    from journal_post import collect
                    spec=collect(reg["plan"],previous,source["observations"],source["inputs"],spec)
                elif reg["plan"]["kind"]=="linkage":
                    import journal_variants
                    spec["variants"]=journal_variants.collect(reg["plan"]["config"],previous,
                        source["observations"],spec.pop("files"),source["inputs"],spec.pop("ranks"))
                values=journal_after.compute(reg["plan"],source["observations"],spec,previous)
                require(digest(read(path))==settings,"Supplement changed during measurement")
                signed(extra,data=source["sha256"],assessment=digest(assessments[-1]),spec=spec,values=values)
                answered=True
            if extra.exists():
                supplement=checked(extra)
                require(supplement["data"]==source["sha256"] and supplement["assessment"]==digest(assessments[-1]),
                        "The diagnostic belongs to another analysis or assessment")
                result=journal_after.include(result,supplement)
                state.update(extra_analysis=True,notes=result["audit"])
        if stage in ASSESSMENTS:
            if stage in ("rereview","postcheck","evidence-review") and not required:
                break
            editable = not requested.exists() and not edits.exists() and not (folder/"bundle.json").exists()
            if stage=="evidence-review":
                checks = available_checks(reg["plan"],result)
                if not checks:
                    editable = False
                    state["needs_new_evidence"] = False
                    break
                state["needs_new_evidence"] = editable
                state["available_checks"] = checks if editable else []
            if stage=="rereview" and reg["plan"]["kind"]=="linkage" and "challenge" in reg["plan"]:
                audit = folder/"opportunity-grid.json"
                ensure_unlinked(audit)
                spec = result.get("additional",{})
                state["can_check_grid"] = editable and "assignments" in spec and "grid" not in spec and not audit.exists()
                if command=="additional-analysis" and not answered:
                    from journal_post import collect
                    require(state["can_check_grid"],
                            "Run the matched opportunity grid once before correcting the assessed revision")
                    ensure_unlinked(path)
                    request = read(path)
                    require(set(request)=={"files","analysis","spans"} and request["analysis"]=="paired",
                            "Specify the common selection durations and matching original files")
                    new = collect(reg["plan"],previous,source["observations"],source["inputs"],request)
                    require(new["assignments"]==spec["assignments"] and request==read(path),
                            "Changing the candidate period altered an original rank or input")
                    signed(audit,data=source["sha256"],assessment=digest(assessments[-1]),
                           spans=request["spans"],grid=new["grid"])
                    answered = True
                if audit.exists():
                    from journal_fixed_entry import grid_tables
                    details = checked(audit)
                    require(details["data"]==source["sha256"] and details["assessment"]==digest(assessments[-1])
                            and "grid" not in spec,"Different assessment or duplicate opportunity grid")
                    spec["settings"]["spans"] = details["spans"]
                    spec["grid"] = details["grid"]
                    result["supplement"].extend(grid_tables(reg["plan"],source["observations"],spec))
                    state["can_check_grid"] = False
            if command=="correct" and not answered and editable:
                ensure_unlinked(path)
                record = dict(article=sha(article),edits=read(path))
                if stage=="evidence-review":
                    require(isinstance(record["edits"],dict),
                            "Supply new numerical checks or an independent reconstruction appendix")
                apply_edits(reg,source,result,book,narrative,record)
                signed(edits,**record)
                answered = True
            if edits.exists():
                applied = checked(edits)
                if stage=="evidence-review":
                    require(isinstance(applied["edits"],dict),"An evidence review needs new material")
                result,narrative = apply_edits(reg,source,result,book,narrative,applied)
                if stage=="evidence-review":
                    require(len(available_checks(reg["plan"],result)) < len(checks), "Repeated evidence")
                    state.update(needs_new_evidence=False,available_checks=[])
                article,blocks,errors,order = render(reg,source,result,book,narrative)
                editable = False
            elif stage in ("rereview","postcheck","evidence-review"):
                if stage=="rereview" and "grid" in result.get("additional",{}):
                    next_stage = "correct"
                break
            if errors:
                require(not requested.exists(), "An assessed manuscript now fails validation")
                next_stage = "correct"
                break
        prompt,schema = packet(stage,reg,source,result,book,article,order,narrative,required)
        key = journal.prompt_id(prompt,schema)
        count,confirmation = journal.request_history(folder,label,key)
        if command==stage and not (stage=="evidence-review" and response.exists()):
            require(confirmation==consent and not response.exists(),"Confirm the exact new input before one request")
            journal.call(folder,label,prompt,schema,attempt=count+1)
            count+=1
            answered = True
        attempts += count
        if not response.exists():
            next_stage,token = stage,confirmation
            seen.add(label)
            if count:
                state["notes"]=[*state.get("notes",[]),
                    f"{stage} 단계에서 응답 없이 끝난 요청 {count}회도 사용량에 포함했습니다. 같은 입력으로 다시 요청하려면 전송 내용을 새로 확인하세요."]
            if preview:
                state["preview"] = prompt
            break
        seen.add(label)
        record = checked(response)
        require(count>0 and record["stage"]==label and record["input"]==key and record.get("attempt",1)==count,
                "Response no longer matches request")
        if count>1:
            state["notes"]=[*state.get("notes",[]), f"{stage} 단계에서 응답을 받기 전 중단된 {count-1}회도 사용량에 포함했습니다."]
        answer = record["response"]
        model.validate_response(answer,schema,batched=True)
        if stage in WRITERS:
            narrative = answer
            article,blocks,errors,order = render(reg,source,result,book,answer)
        else:
            required = journal_response.issues(answer)
            assessments.append(dict(article=sha(article),review=answer,issues=required))
            if (answer["verdict"]=="accept")!=bool(not required):
                next_stage = "inconsistent"
                errors.append("Assessment conflicts with the list of required changes")
                break
    if command in (*journal.REASSESS,"correct","additional-analysis"):
        require(answered,"Complete the previous steps and review the current packet")
    for stage in set(stages)-seen:
        require(not (folder/(stage+".request.json")).exists() and not (folder/(stage+".json")).exists()
                and (stage==next_stage or not (folder/(stage+".edit.json")).exists()),
                "An earlier recorded stage is missing")
    spec = result.get("additional",{})
    if "grid" in spec:
        from journal_fixed_entry import duration_comparisons
        from journal_values import number
        durations = duration_comparisons(result["supplement"],spec["settings"]["spans"],spec["settings"].get("tolerances"))
        count = sum(len(row["cells"]) for row in spec["grid"])*len(spec["settings"]["spans"])
        state.update(grid_verified=True,can_check_grid=False,duration_comparisons=durations,
                     grid_summary=f"같은 대상과 최초 집단을 유지해 {count}개 설정을 비교했습니다. "
                     "같은 식별자 하나를 모든 조건에서 함께 뺀 결과와 선택 기록이 달라진 비율을 확인했습니다.")
        state["notes"] = [*state.get("notes",[]), "공통으로 계산 가능한 조건에서 격차가 줄어든 건수와 평균 절댓값 변화입니다. 음수면 격차가 줄었습니다."]
        for source_name in dict.fromkeys(row["source"] for row in durations):
            line = " · ".join(f"{x['days']}일 {x['decreases']}/{x['defined']}건, {number(x['mean'],7)}%p"
                              for x in durations if x["source"]==source_name)
            state["notes"].append(f"{source_name} · {line}")
        if "tolerances" in spec["settings"]:
            state["notes"].append("변화의 크기에 따른 예시 허용차를 적용했습니다. 감소/범위 안/증가 순입니다.")
            for row in durations:
                stats = " · ".join(f"±{b['limit']}에서 {b['negative']}/{b['tied']}/{b['positive']}"
                                   for b in row["tolerances"])
                state["notes"].append(f"{row['source']} {row['days']}일 · {stats}")
        if spec["settings"].get("rate_counts"):
            counts = result["supplement"][-len(spec["settings"]["spans"])-3]
            state["notes"].append("최초 집단별 분모와 순건수로 비율 차이를 다시 계산했습니다. 순건수는 개별 대상의 행동 변화와 구분하세요.")
            for name,group,n,rule,*values in counts["rows"]:
                if rule=="Equal":
                    state["notes"].append(f"{name} {group} · 대상 {n}개 · 최초 선택과 기간을 제한한 선택의 "
                                          f"순건수 차이 {values[-2]} · 1건당 {values[-1]}%p")
    last = assessments[-1] if assessments else None
    article_hash = sha(article) if article else None
    state.update(article=article or result["abstract"],article_hash=article_hash,requests=attempts,
                 reviewed_hash=last["article"] if last else None,required=required,
                 review=last["review"] if last else None,errors=errors,editable=editable,
                 assessments=[dict(article=a["article"],verdict=a["review"]["verdict"],
                                   required=len(a["issues"])) for a in assessments],
                 next_stage=next_stage,token=token,accepted_as_written=bool(
                     last and last["review"]["verdict"]=="accept" and not errors
                     and article_hash==last["article"] and next_stage is None))
    return result,blocks,order,assessments


def execute(folder,previous,reg,source,result,book,state,command,path,consent,preview):
    import journal
    require(command in (*journal.REASSESS,"verify","check-texts","references","correct","export","reproduce","author","additional-analysis"),
            "Select a revision stage")
    state["author_checks"] = [
        "저자·소속·교신 정보와 기여, 연구비·이해관계 및 AI 사용 내역 확인",
        "자료 접근 조건과 분석 코드 공개 권한을 확인한 뒤 제공 방법 명시",
        "투고 전 대상 학술지 규정과 전 저자 최종 동의 확인"]
    if reg["plan"]["human_data"]:
        state["author_checks"].insert(0,"사람 유래 자료의 기관 심의·면제 근거와 재사용 권한 확인")
    result,blocks,order,assessments = advance(folder,reg,source,result,book,state,command,path,consent,preview,previous)
    if "challenge" in reg["plan"]:
        state.update(sensitivity=True,claim_links=result.get("claims",[]),figure=result["figure"],
                     publication_ready=False)
    state["exported"] = (folder/"bundle.json").exists()
    if command=="export" or state["exported"]:
        import journal_package
        journal_package.bundle(folder,previous,state,reg,source,result,blocks,book,order,assessments,command=="export")
        state["exported"] = True
    if command=="author":
        import journal_author
        require(state["exported"],"Export the assessed article before preparing author material")
        ensure_unlinked(path)
        state["author_material"] = journal_author.prepare(state,blocks,reg["plan"]["human_data"],read(path))
    if command=="reproduce":
        require(state["exported"],"Export the supplement first")
        from journal_portable import repeat
        state["reproduction"] = repeat(read(folder/"S1_File.json"),read(path) if path else {})
    return state

"""Create a deterministic, offline numerical package for the final reviewed version only."""
from hashlib import sha256
import inspect
import io
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZipInfo

from _publication_files import ensure_unlinked
from autoresearch import write_atomic
import journal_author
import journal_export
import journal_portable
import journal_remeasure
from journal_analysis import signed
from journal_values import require
from study_replication import checked


def subset(imports,*functions):
    """Include only the data parser functions needed offline, without importing author or account code."""
    return (imports+"\n\n"+"\n\n".join(inspect.getsource(f) for f in functions)).encode()


def validation_code():
    """Offline checkers for a record-level comparison, without author files, IDs or agents."""
    from autoresearch import digest
    from events import read
    import journal_reproduce as replay
    import journal_validation as validation
    from study_replication import resolve_source

    root=Path(__file__).parent
    modules=("_publication_files","_study_stats","_study_units","_event_analysis","_binomial",
             "journal_measurements","journal_trials","journal_values","journal_verify","journal_reporting",
             "journal_sensitivity","journal_exhibits","journal_challenge","retained_series","retained_gaps")
    files={name+".py":(root/(name+".py")).read_bytes() for name in modules}
    files["study_replication.py"]=subset(
        "from pathlib import Path\nfrom _publication_files import ensure_unlinked",resolve_source)
    files["journal_validation.py"]=subset(
        "import json, re, hashlib\nfrom datetime import date\n"
        "from _publication_files import ensure_unlinked, digest_file\n"
        "from journal_values import require\nfrom study_replication import resolve_source",
        digest,read,validation.token,validation.day,validation.design,validation.inputs)
    files["__main__.py"]=subset(
        "import sys,json,argparse\nfrom collections import Counter\nfrom pathlib import Path\n"
        "from _publication_files import ensure_unlinked\nfrom journal_values import require\n"
        "from journal_validation import read, digest\nimport journal_verify",
        replay.inputs,replay.continuous)
    files["__main__.py"]+=b"""
parser=argparse.ArgumentParser()
parser.add_argument("supplement",type=Path)
parser.add_argument("--inputs",type=Path)
args=parser.parse_args()
s1=read(args.supplement)
result=journal_verify.verify(s1)
if args.inputs:
    require(not s1.get("followup"),"Use the full application for additional follow-up designs")
    result["replayed"]=continuous(s1,args.inputs.resolve())
print(json.dumps(result))
"""
    files["LICENSE"]=(root.parent/"LICENSE").read_bytes()
    files["README.txt"]=(
        "Run python S2_Code.zip S1_File.json for aggregate checks. Add --inputs inputs.json to "
        "recompute matched measurements, predictions, intervals and cost comparisons. The inputs "
        "file must sit beside validation.json, profiles.csv, the measurement files and, when used, "
        "intervals.csv and the exhibit inputs. Regenerating those files from instrument logs is a "
        "separate, study-specific operation. retained_series requires NumPy. License terms apply.\n"
    ).encode()
    stream=io.BytesIO()
    with ZipFile(stream,"w") as archive:
        for name,content in sorted(files.items()):
            archive.writestr(ZipInfo(name),content)
    return stream.getvalue()


def code(doc):
    kind = doc["protocol"]["kind"]
    source = Path(__file__).parent
    common = {"journal_values","journal_compare","journal_verify","journal_remeasure","_publication_files",
              journal_portable.REPORTS[kind],*journal_remeasure.MODULES[kind]}
    if kind=="oscillators":
        common.update(("journal_oscillators","journal_shape","_two_body"))
    if kind=="linkage":
        common.add("_binomial")
    if "challenge" in doc["protocol"]:
        import journal_challenge
        common.update(("journal_challenge","journal_after","journal_robustness","journal_claims",
                       journal_challenge.REPORTS[kind],*journal_remeasure.CHALLENGES[kind]))
    if "additional" in doc:
        common.add("journal_after")
        if "challenge" in doc["protocol"]:
            import journal_post
            common.update(("journal_post",journal_post.REPORTS[kind]))
            if kind=="linkage":
                common.add("journal_alternative_ranks")
        if kind=="linkage":
            common.add("journal_variants")
    files = {name+".py":(source/(name+".py")).read_bytes() for name in sorted(common)}
    files["__main__.py"] = (source/"journal_portable.py").read_bytes()
    if kind=="thresholds":
        from journal_transfer import dataset
        from study_replication import resolve_source
        files["study_replication.py"] = subset("from pathlib import Path\nfrom _publication_files import ensure_unlinked",
                                               resolve_source)
        files["journal_transfer.py"] = subset(
            "import csv, math\nfrom zipfile import ZipFile\nfrom study_replication import resolve_source\n"
            "from journal_values import require\nimport journal_thresholds as alg",dataset)
    if kind=="measurements":
        from journal_selection import matrix,split,average
        files["journal_selection.py"] = subset(
            "import csv\nfrom fractions import Fraction\nfrom journal_values import require",matrix,average,split)
    files["LICENSE"] = (source.parent/"LICENSE").read_bytes()
    notice = doc.get("third_party_notice") or doc.get("additional",{}).get("third_party_notice")
    if notice:
        files["THIRD_PARTY_NOTICE.txt"] = notice.encode("utf8")
    files["README.txt"] = ("\n".join(doc["reconstruction"])+
        "\nThis local copy retains the original license. No transfer of publication rights is implied.\n").encode()
    package = io.BytesIO()
    with ZipFile(package,"w") as z:
        for name,data in sorted(files.items()):
            z.writestr(ZipInfo(name),data)
    return package.getvalue()


def supplement(previous,state,reg,source,result,book,order):
    references = {x["id"]:x for x in book["works"]}
    works = []
    for i,key in enumerate(order,1):
        item = references[key]
        doc = item["document"]
        works.append(dict(number=i,title=item["title"],doi=item["doi"],version=doc["version"],
                          document=doc["url"],sha256=doc["sha256"],
                          located_pages=[x["page"] for x in doc["passages"]]))
    # Only the numerical reference and its interpretation are needed to reconstruct the comparison.
    base = {k:previous[k] for k in ("format","protocol","config","measurements","support","observations",
            "moments","followup","followup_files","archives","inputs_sha256","reconstruction") if k in previous}
    guide = [
        f"Run with Python {source['python']} in the directory containing the supplement and code.",
        "python S2_Code.zip S1_File.json",
        "The default checks the article digest when paper.md is present, recomputes numerical displays from "
        "aggregate records and checks the earlier reference arithmetic. It does not validate prose or sources.",
        "For separate raw-input replay, map each key in inputs_sha256 to an absolute local path of the same "
        "file name in a JSON object. Use an empty object for calculations without source files.",
        "python S2_Code.zip S1_File.json --raw files.json",
        "This replays the current analysis from the named inputs and the included numerical baseline. "
        "It does not rerun unused arms of the earlier study. Never distribute the local path map."
    ]
    if state["kind"]=="measurements":
        values = source["observations"]
        guide.extend([f"Use NumPy {values['numpy']} and SciPy {values['scipy']} for permutation checks and raw replay.",
                      "Scores are integers divided by scale. For panel 2, outer contains correct counts in test cases. "
                      "Curve entries give accuracy in percent, number of selections and simulation standard error by budget.",
                      "Panels 0, 1 and 2 indicate published, additional and held-out cases. Omit entries contain "
                      "the two extreme selection means after dropping each candidate in order."])
    elif state["kind"]=="linkage":
        guide.append("Each cell starts with the group and four states as defined in the paper, repeated for the "
                     "first key in paired data. The final integer is multiplicity. Archive day indices count from 1970-01-01 UTC.")
        if "grid" in result.get("additional",{}):
            guide.extend(["To verify the main tables and matched selection grid without S1, map just the S3 "
                          "keyed_files to their original absolute paths. Keep results and paths local.",
                          "python S2_Code.zip S3_Inputs.json --raw files.json"])
    extra = {"additional":result["additional"]} if "additional" in result else {}
    if "headings" in result:
        extra["headings"]=result["headings"]
    if "challenge" in reg["plan"]:
        extra["figure"] = result["figure"]
        extra["claims"] = result["claims"]
        if result.get("decision_checks"):
            extra["decision_checks"] = True
        if source.get("notice"):
            extra["third_party_notice"] = source["notice"]
        versions = source.get("export_libraries")
        if versions is None:
            versions = libraries(source["observations"])
        extra["analysis_libraries"] = versions
        if versions:
            guide.append("Use these packages in a private environment. "+requirements(versions))
        guide.append("S1 contains paired sensitivity records and ordinal aggregates. S3 specifies the new settings. "
                     "The figure references zero-based rows and columns in a one-based manuscript table. "
                     "Verify these cells alongside the displayed tables. Use one BLAS and OpenMP thread for replay.")
    return dict(format="Think Tank revision S1",question=reg["question"],protocol=reg["plan"],
                local_record=reg["registered"],measured=source["measured"],python=source["python"],
                baseline=base,baseline_sha256=checked_baseline(state),baseline_replay=state["baseline"],
                report_version=reg.get("report_version",1),observations=source["observations"],
                inputs_sha256=source["inputs"],analysis_code_sha256=source["code"],
                criterion_met=result["criterion_met"],checks=result["checks"],measurements=result["tables"],
                support=result["supplement"],public_queries=book["queries"],indexed_records=book.get("total"),
                missed_queries=book.get("missed",[]),sources=works,datasets=book.get("datasets",[]),
                article_sha256=state["article_hash"],reconstruction=guide,**extra)


def requirements(versions):
    # JSON sorts keys on disk. Keep the recorded scientific stack in its original display order.
    names = ("numpy","scipy","scikit-learn","threadpoolctl")
    require(set(versions)<=set(names), "Unknown dependency in the recorded environment")
    return " ".join(f"{name}=={versions[name]}" for name in names if name in versions)


def libraries(observations):
    raw = observations["challenge"]
    versions = {k:raw.get(k,observations.get(k)) for k in ("numpy","scipy") if k in raw or k in observations}
    if "sklearn" in raw:
        versions["scikit-learn"] = raw["sklearn"]
    if "panels" in raw:
        from importlib.metadata import version
        versions["numpy"] = version("numpy")
    if "sklearn" in raw or "references" in raw:
        from importlib.metadata import version
        versions["threadpoolctl"] = version("threadpoolctl")
    return versions


def inputs_only(doc):
    """Separate the acquisition and processing recipe from observations, rare cells and code."""
    plan=doc["protocol"]
    previous=doc["baseline"]
    guide=dict(format="Think Tank S3 input specification",kind=plan["kind"],python=doc["python"],
               article_sha256=doc["article_sha256"],source_statement=plan["data"],
               inputs_sha256=doc["inputs_sha256"],reference=previous["config"],analysis=plan["config"],
               scope="Local names map to SHA-256 digests of original files. Obtain inputs from providers "
                     "under their terms. No source rows, code, local locations or researcher records are included.")
    if "followup" in previous:
        guide["earlier_extension"]=previous["followup"]["settings"]
    if plan["kind"]=="linkage":
        old=previous["observations"]
        archives={a["sha256"]:a for a in previous["archives"]}
        paired={n for p in plan["config"]["panels"] for n in p["files"]}
        guide["archive_roles"]={n:dict(
            provider=archives[h]["source"],provided_name=archives[h]["filename"],url=archives[h]["url"],
            role="paired comparison and screening" if n in paired else "calendar and code screening")
            for n,h in doc["inputs_sha256"].items() if h in archives}
        external=plan["config"]["external"]
        guide["archive_roles"][external["file"]]=dict(provider=external["name"],member=external["member"],
                                                       role="separate visitor history and screening")
        guide["keys"]={k:old["cohorts"][k] for k in ("view","outcome","threshold")}
        guide["reference_panels"]=[
            {k:item[k] for k in ("name","period","boundaries","days","minutes")}
            for spec in plan["config"]["panels"] for item in old["samples"]
            if (item["name"],item["period"])==(spec["name"],spec["period"])]
        guide["processing"]=[
            "Process the listed gzip files in panel order. Comma-separated, no quoted fields. Keep the first "
            "two fields event_time and event_type and the last two user_id and user_session as raw bytes. "
            "Parse the timestamp as ASCII YYYY-MM-DD hh:mm:ss UTC in nondecreasing order. Drop empty IDs. "
            "Exclude IDs observed before the first boundary even on rows lacking a key. Otherwise ignore empty "
            "session fields. All windows include their start and exclude their end.",
            "Within each ID, rank candidate keys by the SHA-256 bytes of ID, vertical bar, key. Choose the "
            "minimum or the earliest observation with ties resolved by the same rank. Start the clock and "
            "cohort on the selected key. An event of any type resets inactivity. Exclude the returning event "
            "and every subsequent event after a qualifying gap in the stopped path.",
            "For each horizon count all views and views strictly before the first purchase. Tied views count "
            "only in the all-view measure. Assign the five states in the article to continuous short and long, "
            "then stopped short and long. Form joint frequencies by ID across both assignments before "
            "deleting a unit or resampling. Recompute high and low buyer proportions after each removal.",
            "For the visitor ZIP decode CSV as UTF-8 with optional BOM. The analysis.external columns are "
            "timestamp, visitor ID, action in that order. Convert Unix time using scale. Sort within visitor "
            "by time and action code (other 0, view 1, outcome 2). Use first event for entry and no key split.",
            "For the calendar and literal string check compare all visitor strings with user_id across gzip files "
            "and the flattened analytics CSV. Read the latter in UTF-8, skip repeated headers, strip outer "
            "whitespace from user_pseudo_id and use event_timestamp in Unix microseconds. Retain counts only. "
            "Repeat the pooled grid after removing every shared string."
        ]
        if "variants" in doc.get("additional",{}):
            ranks=len(doc["additional"]["variants"][0]["variants"])
            guide["processing"].append(f"For ranks 1 through {ranks} prefix the hash input with the ASCII "
                "decimal rank and a vertical bar. Keep the original chronological choice fixed.")
    if plan["kind"]=="measurements":
        guide["libraries"]={k:doc["observations"][k] for k in ("numpy","scipy")}
        guide["processing"]=["Match task labels and score columns exactly. Use the membership table for "
            "the added panel. For the raw archive pair TRAIN.ts and TEST.ts by task. Preserve file order. "
            "Standardize each series separately and drop repeated standardized vectors starting in training. "
            "All validation subsets use only the retained training series. Refit on all retained training cases."]
    if "challenge" in plan:
        guide["challenge"] = plan["challenge"]
        if "additional" in doc:
            guide["additional"] = doc["additional"]["settings"]
        if doc.get("decision_checks"):
            guide["decision_checks"] = True
        guide["libraries"] = doc["analysis_libraries"]
        if plan["kind"]=="linkage":
            for name in plan["challenge"]["external"]["files"]:
                guide["archive_roles"][name]["role"] = "additional keyed comparison and screening"
            guide["processing"].append("Exclude prior codes in this archive and exact codes from both reference "
                "samples in the additional comparison. Require the opportunity window to fit in the first cohort "
                "of entry. Compare full and restricted ranks against the same first key. Count views at most "
                "once per second within key for the capped variant. For alternate ranks prefix the rank number "
                "in ASCII and a vertical bar to the original byte string.")
            if "grid" in doc.get("additional",{}):
                sources=[*plan["config"]["panels"],plan["challenge"]["external"]]
                guide["keyed_files"]=[name for source in sources for name in source["files"]]
                guide["package_sha256"]=doc["package_sha256"]
                if "headings" in doc:
                    guide["headings"]=doc["headings"]
                grid=journal_portable.selection_tables(doc["support"],guide["additional"])
                guide["keyed_tables_sha256"]=journal_portable.keyed_digest(doc["measurements"],grid)
                guide["processing"].extend([
                    "Use the full opportunity requirement for every span and fix groups at first entry. "
                    "For each rank window, view threshold and gap, delete the same code from all arms and "
                    "recompute the change in absolute disagreement before comparing directions.",
                    "To reproduce the main tables and selection grid without S1, supply only keyed_files "
                    "as a JSON object mapping names to absolute paths. Check the output locally. This route "
                    "excludes pooled visitor histories, the wider archive screen and the earlier baseline.",
                    "python S2_Code.zip S3_Inputs.json --raw files.json"])
                guide["content_sha256"]=journal_portable.content_hash(guide)
    return guide


def checked_baseline(state):
    require(state["baseline_verified"] and state["baseline"]["observations_matched"],"Missing source replay")
    return state["baseline_digest"]


def report(state,assessments):
    verdicts = {"accept":"필수 수정 없음","minor_revision":"소폭 수정","major_revision":"대폭 수정","reject":"게재 부적합"}
    lines = ["# 재분석과 내부 심사",state["article"].splitlines()[0].lstrip("# "),
             "이 문서는 내부 검토 기록입니다. 외부 제출이나 학술지 심사 기록은 없습니다.",
             "## 계산과 검증",*state["notes"],
             ("계획에 적은 관찰 조건을 충족했습니다." if state["criterion_met"] else
              "계획에 적은 관찰 조건을 충족하지 못했습니다. 음성 결과를 포함했습니다."),
             f"원자료 재현과 표 검산을 분리했습니다. 전문 {state['references']}편을 대조했고 Codex 요청 {state['requests']}회를 기록했습니다."]
    if not state["baseline"]["identical_recorded_code"]:
        lines.append("이전 연구는 당시 기록과 다른 버전의 분석 코드로 재현했습니다. 관측값은 일치했습니다.")
    if state.get("human_data"):
        lines.append("사람 관련 자료가 포함된 연구입니다. 드문 조합의 노출 위험과 재사용 조건을 확인하기 전에는 상세 집계표를 공개하지 마세요.")
    if state.get("sensitivity"):
        links = state["claim_links"]
        lines.extend(["## 원고와 근거 대조",
                      f"본문 표 {len(links)}개에서 해석에 쓰인 수치 {sum(len(t['cells']) for t in links)}개를 원래 셀에서 불러왔습니다. "
                      "그림의 축과 비교 대상, 문장에서 해석한 방향과 단위는 저자가 다시 확인하세요.",
                      "Fig1.png는 조판용이며 Fig1.tif는 인쇄용입니다. S3_Inputs.json에는 원자료를 준비할 때 필요한 파일명과 "
                      "추가 분석 설정을 담았습니다. 원시 자료 경로, ID, 저자 정보는 공유하지 마세요."])
        if state.get("extra_analysis"):
            lines.append("첫 검토 이후 추가한 분석은 탐색적입니다. 사전에 정한 판정 조건과 구분했습니다.")
        if state.get("grid_verified"):
            lines.extend([state["grid_summary"],"희귀 조합이 담긴 S1 없이도 본문 표와 선택 기간별 보충표를 재현할 수 있습니다. "
                          "S3의 keyed_files에 지정된 원자료를 이용 조건에 맞게 확보한 뒤 파일명과 절대 경로를 짝지은 "
                          "로컬 JSON을 준비하세요. 이 경로는 별도 방문자 분석과 전체 기간 중복 검사까지 재현하지는 않습니다.",
                          "~~~\npython S2_Code.zip S3_Inputs.json --raw files.json\n~~~"])
    for i,item in enumerate(assessments,1):
        review = item["review"]
        lines.extend([f"## 독립 내부 심사 {i}회차 · "+verdicts[review["verdict"]],
                      "심사받은 원고의 SHA-256은 "+item["article"]+"입니다."])
        for key,title in (("assessment","판정 근거"),("evidence","수치와 인용"),
                          ("scientific_contribution","기여"),("reproducibility","재현성"),("limitations","한계")):
            lines.extend(["### "+title,review[key]])
        if item["issues"]:
            lines.append("### 필수 수정")
            for issue in item["issues"]:
                lines.append(f"**{issue['location']}**\n\n{issue['problem']}\n\n{issue['change']}")
    lines.extend(["## 남은 저자 확인",*("- "+s for s in state["author_checks"]),
                  "## 로컬 검산","S3_Inputs.json에는 관측값과 분리한 입력 명세와 파일 지문이 있습니다. "
                  "S1_File.json과 S2_Code.zip이 있는 폴더에서 다음 명령을 실행합니다.",
                  "~~~\npython S2_Code.zip S1_File.json\n~~~",
                  "원자료 재실행 방법과 범위는 S1_File.json의 reconstruction 항목에 있습니다. "
                  "코드 묶음은 로컬 검산용입니다. 외부 공유 조건은 저자가 확인해야 합니다."])
    return "\n\n".join(lines)+"\n"


def bundle(folder,previous,state,reg,source,result,blocks,book,order,assessments,create):
    require(state["next_stage"] is None and assessments and state["article_hash"]==state["reviewed_hash"]
            and not state["errors"], "Obtain a full assessment of the exact final manuscript")
    if not create and "challenge" in reg["plan"]:
        from events import read
        path = folder/"S1_File.json"
        ensure_unlinked(path)
        source = dict(source,export_libraries=read(path)["analysis_libraries"])
    doc = supplement(previous,state,reg,source,result,book,order)
    # Keep the original executable archive under its signed manifest after upstream tools change.
    archive = folder/"S2_Code.zip"
    ensure_unlinked(archive)
    packet = code(doc) if create else archive.read_bytes()
    doc["package_sha256"] = sha256(packet).hexdigest()
    doc["content_sha256"] = journal_portable.content_hash(doc)
    state["arithmetic"] = journal_portable.check(doc,detailed=create)
    payload = json.dumps(doc,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n"
    guide = json.dumps(inputs_only(doc),ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n"
    require(not re.search(r"(?i)\b[A-Z]:[\\/]|\bfile://|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}",payload+guide),
            "Remove private paths and contact information before export")
    files = {"paper.md":state["article"].encode(),"paper.tex":journal_export.latex(blocks,revision=True).encode(),
             "S1_File.json":payload.encode(),"S2_Code.zip":packet,"S3_Inputs.json":guide.encode(),
             "report.md":report(state,assessments).encode()}
    if "figure" in doc:
        from journal_figures import pair_plot
        files.update(pair_plot(doc["figure"]))
    fingerprints = {k:sha256(v).hexdigest() for k,v in files.items()}
    manifest = folder/"bundle.json"
    for name in [*files,"bundle.json","author.json"]:
        ensure_unlinked(folder/name)
        if create:
            require(not (folder/name).exists(),"An output already exists: "+name)
    if create:
        for name,data in files.items():
            write_atomic(folder/name,data,new=True)
        form = journal_author.form(state,reg["plan"]["human_data"])
        write_atomic(folder/"author.json",(json.dumps(form,indent=2)+"\n").encode(),new=True)
        signed(manifest,files=fingerprints)
    require(checked(manifest)["files"]==fingerprints,"The scientific or editorial package changed")
    for name,expected in files.items():
        require((folder/name).read_bytes()==expected,"Edited output: "+name)
    state["files"] = fingerprints

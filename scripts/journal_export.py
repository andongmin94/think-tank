"""Render a local PLOS ONE author packet. The private evaluation is never a submission file."""
import json
import re

from _publication_files import ensure_unlinked
from autoresearch import write_atomic
from events import sha
from journal_analysis import signed
from journal_values import require
import journal_verify
from study_replication import checked

GUIDANCE = {
    "article":"https://journals.plos.org/plosone/s/submission-guidelines",
    "tex":"https://journals.plos.org/plosone/s/latex",
    "integrity":"https://journals.plos.org/plosone/s/ethical-publishing-practice",
    "human_data":"https://journals.plos.org/plosone/s/human-subjects-research",
    "code":"https://journals.plos.org/plosone/s/materials-software-and-code-sharing",
    "template":"https://journals.plos.org/plosone/s/file?id=1457/PLOS_latex_template.zip",
    "checked":"2026-12-26",
}

# The title page is intentionally separate. Do not infer author names from the operating system.
HEADER=r"""\documentclass[10pt,letterpaper]{article}
% PLOS author layout, version 3.8, April 2026. References are embedded in citation order.
\usepackage[top=0.85in,left=2.75in,footskip=0.75in]{geometry}
\usepackage{amsmath,amssymb}
\usepackage{changepage}
\usepackage{textcomp,marvosym}
\usepackage{cite}
\usepackage{nameref,hyperref}
\usepackage[right]{lineno}
\usepackage[nopatch=eqnum]{microtype}
\ifdefined\pdftexversion\DisableLigatures[f]{encoding=*,family=*}\fi
\usepackage[table]{xcolor}
\usepackage{array}
\usepackage[aboveskip=1pt,labelfont=bf,labelsep=period,justification=raggedright,singlelinecheck=off]{caption}
\usepackage{lastpage,fancyhdr,graphicx}
\usepackage{epstopdf}
\usepackage{booktabs,longtable,setspace,needspace}
\usepackage{xurl}
\hypersetup{hidelinks}
\urlstyle{same}
\pagestyle{fancy}
\fancyhf{}
\rfoot{\thepage/\pageref{LastPage}}
\renewcommand{\headrulewidth}{0pt}
\renewcommand{\footrulewidth}{1pt}
\setlength{\headheight}{27.023pt}
\setlength{\textwidth}{5.25in}
\setlength{\textheight}{8.75in}
\setlength{\headwidth}{\textwidth}
\raggedright
\setlength{\parindent}{.5cm}
\setlength{\parskip}{3pt}
\setlength{\emergencystretch}{2em}
\setlength{\linenumbersep}{8pt}
\setlength{\LTleft}{0pt plus 1fill}
\setlength{\LTright}{0pt plus 1fill}
\setlength{\tabcolsep}{4pt}
\widowpenalty=10000
\clubpenalty=10000
\begin{document}
\doublespacing
\linenumbers
"""

SPECIAL={"\\":r"\textbackslash{}", "{":r"\{","}":r"\}","^":r"\textasciicircum{}","~":r"\textasciitilde{}",
         "$":r"\$","&":r"\&","#":r"\#","%":r"\%","_":r"\_","−":r"\ensuremath{-}",
         "≥":r"\ensuremath{\geq}","≤":r"\ensuremath{\leq}","→":r"\ensuremath{\to}","×":r"\ensuremath{\times}",
         "α":r"\ensuremath{\alpha}","β":r"\ensuremath{\beta}","π":r"\ensuremath{\pi}","τ":r"\ensuremath{\tau}",
         "²":r"\ensuremath{^{2}}","±":r"\ensuremath{\pm}","≈":r"\ensuremath{\approx}","∞":r"\ensuremath{\infty}",
         "∑":r"\ensuremath{\sum}","√":r"\ensuremath{\surd}"}
FORMULAE={
    "s = 2/(H + L)":r"$s=2/(H+L)$",
    "(H − L)/(H + L)":r"$(H-L)/(H+L)$",
    "1 − sL":r"$1-sL$",
    "sH − 1":r"$sH-1$",
    "0 < p < 1":r"$0<p<1$",
    "z²(1/v − 1/w)/2 + z(b/w − a/v)":r"$z^2(1/v-1/w)/2+z(b/w-a/v)$",
    "z(b − a)/max(d, (v + w)/2)":r"$z(b-a)/\max(d,(v+w)/2)$",
    "(TP + 0.5)/(P + 1)":r"$(\mathrm{TP}+0.5)/(P+1)$",
    "(FP + 0.5)/(N + 1)":r"$(\mathrm{FP}+0.5)/(N+1)$",
    "w = −100 {a/[h(h + m)] + b/[l(l + m)]}":r"$w=-100\{a/[h(h+m)]+b/[l(l+m)]\}$",
    "(t/u)(1 + u + xv)/(1 + t + xf)":r"$(t/u)(1+u+xv)/(1+t+xf)$",
    "v(1 + t) − f(1 + u)":r"$v(1+t)-f(1+u)$",
    "2t/(1 + t + xf)":r"$2t/(1+t+xf)$",
    "x = (1 − p)/p":r"$x=(1-p)/p$",
    "T/s² + Vs²":r"$T/s^2+Vs^2$",
    "s = (T/V)^(1/4)":r"$s=(T/V)^{1/4}$",
    "2 sqrt(TV)":r"$2\sqrt{TV}$",
    "|1 − 2V/E|":r"$|1-2V/E|$",
    "1/sqrt(q)":r"$1/\sqrt{q}$",
    "exp(−r²/b²)":r"$\exp(-r^2/b^2)$",
    "(q + 1/q)/2":r"$(q+1/q)/2$",
}
SCIENCE=r"(?<![\w./])-?\d+(?:\.\d+)?e[+-]?\d+\b"
PARTS = re.compile(r"(https://[a-zA-Z0-9/.:?~_+=%&-]*[a-zA-Z0-9/]|10\.\d{4,9}/[-._a-zA-Z0-9/]+[a-zA-Z0-9]|"
                   +SCIENCE+r"|\bF1\b|"+"|".join(re.escape(x) for x in FORMULAE)+r")")


def tex(text):
    out=[]
    for j,part in enumerate(PARTS.split(text)):
        if j%2 and re.fullmatch(SCIENCE,part):
            base,power=part.split("e")
            coefficient="" if base=="1" else base+r"\times "
            out.append("$"+coefficient+"10^{"+str(int(power))+"}$")
        elif j%2 and part=="F1":
            out.append(r"$F_1$")
        elif j%2:
            out.append(FORMULAE.get(part,r"\url{"+part+"}"))
        else:
            part=re.sub(r"(?<![\w.])-(?=\d)","−",part)
            escaped="".join(SPECIAL.get(c,c) for c in part)
            out.append(re.sub(r"\b(Table|Fig[.]|S\d+) (?=\d+\b|File\b)",r"\1~",escaped))
    return "".join(out)


def format_table(t,n):
    def row(items):
        return " & ".join(map(tex,items))+r" \\"
    head=(
        " & ".join(r"\textbf{"+tex(c)+"}" for c in t["columns"])+r" \\")
    layout="@{}l"+"r"*(len(t["columns"])-1)+"@{}"
    reserve=min(475,110+14*len(t["rows"]))
    return [r"\par\Needspace{"+str(reserve)+"pt}", r"\begin{singlespace}", r"\noindent\textbf{Table "+str(n)+". "+tex(t["title"])+".}",
            r"\small\renewcommand{\arraystretch}{1.24}",
            r"\begin{longtable}{"+layout+"}",r"\toprule",head,r"\midrule\endfirsthead",
            r"\toprule",head,r"\midrule\endhead",r"\midrule\endfoot",r"\bottomrule\endlastfoot",
            *(row(a) for a in t["rows"]),r"\end{longtable}",r"\noindent "+tex(t["note"]),
            r"\end{singlespace}",r"\normalsize"]


def latex(blocks,byline=None):
    body=[HEADER]
    n=ref=0
    for kind,x in blocks:
        if kind=="title":
            body.extend([r"\begin{singlespace}",r"\vspace*{.2in}",r"{\Large\bfseries\noindent "+tex(x)+r"\par}"])
        elif kind=="short":
            body.append(r"\vspace{10pt}\noindent\textbf{Short title}\quad "+tex(x)+r"\par")
            if byline:
                for item in byline:
                    body.append(r"\noindent "+tex(item)+r"\par")
            else:
                body.append(r"\vspace{25pt}\noindent Author information withheld for internal assessment.\par")
            body.append(r"\end{singlespace}")
        elif kind in ("section","sub"):
            if kind=="section" and x=="Introduction":
                body.extend([r"\clearpage",r"\newgeometry{top=0.85in,left=1in,right=1in,footskip=0.75in}",
                             r"\setlength{\headwidth}{\textwidth}",r"\doublespacing"])
            body.extend([r"\Needspace{7\baselineskip}" if kind=="section" else r"\Needspace{5\baselineskip}",
                         (r"\section*{" if kind=="section" else r"\subsection*{")+tex(x)+"}"])
        elif kind=="table":
            n+=1
            body.extend(format_table(x,n))
        elif kind=="reference":
            ref+=1
            body.append(r"\Needspace{4\baselineskip}")
            body.append(r"\noindent\hangindent=1.6em\hangafter=1 "+str(ref)+r".\enspace "+tex(x)+r"\par")
        else:
            body.append(tex(x)+r"\par")
    return "\n".join(body+[r"\end{document}",""])


def supplement(reg,source,book,results,order):
    plan=reg["plan"]
    kind=plan["kind"]
    # Centred on the portable numerical evidence. Exclude all source paths, contact details,
    # raw event logs, human measurements, writing prompts, reviews and copyrighted excerpts.
    config={} if kind in ("linkage","measurements") else plan["config"]
    if kind=="measurements":
        config={k:v for k,v in plan["config"]["data"].items() if k not in ("references","sources")}
        config["design"]=plan["config"]["design"]
    values=source["values"] if kind!="measurements" else {}
    refs={r["id"]:r for r in book["works"]}
    sources=[]
    for num,k in enumerate(order,1):
        r=refs[k]
        document=r["document"]
        sources.append(dict(number=num,title=r["title"],doi=r["doi"],version=document["version"],
                            document=document["url"],sha256=document["sha256"],
                            located_pages=[p["page"] for p in document["passages"]]))
    files=list(reg["files"].values()) if kind=="measurements" else reg["files"]
    extra={"measurements":"Recompute each unit mean from the original long-form file and apply the methods in the article.",
           "oscillators":"Each row gives the zero-based system and window indices, seed, first and second calculation. "
                         "A calculation contains energy, ordered root mean square lengths and retained rank. "
                         "Indices in tables start at one. Set the tolerance in config to reproduce each diagnostic.",
           "thresholds":"Each selected cutoff maps to validation and test counts TP, FP, total positives and total negatives. "
                        "A null cutoff predicts positive for everyone. Oracle cells give the optimal test counts at each endpoint. "
                        "Compute the two ratios, take the smaller, then average by split within each panel before averaging panels.",
           "linkage":"Read each row as cohort index (A=0), short and long states without restriction, short and long states "
                     "with restriction, multiplicity. Resample each cohort by sequential binomial counts in lexicographic "
                     "cell order with random.Random(14371) reset per contrast. Omit undefined draws. See the state definitions "
                     "and paired cells below."}
    result=dict(format="Think Tank S1",question=reg["question"],protocol={k:v for k,v in plan.items() if k!="config"},
                local_record=reg["registered"],config=config,inputs_sha256=files,
                python=source["python"],analysis_code_sha256=source["code"],observations=values,
                reconstruction=extra[kind],measurements=results["tables"],support=results["supplement"],
                checks=results["checks"],additional_check=results.get("diagnostic"),public_queries=book["queries"],
                indexed_records=book.get("total"),missed_queries=book.get("missed"),sources=sources,
                datasets=book.get("datasets",[]))
    if "followup" in results:
        result["followup"]=results["followup"]
    result["verification"]=dict(program="journal_verify.py",requires="Python standard library",
        command="python journal_verify.py S1_File.json"+(" --resample" if kind=="linkage" else ""),
        scope="This check starts from the supplied measurements or aggregates. "
              "Reproduction from the original inputs is a separate step.")
    if "archives" in results:
        result["archives"]=results["archives"]
    if kind=="measurements":
        import _study_stats as statistics
        result["moments"]=[]
        for item,raw in zip(plan["config"]["data"]["sources"],source["values"]["sources"],strict=True):
            strata,margins,_=statistics.unit_samples(raw,config["design"]=="paired")
            result["moments"].append(dict(source=item["label"],sizes=[g.total() for g in margins],
                means=[statistics.moments(g)[0] for g in margins],
                variance_of_means=[statistics.moments(g)[1] for g in strata]))
    return result


def findings(lines,items):
    if not items:
        lines.append("필수 수정 없음")
    for i,x in enumerate(items,1):
        lines.append(f"{i}. **{x['location']}**  \n{x['problem']}  \n{x['change']}")


def report(state,reg,answers):
    verdict=state["review"]
    label={"accept":"현 원고에 필수 수정 없음","minor_revision":"소폭 수정",
           "major_revision":"대폭 수정","reject":"게재 부적합"}[verdict["verdict"]]
    if state["accepted_as_written"]:
        status="가린 원고에 대한 내부 검토에서 필수 수정이 없었습니다."
    elif state["corrections_verified"]:
        status="지적된 수정 사항을 대조했습니다. 수정 후 원고 전체에 대한 새 판정은 없습니다."
    else:
        status="과학적 검토에서 미해결 항목이 있습니다. 투고 준비가 끝나지 않았습니다."
    lines=["# 저자용 비공개 점검표",reg["question"],status,
           f"로그인한 Codex CLI에 요청한 횟수는 {state['requests']}회입니다. 추가 사용이나 외부 투고는 자동으로 진행하지 않습니다.",
           "이 문서는 저자용입니다. 학술지나 외부 심사위원의 의견으로 인용할 수 없습니다. "
           "익명 원고의 과학적 검토와 실제 투고에 필요한 저자 확인을 따로 기록했습니다.",
           f"## 원고 전체에 대한 내부 검토 · {label}",verdict["assessment"],
           "이 단계에는 이전 판정과 수정 의견을 제공하지 않았습니다. 같은 계열 AI를 사용했습니다.",
           f"검토한 본문 SHA-256 `{state['reviewed_hash']}`",
           f"현재 본문 SHA-256 `{state['article_hash']}`"]
    for key,name in (("scientific_contribution","학술적 기여"),("evidence","근거"),
                     ("reproducibility","재현성"),("limitations","한계")):
        lines.extend(["### "+name,verdict[key]])
    lines.append("### 필수 수정 사항")
    if state["required"]!=verdict["required"]:
        lines.append("검토 요약에 따로 적힌 필수 수정 번호를 원문 그대로 읽었습니다. 최초 판정은 유지했습니다.")
    findings(lines,state["required"])
    if (result:=state["resolution"]):
        lines.extend(["## 지적한 부분의 수정 대조",result["changes"]])
        findings(lines,result["remaining"])
    lines.extend(["## 분석과 문헌 근거",*state["notes"],
                  f"공개 검색 결과 {state['records']}건 중복 정리 후 보유 · 전문 대조 {state['references']}편"
                  if state["records"] else f"전문 대조 {state['references']}편",
                  f"분석 뒤 추가한 비교 `{state['experiment']}`"])
    for key,title in (("audit","초안 근거 점검"),("check","수정 원고 근거 점검")):
        check=answers[key]
        lines.extend(["### "+title,check["evidence"],check["calculations"],check["language"]])
        findings(lines,check["issues"])
    checks=["python scripts/journal.py replay PROJECT --plan PLAN.json"]
    if state["followup"]:
        checks.append("python scripts/journal.py replay-followup PROJECT --plan FOLLOWUP.json")
    checks.append("python scripts/journal.py check-texts PROJECT --plan SOURCES.json")
    if state["archives"]:
        checks.append("python scripts/journal.py check-archives PROJECT --plan PROVENANCE.json")
    checks.append("python scripts/journal_verify.py PROJECT/journal/S1_File.json"+
                  (" --resample" if state["kind"]=="linkage" else ""))
    lines.extend(["## 저자 확인 전에는 제출 보류",*["- [ ] "+item for item in state["author_checks"]],
                  "가설과 해석이 실제 저자의 연구와 견해인지, 인용·자료·방법을 저자가 직접 확인했는지 따로 검토합니다. "
                  "AI 도구와 사용 범위는 방법 절에 있습니다. 저자가 직접 수행한 점검은 author_verification에 적습니다. "
                  "근거를 확인하기 전에는 확인란을 채우지 마세요.",
                  "Paper Factory에서 익명 PDF를 확인하고 로컬 author.json의 빈칸을 채우세요. 원고에 맞는 "
                  "코드 제공 방법, 기여와 관련 연구, 사전 연락 내역, 추천 편집자와 기피 심사자도 확인합니다. "
                  "저자용 원고와 커버레터는 별도로 만듭니다. author.json과 이 점검표는 제출 파일에서 제외하세요.",
                  "## 분석과 검산을 반복하는 순서",
                  "Think Tank 폴더에서 PROJECT를 연구 폴더로, 각 JSON을 처음 사용한 계획·문헌·출처 목록의 "
                  "경로로 바꾸세요. 공백이 있는 경로는 큰따옴표로 감쌉니다. 마지막 명령은 원본 문헌이나 "
                  "실행 기록 없이 보충 자료에서 주요 결과를 검산합니다.",
                  "```text\n"+"\n".join(checks)+"\n```",
                  "## 투고 규정 확인",*["- ["+key+"]("+url+")" for key,url in GUIDANCE.items() if key!="checked"],
                  "형식 확인 기준일 "+GUIDANCE["checked"]+". 투고 시점에 해당 학술지의 최신 규정을 확인하세요."])
    return "\n\n".join(lines)+"\n"


def bundle(folder,state,reg,source,book,blocks,order,final,answers,*,create=False):
    require(state["next_stage"] is None and state["review"] and not state["errors"],
            "Complete the scientific assessment and correct document errors before export")
    s1=supplement(reg,source,book,final,order)
    if state["kind"]=="thresholds" and state["followup"]:
        extension=checked(folder/"followup-plan.json")
        s1["followup_files"]=[dict(dataset=d["name"],member=d["member"],sha256=extension["files"][d["file"]])
                              for d in extension["plan"]["config"]["datasets"]]
    state["arithmetic"]=journal_verify.verify(s1)
    s1["article_sha256"]=state["article_hash"]
    payload=json.dumps(s1,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n"
    require(not re.search(r"(?i)\b[A-Z]:[\\/]|\bfile://|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}",payload),
            "Remove local path or contact information from the supplement")
    texts={"paper.md":state["article"],"paper.tex":latex(blocks),
           "S1_File.json":payload,"report.md":report(state,reg,answers)}
    fingerprints={k:sha(v) for k,v in texts.items()}
    manifest=folder/"bundle.json"
    for name in [*texts,"bundle.json","author.json"]:
        ensure_unlinked(folder/name)
        if create:
            require(not (folder/name).exists(),"Existing file would be overwritten: "+name)
    if create:
        import journal_author
        form=journal_author.form(state,reg["plan"]["human_data"])
        for name,value in texts.items():
            write_atomic(folder/name,value.encode("utf-8"),new=True)
        write_atomic(folder/"author.json",(json.dumps(form,indent=2)+"\n").encode("utf-8"),new=True)
        signed(manifest,files=fingerprints)
    record=checked(manifest)
    require(record["files"]==fingerprints,"The assessment, supplement or document no longer matches")
    for name,value in texts.items():
        require((folder/name).read_bytes()==value.encode("utf-8"),"Edited file: "+name)
    state["files"]=fingerprints

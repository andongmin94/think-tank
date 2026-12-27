"""Render a local journal packet. The private evaluation is never a submission file."""
from hashlib import sha256
import json
import re

from _publication_files import ensure_unlinked
from autoresearch import write_atomic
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


# Additional notation for the new analyses. Leave earlier stored TeX documents unchanged.
REVISION_MATH = {
    "E(s) = T/s² + Vs² + C/s":r"E(s)=T/s^2+Vs^2+C/s",
    "2Vs^4 − Cs − 2T = 0":r"2Vs^4-Cs-2T=0",
    "sqrt(4b/u)":r"\sqrt{4b/u}",
    "(l+1)/sqrt((2l+1)(2l+3))":r"(\ell+1)/\sqrt{(2\ell+1)(2\ell+3)}",
    "R(j/N)^1.25":r"R(j/N)^{1.25}",
    "(T − V + C/2)/E":r"(T-V+C/2)/E",
    "sqrt(D)(U + V x) = sqrt(V)(A + D x)": r"\sqrt{D}(U+Vx)=\sqrt{V}(A+Dx)",
    "1/(U + V x) − 1/(A + D x)": r"1/(U+Vx)-1/(A+Dx)",
    "1/(A + D x)":r"1/(A+Dx)",
    "A = (1 + t)/(2t)":r"A=(1+t)/(2t)",
    "D = f/(2t)":r"D=f/(2t)",
    "(a − b)²":r"(a-b)^2",
    "k = b a²":r"k=ba^2",
    "a² − k/2":r"a^2-k/2",
    "a² x² + 2k y² + 2 sqrt(a)/x":r"a^2x^2+2ky^2+2\sqrt{a}/x",
    "2 sqrt(a)/x":r"2\sqrt{a}/x",
    "2m/(m + 2)":r"2m/(m+2)",
    "(1 + sqrt(a)x) exp(−a x²/2)":r"(1+\sqrt{a}\,x)\exp(-ax^2/2)",
    "exp(−a x²)":r"\exp(-ax^2)",
    "J(n) = I(n) + 2 sqrt(a) I(n+1) + a I(n+2)":r"J(n)=I(n)+2\sqrt{a}\,I(n+1)+aI(n+2)",
    "X = J(4)/J(2)":r"X=J(4)/J(2)",
    "w = sqrt(4k/u)":r"w=\sqrt{4k/u}",
    "Y = 3/(2uw)":r"Y=3/(2uw)",
    "sqrt(Y + X/4)":r"\sqrt{Y+X/4}",
    "Y + X/4":r"Y+X/4",
    "y + x/2":r"\mathbf{y}+\mathbf{x}/2",
    "y − x/2":r"\mathbf{y}-\mathbf{x}/2",
    "Vx = a² X":r"V_x=a^2X",
    "Vy = 2k Y":r"V_y=2kY",
    "Rx = (Tx − Vx + C/2)/E":r"R_x=(T_x-V_x+C/2)/E",
    "Ry = (Ty − Vy)/E":r"R_y=(T_y-V_y)/E",
    "|Rx + Ry|":r"\lvert R_x+R_y\rvert",
    "Vx and Vy":r"V_x\text{ and }V_y",
    "gives Ty":r"\text{gives }T_y",
    "Ty from E gives Tx":r"T_y\text{ from }E\text{ gives }T_x",
    "−100m":r"-100m",
    "c/[(c+d)(c+d+m)]":r"c/[(c+d)(c+d+m)]",
    "a/[(a+b)(a+b+m)]":r"a/[(a+b)(a+b+m)]",
}
MATH_PARTS=re.compile("("+"|".join(map(re.escape,sorted(REVISION_MATH,key=len,reverse=True)))+")")


def revised_paragraph(text):
    return "".join("$"+REVISION_MATH[fragment]+"$" if i%2 else tex(fragment)
                   for i,fragment in enumerate(MATH_PARTS.split(text)))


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


def latex(blocks,byline=None,*,revision=False,literal_options=True,compact_title=False,target=None):
    header=HEADER
    if target:
        header=re.sub(r"% PLOS[^\n]+","% Free-format journal manuscript. References are embedded in citation order.",header)
        header=header.replace("left=2.75in","left=1in,right=1in").replace("5.25in","6.5in")
        # Change section placement only in the typeset copy. Preserve the exact reviewed text.
        support=("section","Supporting information")
        refs=("section","References")
        if support in blocks and refs in blocks and target["limits"].get("support_before_references",True):
            start,end=blocks.index(refs),blocks.index(support)
            if end>start:
                blocks=[*blocks[:start],*blocks[end:],*blocks[start:end]]
    body=[header]
    compact=compact_title and (target is not None or not byline)
    n=ref=0
    for kind,x in blocks:
        if kind=="title":
            body.append(r"\begin{singlespace}")
            if not compact:
                body.append(r"\vspace*{.2in}")
            body.append(r"{\Large\bfseries\noindent "+tex(x)+r"\par}")
        elif kind=="short":
            body.append(("" if compact else r"\vspace{10pt}")+r"\noindent\textbf{Short title}\quad "+tex(x)+r"\par")
            if byline:
                for item in byline:
                    body.append(r"\noindent "+tex(item)+r"\par")
            else:
                body.append(("" if compact else r"\vspace{25pt}")+r"\noindent Author information withheld for internal assessment.\par")
            if target:
                body.append(r"\smallskip\noindent\textbf{Keywords}\quad "+tex(", ".join(target["keywords"]))+r"\par")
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
        elif kind=="figure":
            body.extend([r"\par\Needspace{290pt}",r"\begin{singlespace}",
                         r"\noindent\begin{minipage}{\linewidth}",
                         r"\includegraphics[width=\linewidth]{Fig1.png}\par",
                         r"\small\textbf{Fig 1.} "+tex(x["caption"])+r"\par",
                         r"\end{minipage}\par",r"\end{singlespace}",r"\normalsize"])
        elif kind=="reference":
            ref+=1
            body.append(r"\Needspace{4\baselineskip}")
            body.append(r"\noindent\hangindent=1.6em\hangafter=1 "+str(ref)+r".\enspace "+tex(x)+r"\par")
        else:
            paragraph=revised_paragraph(x) if revision else tex(x)
            if literal_options:
                # TeX otherwise ligates the two hyphens into an en dash, breaking copied commands.
                paragraph=re.sub(r"(?<!\S)--([a-zA-Z][a-zA-Z0-9-]*)",
                                 r"\\mbox{\\texttt{-{}-\1}}",paragraph)
            body.append(paragraph+r"\par")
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
        if "sections" in document:
            sources.append(dict(number=num,title=r["title"],doi=r["doi"],version=document["version"],
                                document=document["url"],sections_sha256=document["sha256"],
                                metadata_sha256=document["metadata_sha256"],located_pages=[],
                                located_sections=[p["section"] for p in document["sections"]]))
            continue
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
    if "target" in book:
        result["venue_search"]=book["target"]["evidence"]
    if "validation" in plan:
        result["validation"]=results["validation"]
        result["validation_rules"]=results["validation_rules"]
        result["validation_locked"]=reg["validation_locked"]
        result["comparisons"]=book.get("comparisons",[])
        if "reporting" in results:
            result.update(reporting=results["reporting"],report_view=results["report_view"])
        if "exploratory" in results:
            result["exploratory"]=results["exploratory"]
    if "exhibits" in plan:
        import journal_claims
        journal_claims.check(results["tables"],results["claims"])
        result.update(figure=results["figure"],claims=results["claims"])
    if "followup" in results:
        result["followup"]=results["followup"]
    result["verification"]=dict(program="journal_verify.py",requires="Python standard library",
        command="python journal_verify.py S1_File.json"+(" --resample" if kind=="linkage" else ""),
        scope="This check starts from the supplied measurements or aggregates. "
              "Reproduction from the original inputs is a separate step.")
    if "validation" in plan and not results.get("followup"):
        result["verification"].update(program="S2_Code.zip",command="python -I S2_Code.zip S1_File.json",
            scope="Aggregate checks. Append --inputs cases/inputs.json to replay case-level predictions. "
                  "Raw inputs and later exploratory tables require the study-specific programs.")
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
        if key not in answers:
            continue
        check=answers[key]
        lines.extend(["### "+title,check["evidence"],check["calculations"],check["language"]])
        findings(lines,check["issues"])
    if state.get("refined"):
        lines.extend(["### 앞선 검토와의 관계",
            f"앞서 심사한 본문 `{state['parent_article']}`의 분석 결과를 다시 확인했습니다. "
            "기존 검토와 지적은 이번 검토에 제공하지 않았습니다. 아래 사용량은 새 원고와 구분합니다.",
            f"이전 연구까지의 요청 {state['previous_requests']}회 · 이번 원고 {state['requests']}회"])
    checks=["python scripts/journal.py reproduce PROJECT --plan INPUTS.json" if state.get("refined")
            else "python scripts/journal.py replay PROJECT --plan PLAN.json"]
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
    if "target" in state:
        info=state["target"]
        lines=lines[:lines.index("## 투고 규정 확인")]
        n=len(info["evidence"]["comparisons"])
        lines=[line.replace(f"전문 대조 {state['references']}편",f"기존 전문 {state['references']-n}편과 추가 본문 구절 {n}편")
               .replace("추천 편집자와 기피 심사자도 확인합니다.","학술지별 서류를 확인합니다.") for line in lines]
        lines.extend(["## 투고 규정 확인 · "+info["name"],info["basis"],
                      "심사본의 문구와 수치는 유지합니다. 조판할 때 보충자료 안내의 위치는 학술지 설정을 따릅니다.",
                      *["- ["+k+"]("+v+")" for k,v in info["guidance"].items()],
                      "확인일 "+info["checked"]+". 제출 전에 최신 규정을 다시 확인하세요."])
    return "\n\n".join(lines)+"\n"


def bundle(folder,state,reg,source,book,blocks,order,final,answers,*,create=False):
    require(state["next_stage"] is None and state["review"] and not state["errors"],
            "Complete the scientific assessment and correct document errors before export")
    s1=supplement(reg,source,book,final,order)
    if "validation" in reg["plan"]:
        # Use the exact public methods, including corrections made before the assessment.
        start=blocks.index(("sub","Analysis plan and scope"))+1
        end=blocks.index(("sub","Sources and research tools"),start)
        s1["analysis_notes"]=[value for kind,value in blocks[start:end] if kind=="p"]
    if state["kind"]=="thresholds" and state["followup"]:
        extension=checked(folder/"followup-plan.json")
        s1["followup_files"]=[dict(dataset=d["name"],member=d["member"],sha256=extension["files"][d["file"]])
                              for d in extension["plan"]["config"]["datasets"]]
    state["arithmetic"]=journal_verify.verify(s1)
    s1["article_sha256"]=state["article_hash"]
    payload=json.dumps(s1,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n"
    require(not re.search(r"(?i)\b[A-Z]:[\\/]|\bfile://|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}",payload),
            "Remove local path or contact information from the supplement")
    manifest=folder/"bundle.json"
    # Recheck already issued manuscripts with their original typesetting convention.
    ensure_unlinked(manifest)
    layout={} if create else checked(manifest)
    literal=create or layout.get("literal_options",False)
    compact=("report_view" in state) if create else layout.get("compact_title",False)
    texts={"paper.md":state["article"],"paper.tex":latex(blocks,literal_options=literal,compact_title=compact,target=state.get("target")),
           "S1_File.json":payload,"report.md":report(state,reg,answers)}
    payloads={k:v.encode("utf-8") for k,v in texts.items()}
    if "target" in state:
        from journal_round import project_packages
        from journal_figures import graphical_abstract
        project_packages()
        target=state["target"]
        payloads["GraphicalAbstract.png"]=graphical_abstract(target["figure"],target["limits"]["figure_mm"])
    if "validation" in reg["plan"] and not s1.get("followup"):
        from journal_package import validation_code
        # The issued offline program is an archived research artifact. Check it against
        # the signed manifest below rather than substituting today's verifier.
        code=folder/"S2_Code.zip"
        ensure_unlinked(code)
        payloads["S2_Code.zip"]=validation_code() if create else code.read_bytes()
    if "exhibits" in reg["plan"]:
        import journal_figures
        from journal_round import project_packages
        project_packages()
        payloads.update(journal_figures.pair_plot(final["figure"]))
    fingerprints={k:sha256(v).hexdigest() for k,v in payloads.items()}
    if "exhibits" in reg["plan"]:
        import journal_exhibits
        fingerprints.update(journal_exhibits.artifacts(reg["plan"]["exhibits"],folder))
        if "exploratory" in final:
            fingerprints.update(journal_exhibits.artifacts(final["exploratory"],folder))
    for name in [*payloads,"bundle.json","author.json"]:
        ensure_unlinked(folder/name)
        if create:
            require(not (folder/name).exists(),"Existing file would be overwritten: "+name)
    if create:
        if "target" in state:
            from journal_submission import form as author_form
        else:
            from journal_author import form as author_form
        form=author_form(state,reg["plan"]["human_data"])
        for name,value in payloads.items():
            write_atomic(folder/name,value,new=True)
        write_atomic(folder/"author.json",(json.dumps(form,indent=2)+"\n").encode("utf-8"),new=True)
        signed(manifest,files=fingerprints,literal_options=True,compact_title=compact)
    record=checked(manifest)
    saved=record["files"]
    changed=sorted(k for k in saved.keys()|fingerprints.keys() if saved.get(k)!=fingerprints.get(k))
    require(not changed,"The assessment, supplement or document no longer matches: "+", ".join(changed))
    for name,value in payloads.items():
        require((folder/name).read_bytes()==value,"Edited file: "+name)
    state["files"]=fingerprints

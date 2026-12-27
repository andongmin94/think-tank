"""Typeset an IEEE Transactions manuscript from typed blocks and measured values, never arbitrary TeX."""
import re
from math import ceil
from journal_values import require

CITE = re.compile(r"\[@([a-z][a-z0-9_-]+)\]")
VALUE = re.compile(r"<<([A-Za-z0-9_.-]+)(?::(,?d|,?\.[0-9]f))?>>")
COMMANDS = set("""le leq ge geq lt gt neq ne sim to approx simeq times cdot sum prod cap cup perp in notin
max min log lim floor ceil frac tfrac dfrac binom dbinom choose alpha beta delta Delta epsilon eta mu tau
gamma rho sigma theta phi Phi lambda omega Omega pi chi mathbf mathbb mathcal mathrm operatorname text
widehat hat bar overline underbrace left right langle rangle lfloor rfloor lceil rceil ldots cdots dots pm mp
quad qquad ell varepsilon vert lvert rvert mid forall exists gets infty ldots geqslant leqslant
subseteq implies Rightarrow iff equiv big Big bigl bigr Bigl Bigr div bmod pmod mod displaystyle
subset supset emptyset circ tilde widetilde""".split())
SPECIAL = {"&":r"\&", "#":r"\#", "%":r"\%", "_":r"\_", "{":r"\{", "}":r"\}",
           "~":r"\textasciitilde{}", "^":r"\textasciicircum{}", "–":"--", "—":"---",
           "“":"\x60\x60", "”":"''", "’":"'", "−":r"$-$", "°":r"$^\circ$"}


def plain(text):
    require(isinstance(text,str) and text.strip() and text.isprintable() and "\\" not in text and "$" not in text,
            "Use plain printable text outside a formula")
    return "".join(SPECIAL.get(c,c) for c in text)


def math(s, multiline=False):
    require(s.strip() and s.isascii() and s.isprintable() and not any(c in s for c in ("%", "#", "$", "^^", "~")),
            "Use a printable formula")
    for cmd in re.findall(r"\\([a-zA-Z]+|.)",s):
        require(cmd in COMMANDS or cmd in ("{","}",",",";","!"," ","|",":")
                or (cmd=="\\" and multiline), "Unsupported formula command "+cmd)
    require(not s.endswith("\\") and (multiline or "&" not in s), "Incomplete formula")
    depth=0
    for c in re.sub(r"\\[{}]", "", s):
        depth += (c=="{")-(c=="}")
        require(depth>=0,"Unbalanced formula")
    require(not depth,"Unbalanced formula")
    return s


def words(s):
    parts=s.split("$")
    require(len(parts)%2==1 and "\n" not in s,"Check inline math")
    def fragment(x):
        return (" " if x.startswith(" ") else "")+plain(x.strip())+(" " if x.endswith(" ") else "") if x.strip() else x
    return "".join("$"+math(part)+"$" if i%2 else fragment(part) for i,part in enumerate(parts))


def expand(text, values, used):
    def substitute(match):
        ref,fmt=match.groups()
        value=values
        for member in ref.split("."):
            value=value[int(member)] if isinstance(value,list) else value[member]
        require(type(value) in (int,float), "Reference a numeric result")
        rendered=format(value,fmt or "")
        used[ref+(":"+fmt if fmt else "")]=rendered
        return rendered
    body=VALUE.sub(substitute,text)
    require("<<" not in body and ">>" not in body,"Check result references")
    return body


def table(data,render):
    labels=data["head"]
    rows=data["rows"]
    n=len(labels)
    require(n>=2 and rows and all(len(r)==n for r in rows),"Rectangular table required")
    env="table*" if data.get("wide") else "table"
    lines=[r"\begin{"+env+"}[!t]",r"\centering",r"\caption{"+render(data["caption"])+"}",
           r"\footnotesize\setlength{\tabcolsep}{3pt}\renewcommand{\arraystretch}{1.12}",
           r"\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}l"+"r"*(n-1)+r"@{}}",r"\toprule",
           " & ".join(map(render,labels))+r" \\",r"\midrule"]
    for i,row in enumerate(rows):
        if i in data.get("rules",[]):lines.append(r"\midrule")
        lines.append(" & ".join(map(render,row))+r" \\")
    lines.extend([r"\bottomrule",r"\end{tabular*}"])
    if data.get("note"):
        lines.append(r"\par\smallskip\begin{minipage}{\linewidth}\footnotesize "+render(data["note"])+r"\end{minipage}")
    return "\n".join([*lines,r"\end{"+env+"}"])


def plot(data,report,render,public):
    """Two point estimates for each unit, drawn as vector objects in the manuscript."""
    left,right=data["series"]
    units=[r for r in report["sources"] if r["panel"]==data["panel"] and "mae" in r]
    require(1<=len(units)<=15 and left!=right,"Select two series and one to fifteen paired units")
    top=ceil(max(r["mae"][key] for r in units for key in (left,right)))
    inc=max(1,ceil(top/6))
    end=inc*max(1,ceil(top/inc))
    h=14*len(units)+22
    def loc(x):return round(32+198*x/end,2)
    lines=[r"\begin{figure}[!t]",r"\centering\setlength{\unitlength}{1pt}\footnotesize",
           r"\begin{picture}(248,"+str(h+18)+")"]
    def put(x,y,instruction):
        lines.append(r"\put("+str(x)+","+str(y)+"){"+instruction+"}")
    for v in range(0,end+1,inc):
        put(loc(v),16,r"\line(0,1){3}")
        put(loc(v),9,r"\makebox(0,0){"+str(v)+"}")
    put(32,19,r"\line(1,0){198}")
    for i,r in enumerate(units):
        y=h-10-14*i
        label=r["site"].upper() if public else f"S{i+1}"
        require(len(label)<=6,"Use a short label for plotted stations")
        put(26,y,r"\makebox(0,0)[r]{"+plain(label)+"}")
        l,t=loc(r["mae"][left]),loc(r["mae"][right])
        if abs(l-t)>5:put(min(l,t)+2.5,y,r"\line(1,0){"+str(round(abs(l-t)-5,2))+"}")
        put(l,y,r"\circle*{4}")
        put(t,y,r"\circle{5}")
    put(38,h+5,r"\circle*{4}")
    put(44,h+5,r"\makebox(0,0)[l]{"+plain(left)+"}")
    put(101,h+5,r"\circle{5}")
    put(108,h+5,r"\makebox(0,0)[l]{"+plain(right)+"}")
    put(230,h+5,r"\makebox(0,0)[r]{"+render(data["axis"])+"}")
    lines.extend([r"\end{picture}",r"\caption{"+render(data["caption"])+"}",r"\end{figure}"])
    return "\n".join(lines)


def chain(data,render):
    """Align each processing stage with its own readout without external image files."""
    rows=data["rows"]
    require(2<=len(rows)<=6 and all(len(r)==2 for r in rows),"A stage and a readout are required per row")
    height=30*len(rows)-10
    lines=[r"\begin{figure}[!t]",r"\centering\setlength{\unitlength}{1pt}\footnotesize",
           r"\begin{picture}(248,"+str(height)+")"]
    for i,pair in enumerate(rows):
        y=height-19-i*30
        for x,cell in zip((2,138),pair,strict=True):
            lines.append(r"\put("+str(x)+","+str(y)+r"){\framebox(108,18){"+render(cell)+"}}")
        lines.append(r"\put(110,"+str(y+9)+r"){\vector(1,0){28}}")
        if i+1<len(rows):
            lines.append(r"\put(56,"+str(y)+r"){\vector(0,-1){12}}")
    return "\n".join([*lines,r"\end{picture}",r"\caption{"+render(data["caption"])+"}",r"\end{figure}"])


def context(report):
    values={"checks":report["checks"],"capacity":report["protocol_counts"]}
    for p in report["panels"]:
        cert=p["certificates"]
        derived={}
        if "envelope" in cert:
            derived["offset_width"]=cert["envelope"]/p["cases"]
        for name in ("Nested","Five","Scale"):
            derived[name+"_width"]=cert[name]["sum_width"]/p["cases"]
        values[p["name"]]=dict(p,derived=derived)
    if "temporal" in report:values["temporal"]=report["temporal"]["paired"]
    return values


def reference(rec):
    main=plain(rec["authors"])+", \x60\x60"+plain(rec["title"].rstrip("."))+",'' "+r"\emph{"+plain(rec["journal"])+"}"
    if rec.get("details"):
        main+=", "+plain(rec["details"])
    if rec.get("doi"):
        require(re.fullmatch(r"10\.[0-9]{4,9}/[A-Za-z0-9.:/()_-]+",rec["doi"]), "Check DOI")
        main+=", doi: "+r"\url{"+rec["doi"]+"}."
    else:
        url=rec["url"]
        require(re.fullmatch(r"https://[A-Za-z0-9./:_%?=&+-]+",url) and re.fullmatch(r"[A-Za-z0-9., ]+",rec["accessed"]),
                "Use a public source URL and access date")
        main+=". Accessed: "+rec["accessed"]+r". [Online]. Available: \url{"+url+"}"
    return main


HEADER=r"""\RequirePackage[T1]{fontenc}
\documentclass[journal,letterpaper]{IEEEtran}
\usepackage{amsmath,amssymb,booktabs,xurl}
\usepackage{fontspec}
\setmainfont{texgyretermes-regular.otf}[
  BoldFont=texgyretermes-bold.otf,ItalicFont=texgyretermes-italic.otf,
  BoldItalicFont=texgyretermes-bolditalic.otf]
\urlstyle{same}
\begin{document}"""


def render(spec,report,author=None):
    values=context(report)
    used={}
    cited=[]
    references={r["id"]:r for r in spec["references"]}
    require(len(references)==len(spec["references"])>0,"Use unique reference keys")
    def cite(m):
        key=m[1]
        require(key in references,"Unknown citation "+key)
        if key not in cited:cited.append(key)
        return r"\cite{"+key+"}"
    def resolved(s):
        return expand(s,values,used)
    def fmt(s):
        text=words(resolved(s))
        text=CITE.sub(cite,text)
        require("[@" not in text and not re.search(r"\[\d+\]",text),"Use keyed references")
        return re.sub(r"\b(Table|Fig[.]|Section) (?=[IVX0-9]+\b)",r"\1~",text)
    title=plain(spec["title"])
    abstract=resolved(spec["abstract"])
    require(150<=len(abstract.split())<=250 and not re.search(r"[\[\]$\n\\]",abstract),
            "Use a single abstract of 150 to 250 words without citations or formulas")
    keys=spec["keywords"]
    require(3<=len(keys)<=8 and keys==sorted(keys,key=str.casefold) and len(set(map(str.casefold,keys)))==len(keys),
            "Use distinct index terms in alphabetical order")
    disclosure=spec["disclosure"]
    require(len(disclosure)>=100 and spec["ai_system"] in disclosure,"Identify the AI system and its role")
    thanks=[]
    if spec.get("funding"):thanks.append(plain(spec["funding"]))
    if author:
        names=plain(author["byline"])
        thanks.extend(plain(t) for t in author["addresses"])
    else:
        names="Anonymous"
    address="".join(r"\thanks{"+s+"}" for s in thanks)
    lines=[HEADER,r"\title{"+title+"}",r"\author{"+names+address+"}",r"\maketitle",
           r"\begin{abstract}",plain(abstract),r"\end{abstract}",r"\begin{IEEEkeywords}",
           plain(", ".join(keys))+".",r"\end{IEEEkeywords}"]
    for section in spec["sections"]:
        lines.append(r"\section{"+plain(section["heading"])+"}")
        for item in section["body"]:
            if isinstance(item,str):
                lines.append(fmt(item)+"\n")
                continue
            require(len(item)==1, "One typed block at a time")
            k,body=next(iter(item.items()))
            if k=="sub":
                lines.append(r"\subsection{"+plain(body)+"}")
            elif k=="equation":
                eq=math(resolved(body),True)
                if "&" in eq or "\\\\" in eq:eq=r"\begin{aligned}"+eq+r"\end{aligned}"
                lines.append(r"\begin{equation}"+eq+r"\end{equation}")
            elif k=="table":lines.append(table(body,fmt))
            elif k=="chain":lines.append(chain(body,fmt))
            elif k=="plot":lines.append(plot(body,report,fmt,spec.get("public_site_codes") is True))
            else:raise ValueError("Unsupported block "+k)
    require(set(cited)==set(references), "Uncited references: "+str(set(references)-set(cited)))
    require(used,"Link the manuscript to numeric results")
    lines+=[r"\section*{Acknowledgment}",plain(disclosure)]
    if spec.get("interests"):lines.extend(["",plain(spec["interests"])])
    if "reference_break" in spec:
        ref=spec["reference_break"]
        require(type(ref) is int and 1<ref<=len(cited),"Use a reference number in the bibliography")
        lines.append(r"\IEEEtriggeratref{"+str(ref)+"}")
    lines+=[r"\begin{thebibliography}{"+str(len(cited))+"}"]
    lines.extend(r"\bibitem{"+k+"} "+reference(references[k]) for k in cited)
    lines.extend([r"\end{thebibliography}",r"\end{document}",""])
    return "\n".join(lines),dict(title=spec["title"],abstract=abstract,keywords=keys,cited=cited,cells=used)

"""Bind correction requests to the unaltered assessment. Check public input provenance locally."""
from pathlib import Path
import re
from urllib.parse import urlsplit

from _publication_files import digest_file, ensure_unlinked
from autoresearch import digest
from events import read
from journal_analysis import signed
from journal_values import require, table
from study_replication import checked, resolve_source


def issues(review):
    if review["required"] or review["verdict"] not in ("minor_revision","major_revision"):
        return review["required"]
    # Some structured replies contain the complete required list as JSON inside a text field.
    # Accept only a single explicit, complete array. Preserve the signed reply verbatim.
    import json
    candidates=[]
    for key in ("limitations","assessment","evidence","scientific_contribution","reproducibility"):
        text=review.get(key,"").strip().strip("\u200e\u200f").strip()
        if not text.startswith("{"):
            continue
        try:
            data=json.loads(text)
        except ValueError:
            continue
        if not isinstance(data,dict) or "required" not in data:
            continue
        items=data["required"]
        if not isinstance(items,list) or not items:
            return []
        converted=[]
        for item in items:
            if not isinstance(item,dict) or set(item) not in (
                {"location","problem","change"},{"location","problem","remedy"}
            ) or not all(isinstance(s,str) and s.strip() for s in item.values()):
                return []
            converted.append(dict(location=item["location"],problem=item["problem"],
                                  change=item.get("change",item.get("remedy"))))
        candidates.append(converted)
    # Only an explicitly labelled, consecutively numbered list. Never infer requirements from a verdict.
    summary=review["assessment"]
    match=re.search(r"(?im)^\s*required\s*:?\s*\n(.*\S)\s*\Z",summary,re.S)
    inline=list(re.finditer(r"(?im)(?:^|(?<=[.!?])\s+)required\s*[:–—-]\s*(?=[①-⑳])",summary))
    if len(candidates)+len(inline)+int(bool(match))!=1:
        return []
    if candidates:
        return candidates[0]
    if inline:
        content=summary[inline[0].end():]
        if re.search(r"\n\s*\S|\s\d+[.)]\s",content):
            return []
        items=re.split(r"(?<!\S)([①-⑳])\s+",content)
        if len(re.findall("[①-⑳]",content))!=len(items)//2:
            return []
        items[1::2]=[str(ord(n)-ord("①")+1) for n in items[1::2]]
    else:
        items=re.split(r"(?m)^\s*(\d+)[.)]\s+",match[1])
    if items[0] or len(items)<3:
        return []
    result=[]
    for number,body in zip(items[1::2],items[2::2],strict=True):
        if int(number)!=len(result)+1 or not body.strip():
            return []
        result.append(dict(location=f"검토 요약의 필수 수정 {number}",problem=body.strip(),
                           change="위에 명시한 요청을 근거와 대조해 반영합니다."))
    return result


def archives(plan):
    require(set(plan)=={"directory","archives"} and isinstance(plan["archives"],list)
            and 1<=len(plan["archives"])<=120,"Supply a directory and a public file list")
    root=Path(plan["directory"])
    require(root.is_absolute() and root.is_dir(),"Select a local directory")
    public=[]
    observed=set()
    for spec in plan["archives"]:
        require(set(spec)=={"file","source","url","sha256"},"Specify source, file, public URL and SHA-256")
        label,url=spec["source"],spec["url"]
        link=urlsplit(url)
        require(isinstance(label,str) and 1<=len(label)<=96 and label.isprintable()
                and re.fullmatch(r"https://[A-Za-z0-9.-]+/[A-Za-z0-9_./%+~-]+",url)
                and link.hostname and "." in link.hostname and link.path.split("/")[-1]
                and len(url)<=600 and ".." not in link.path.split("/"),"Use a public HTTPS file URL without credentials")
        fingerprint=digest_file(resolve_source(root,spec["file"]))
        require(fingerprint==spec["sha256"] and fingerprint not in observed,"Repeated or changed archive")
        observed.add(fingerprint)
        public.append(dict(source=label,url=url,filename=link.path.split("/")[-1],sha256=fingerprint))
    require(len(set(x["url"] for x in public))==len(public),"Repeated public file URL")
    return public


def provenance(folder,review,command,path):
    file=folder/"provenance.json"
    ensure_unlinked(file)
    if command=="provenance":
        require(not file.exists() and not (folder/"respond.request.json").exists(),
                "Identify the public archives before responding")
        records=archives(read(path))
        signed(file,assessment=digest(review),archives=records)
    if not file.exists():
        return []
    doc=checked(file)
    require(doc["assessment"]==digest(review),"File map belongs to another review")
    if command=="check-archives":
        require(doc["archives"]==archives(read(path)),"The public files or their locations changed")
    return doc["archives"]


def crossings(panels):
    rows=[]
    for sample in panels:
        for selection,offset in (("Original",0),("First",5)):
            for code,step in (("U",1),("G",3)):
                for group in (0,1):
                    cells=[(r[offset+step],r[offset+step+1],r[-1]) for r in sample["cells"] if r[offset]==group]
                    require(cells and all(y==4 for x,y,n in cells if x==4),"Missing cohort or decreasing mover count")
                    first=sum(n for x,y,n in cells if x==4)
                    last=sum(n for x,y,n in cells if y==4)
                    late=sum(n for x,y,n in cells if (x,y)==(1,4))
                    require(0<=late<=last-first,"Late crossings inconsistent with state counts")
                    rows.append([sample["name"],selection,code,"AB"[group],first,last,late])
    return table("Reclassification by key selection and cohort",["Source","Key","Rule","Group","M1","M2","Late"],rows,
                 "M1 and M2 count state 4 at the shorter and longer horizons. Late counts transitions from "
                 "state 1 to state 4 within a rule. All transitions use the joint observations for both selections.")


def enrich(folder,reg,results,review,command,path):
    public=provenance(folder,review,command,path)
    final=dict(results)
    methods=[]
    if public:
        final["archives"]=public
        methods.append("S1 File maps each public archive to its download URL, filename and SHA-256 digest "
                       "of the downloaded bytes before preprocessing.")
    if reg["plan"]["kind"]=="linkage" and "followup" in results:
        panels=results["followup"]["observations"]
        detail=crossings(panels)
        final["supplement"]=[*results["supplement"],detail]
        first=next((p["name"] for p in panels if p["period"]=="Original"),"")
        label=first+" (original)"
        t=results["tables"]
        base=next((r for r in t[2]["rows"] if r[0]==label),None)
        if base:
            j=next(r for r in t[0]["rows"] if r[0]==label)[5]
            old=f"In {first}, the change was {j} percentage points."
            new=(f"In {first}, the cohort contrast in the change in shift (C) was {base[1]} percentage points "
                 f"with continuous linkage and {base[2]} with observation stopped at the first gap. The signed "
                 f"difference J (stopped minus continuous, calculated before rounding) was {j} points.")
            final["abstract"]=results["abstract"].replace(old,new)
        methods.append("After comparing the two selections we also counted movers at both horizons and late "
                       "crossings among earlier purchasers with low exposure for each key selection, cohort "
                       "and observation rule (S1 File).")
        for x in public:
            if any(s["name"]==x["source"] and s["period"]=="Holdout" for s in panels):
                methods.append(f"For the entrant comparison we read the event timestamps in {x['filename']} "
                               f"from {x['url']} to establish the observation dates.")
    if methods:
        final["methods"]=[*results["methods"],*methods]
    return final

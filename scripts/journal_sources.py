"""Locate public evidence, bind it to exact documents, and keep local filenames out of model prompts."""
from datetime import datetime, timezone
from pathlib import Path
import re

from _publication_files import digest_file, ensure_unlinked
from autoresearch import digest
import _scholar_sources as indexes
from events import read
from journal_analysis import signed
from journal_values import require
import study_fulltext as text
import study_literature
from study_replication import checked


def search_plan(manifest):
    terms=manifest["queries"]
    require(isinstance(terms,list) and 1<=len(terms)<=3 and all(
            isinstance(t,str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9 -]{4,149}",t) for t in terms),
            "Use one to three short public keyword queries")
    return {"queries":terms, "concepts":list(dict.fromkeys(
        term for group in manifest["topics"].values() for term in group))}


def search(folder, manifest, consent):
    plan=search_plan(manifest)
    require(not (folder/"evidence.json").exists() and consent==digest(plan["queries"]),
            "Approve the exact public queries before collecting evidence")
    return study_literature.collect(folder, plan)


def locate(pages, topics, preferred):
    """Select different body pages and favor sentences covering methods and limitations."""
    words=list(dict.fromkeys(term.lower() for terms in topics.values() for term in terms))
    candidates=[]
    for n,page in enumerate(pages,1):
        if n==1:
            continue
        # Do not rank references or e-mail addresses as supporting passages.
        content=re.split(r"\b(?:REFERENCES|References|Bibliography)\s+(?=[A-Z\[])",page,maxsplit=1)[0]
        for item in re.finditer(r"[^.!?]{30,}?[.!?](?=\s|$)",content):
            sentence=item.group(0).strip()
            if ("@" in sentence or "http" in sentence or not sentence.isprintable()
                    or len(re.findall(r"[A-Za-z]{3,}",sentence))<7):
                continue
            terms={w for w in words if w in sentence.casefold()}
            score=len(terms)+sum(3 for t in preferred if t.lower() in sentence.casefold())
            if score:
                candidates.append((n,sentence[:96],terms,score))
    choices=[]
    used=set()
    while candidates and len(choices)<5:
        n,phrase,terms,_=max(candidates,key=lambda x:x[3]+len(x[2]-used))
        choices.append([n,phrase])
        used.update(terms)
        candidates=[x for x in candidates if x[0]!=n]
    require(len(choices)>=2,"Add manually checked text anchors on two pages of this paper")
    return sorted(choices)


def clean(s):
    return " ".join("".join(c if c.isprintable() else " " for c in s).split())


def public(record):
    r=record["document"]
    if "sections" in r:
        return dict(key=record["id"],title=record["title"],version=r["version"],doi=record["doi"],
                    authors=record["authors"],year=record["year"],venue=record["venue"],
                    excerpts=r["sections"])
    return dict(key=record["id"],title=record["title"],version=r["version"],doi=record["doi"],
                authors=record["authors"],year=record["year"],venue=record["venue"],pages=len(r["page_hashes"]),
                locations=r["signals"],excerpts=[dict(page=t["page"],text=clean(t["text"])) for t in r["passages"]])


def inspect(path, cfg):
    topics=cfg["topics"]
    require(1<=len(topics)<=8 and all(
        isinstance(k,str) and 1 <= len(k) <= 60 and isinstance(v,list) and 1<=len(v)<=16 and
        all(isinstance(x,str) and 2<=len(x)<=72 and x.isprintable() for x in v)
        for k,v in topics.items()), "Specify the literature comparison dimensions")
    papers=cfg["papers"]
    require(1<=len(papers)<=20,"Select one to twenty full texts for detailed comparison")
    confirmed=[]
    for number,paper in enumerate(papers,1):
        fields={"file","title","authors","doi","year","venue","url","version"}
        require(fields <= set(paper) <= fields|{"anchors","preferred"} and
                all(isinstance(paper[k],str) and paper[k].strip() and paper[k].isprintable()
                    for k in fields-{"year","doi"}) and type(paper["year"]) is int
                and 1600 <= paper["year"] <= datetime.now(timezone.utc).year+1
                and (paper["doi"] is None or re.fullmatch(r"10\.\d{4,9}/[-._();/:A-Za-z0-9]+",paper["doi"])),
                "Provide authors, article title, year, venue, public URL, version and DOI where available")
        file=Path(paper["file"])
        if not file.is_absolute():
            require(file.name==paper["file"],"Use a neighboring paper or an absolute path")
            file=path.parent/file
        ensure_unlinked(file)
        sha=digest_file(file)
        pages=text.pages(file)
        item=dict(file=file.name,id=f"R{number}",url=paper["url"],version=paper["version"])
        try:
            item["anchors"]=paper.get("anchors") or locate(pages,topics,paper.get("preferred",[]))
            rec=text.inspect(file.parent,dict(id=item["id"],title=paper["title"]),item,topics,body=pages)
            require(sha==rec["sha256"] and all("@" not in p["text"] for p in rec["passages"]),
                    "Check the PDF version or choose body anchors away from contact details")
        except ValueError as e:
            raise ValueError(f"{file.name}: {e}") from e
        confirmed.append(dict(id=item["id"],document=rec,**{k:paper[k] for k in
                              ("title","authors","year","venue","doi")}))
    for values in ([p["document"]["sha256"] for p in confirmed], [(p["doi"] or p["document"]["url"]).lower() for p in confirmed],
                   [text.key(p["title"]) for p in confirmed]):
        require(len(set(values))==len(papers),"Duplicate paper or edition")
    return confirmed


def attach(folder, path, registration, *, verify=False, prior=()):
    config=read(path)
    plan=search_plan(config)
    file=folder/"evidence.json"
    require(verify or not file.exists(),"Evidence is already frozen")
    works=inspect(path,config)
    if prior:
        import journal_validation
        journal_validation.literature({"prior_work":prior},works)
        journal_validation.compare_texts(config,prior,works)
    require(config==read(path),"Literature manifest changed during comparison")
    record=dict(registration=registration,manifest=digest(config),queries=plan["queries"],
                topics=config["topics"],works=works)
    if prior:
        record["comparisons"]=config["comparisons"]
    index=folder/"literature.json"
    if index.exists():
        hits=read(index)
        require(hits["plan"]==digest(plan),"Search queries no longer match the manifest")
        indexes.validate(hits["records"],limit=30)
        record.update(search=digest(hits),total=len(hits["records"]),missed=hits["missed"])
    if verify:
        frozen=checked(file)
        require(record=={k:v for k,v in frozen.items() if k not in ("sha256","acquired")},
                "A source record or text location has changed")
    else:
        signed(file,acquired=datetime.now(timezone.utc).isoformat(),**record)


def bind(folder, registration):
    record=checked(folder/"evidence.json")
    require(record["registration"]==registration,"The evidence belongs to another experiment")
    if "search" in record:
        require(digest(read(folder/"literature.json"))==record["search"],"Changed search results")
    return record


def annotate(folder,book,path):
    """Attach bibliographic details after the source comparison, without replacing a cited work."""
    file=folder/"references.json"
    ensure_unlinked(file)
    if path:
        require(not (folder/"check.request.json").exists() and not file.exists(),
                "Complete bibliographic details once before the technical check")
        doc=read(path)
    elif file.exists():
        item=checked(file)
        require(item["evidence"]==book["sha256"],"Source list has changed")
        doc=item["details"]
    else:
        return
    require(set(doc)=={"articles","datasets"} and isinstance(doc["articles"],dict)
            and isinstance(doc["datasets"],list),"Supply articles and datasets")
    records={ref["id"]:ref for ref in book["works"]}
    def plain(v):
        return isinstance(v,str) and 1<=len(v)<=440 and v.isprintable() and "[" not in v and "]" not in v
    for key,fields in doc["articles"].items():
        require(key in records and set(fields)=={"doi","authors","journal","volume","issue","pages"}
                and fields["doi"]==records[key]["doi"] and
                all(plain(fields[k]) for k in ("authors","journal","volume","pages"))
                and (not fields["issue"] or plain(fields["issue"])),
                "Check the cited work and its publication details")
        records[key]["authors"]=fields["authors"]
        records[key]["publication"]=fields
    seen=set()
    for item in doc["datasets"]:
        identity=item.get("doi") or item.get("url","")
        by_doi="doi" in item
        require(set(item)=={"authors","title","repository","year","doi" if by_doi else "url"} and
                all(plain(item[k]) for k in ("authors","title","repository")) and
                type(item["year"]) is int and 1600<=item["year"]<=datetime.now(timezone.utc).year and
                plain(identity) and re.fullmatch(r"10\.\d{4,9}/[-._();/:A-Za-z0-9]+" if by_doi else
                    r"https://[A-Za-z0-9.-]+/[\w./%~-]*",identity) and
                identity.lower() not in seen,"Check the dataset reference")
        seen.add(identity.lower())
    book["datasets"]=doc["datasets"]
    if path:
        signed(file,evidence=book["sha256"],details=doc)

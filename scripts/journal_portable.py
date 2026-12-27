"""Offline S1 verification and optional replay, also the entry point for S2_Code.zip."""
import argparse
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path
import sys

from journal_values import require
import journal_verify

REPORTS = {"oscillators":"journal_modes","measurements":"journal_choice",
           "thresholds":"journal_tradeoffs","linkage":"journal_fragility"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def tables(items):
    # Captions and notes can undergo separately recorded editorial changes.
    return [(t["title"],t["columns"],t["rows"]) for t in items]


def content_hash(doc):
    """Protect fields not represented in rounded displays, including raw input fingerprints."""
    body = {k:v for k,v in doc.items() if k!="content_sha256"}
    return sha256(json.dumps(body,ensure_ascii=False,sort_keys=True,allow_nan=False,
                             separators=(",",":")).encode()).hexdigest()


def retitle(items,changes,figure=None):
    """Apply only reviewed wording to table titles. Each source title must be unique."""
    for old,new in changes:
        index = [i for i,t in enumerate(items) if t["title"]==old]
        require(len(index)==1 and new and new.isprintable() and all(t["title"]!=new for t in items),
                "Specify a distinct title for one measured table")
        items[index[0]]["title"] = new
        if figure and figure["table"]==index[0]+1:
            require(figure["source"]==old,"Figure title and source do not match")
            figure["source"] = new


def check(doc, *, detailed=True):
    require(doc["format"]=="Think Tank revision S1", "Select a revision supplement")
    if "content_sha256" in doc:
        require(doc["content_sha256"]==content_hash(doc), "Changed supplement")
    base,plan = doc["baseline"],doc["protocol"]
    kind = plan["kind"]
    require(base["protocol"]["kind"] == kind, "Mismatched benchmark")
    prior = journal_verify.verify(base)
    module = import_module(REPORTS[kind])
    regenerated = module.report(plan["config"],base,doc["observations"])
    if "challenge" in plan:
        from journal_claims import check as check_claims
        from journal_challenge import extend
        regenerated = extend(regenerated,plan,base,doc["observations"])
    if "additional" in doc:
        import journal_after
        spec = doc["additional"]
        values = journal_after.compute(plan,doc["observations"],spec,base)
        regenerated = journal_after.include(regenerated,dict(spec=spec,values=values))
        if doc.get("decision_checks"):
            from journal_post import decisions
            regenerated["supplement"].extend(decisions(plan,doc["observations"],spec))
    retitle(regenerated["tables"],doc.get("headings",[]),regenerated.get("figure"))
    if "challenge" in plan:
        caption = doc["figure"].get("caption")
        require(isinstance(caption,str) and caption.strip() and caption.isprintable()
                and dict(regenerated["figure"],caption=caption)==doc["figure"],
                "Figure disagrees with the measured table")
        check_claims(regenerated["tables"],doc["claims"])
    require(tables(regenerated["tables"]) == tables(doc["measurements"])
            and tables(regenerated["supplement"]) == tables(doc["support"])
            and regenerated["criterion_met"] == doc["criterion_met"], "One or more published values differ")
    if detailed and kind=="measurements":
        module.check_rows(doc["observations"]["rows"],plan["config"],exhaustive=True)
    return dict(study=kind,baseline=prior,verified_tables=len(regenerated["tables"]),
                verified_support=len(regenerated["supplement"]),criterion_met=regenerated["criterion_met"])


def repeat(doc, paths):
    from journal_remeasure import measure
    prior,plan = doc["baseline"],doc["protocol"]
    result = measure(plan,prior,paths)
    require(result["inputs"]==doc["inputs_sha256"] and result["observations"]==doc["observations"],
            "Raw files or recalculated observations differ")
    if plan["kind"]=="oscillators":
        from journal_oscillators import measure as solve
        from journal_shape import measure as additional
        extra = prior["followup"]
        require(solve(prior["config"])==prior["observations"]
                and additional(extra["settings"],dict(plan=prior),None,None)==extra["observations"],
                "The harmonic calculations differ")
    if "challenge" in plan and "additional" in doc:
        from journal_post import collect
        spec=doc["additional"]
        request=dict(spec["settings"])
        if plan["kind"]=="linkage":
            request["files"]=paths
        require(collect(plan,prior,result["observations"],doc["inputs_sha256"],request)==spec,
                "Post-assessment calculations changed")
    elif plan["kind"]=="linkage" and "additional" in doc:
        import journal_variants
        ranked = doc["additional"]["variants"]
        audit = journal_variants.collect(plan["config"],prior,result["observations"],paths,
                                         doc["inputs_sha256"],len(ranked[0]["variants"]))
        require(audit==ranked,"Entry or alternative assignment counts changed")
    return dict(study=plan["kind"],files=len(paths),observations_matched=True)


def keyed_digest(main,grid):
    """Allow the numerical displays to be checked without distributing the joint profiles."""
    return content_hash(dict(main=tables(main),grid=tables(grid)))


def selection_tables(support,settings):
    count = len(settings["spans"])+2+sum(k in settings for k in ("tolerances","rate_counts","agreement"))
    return support[-count:]


def keyed_replay(doc,paths):
    from journal_alternative_ranks import verify_inputs
    from journal_fixed_entry import duration_comparisons
    from journal_gaps import keyed
    from journal_opportunity import recount,validate
    from journal_opportunity_report import report
    import journal_post
    require(doc["kind"]=="linkage" and "keyed_files" in doc and doc["content_sha256"]==content_hash(doc),
            "Select an unchanged S3 specification for paired event histories")
    cfg,extra,cohort = doc["analysis"],doc["challenge"],doc["keys"]
    external = extra["external"]
    sources = [*cfg["panels"],external]
    require(doc["keyed_files"]==[name for spec in sources for name in spec["files"]],
            "Changed list of event archives")
    validate(cfg,extra,paths)
    verify_inputs(sources,paths,doc["inputs_sha256"])
    plan = dict(kind="linkage",config=cfg,challenge=extra)
    refs = doc["reference_panels"]
    previous = dict(observations=dict(cohorts=cohort,samples=refs))
    original = [keyed(paths,s,p,cohort,cfg) for s,p in zip(cfg["panels"],refs,strict=True)]
    blocked = set()
    paired = [recount(s,p,paths,cohort,extra,blocked,external=False)
              for s,p in zip(cfg["panels"],original,strict=True)]
    paired.append(recount(external,dict(external,days=original[0]["days"]),paths,cohort,extra,blocked,external=True))
    obs = dict(panels=original,challenge=dict(panels=paired,distinct_reference_codes=len(blocked)))
    del blocked
    audit = journal_post.collect(plan,previous,obs,doc["inputs_sha256"],dict(doc["additional"],files=paths))
    main = report(cfg,extra,obs,previous)["tables"]
    post = journal_post.report(plan,previous,obs,audit)
    main.extend(post["tables"])
    retitle(main,doc.get("headings",[]))
    grid = selection_tables(post["supplement"],audit["settings"])
    require(keyed_digest(main,grid)==doc["keyed_tables_sha256"],"Keyed results differ from the reviewed tables")
    return dict(study=plan["kind"],files=len(doc["keyed_files"]),verified_tables=len(main),
                duration_comparisons=duration_comparisons(grid,audit["settings"]["spans"]),
                verified_grid_tables=len(grid),main=tables(main),grid=tables(grid))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("supplement",type=Path)
    parser.add_argument("--raw",type=Path,help="Local JSON map of file names to absolute paths")
    args = parser.parse_args()
    doc = read(args.supplement)
    require("content_sha256" in doc and doc.get("package_sha256")==sha256(Path(sys.argv[0]).read_bytes()).hexdigest(),
            "Select the input document and S2 Code from the same export")
    if doc["format"]=="Think Tank S3 input specification":
        require(args.raw is not None, "Provide the local file map with --raw to verify S3")
        evidence = keyed_replay(doc,read(args.raw))
    else:
        evidence = check(doc)
        if args.raw:
            evidence["raw"] = repeat(doc,read(args.raw))
    text = args.supplement.with_name("paper.md")
    evidence["checked_article"] = text.is_file()
    if text.is_file():
        require(sha256(text.read_bytes()).hexdigest()==doc["article_sha256"], "Different article")
    print(json.dumps(evidence,allow_nan=False))


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,KeyError,TypeError,ImportError,ArithmeticError,IndexError) as exc:
        sys.exit("Verification failed. "+str(exc))

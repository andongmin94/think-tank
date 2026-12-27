"""Local integration tests. No account, internet or researcher files."""
from copy import deepcopy
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import _study_stats as stats
import journal as app
import journal_analysis as analysis
import journal_author
import journal_entry as entry
import journal_frontier as frontier
from journal_export import latex, tex
import journal_oscillators as osc
import journal_repetition as repetition
import journal_reproduce as reproduce
import journal_raw_events as raw_events
import journal_selection as selection
import journal_response as response
import journal_shape as shape
import journal_sources as lit
import journal_thresholds as thresholds
import journal_transfer as transfer
import journal_verify as verifier
import journal_writing as writing
from study_replication import checked


def save(file,doc):
    file.write_text(json.dumps(doc,ensure_ascii=False),encoding="utf-8")
    return file


@pytest.fixture
def example(tmp_path,monkeypatch):
    project=tmp_path/"두 실험"
    project.mkdir()
    save(project/"research.json",dict(schema_version=1,question="What is the difference in response time?",
        status="ready",runs=[],hypothesis="Measurements agree."))
    data=dict(unit="subject",group="treatment",groups=["A","B"],value="reading",measure="seconds",
              sources=[dict(label="Setup",files=["observations.csv"])],references=[])
    design=dict(kind="measurements",config=dict(data=data,design="paired"),hypothesis="The average time rises.",
                alternative="There is no difference.",test="Compare the unit means.",limits="Fixed test conditions.",
                data="The anonymized measurements are held at the test facility.",human_data=True)
    plan=save(tmp_path/"instrument.json",design)
    text="subject,treatment,reading\n"+"".join(f"private-{i},A,{i}\nprivate-{i},B,{2*i}\n" for i in range(1,35))
    (tmp_path/"observations.csv").write_text(text,encoding="utf8")
    (tmp_path/"repeat.csv").write_text(text.replace("private-","unseen-"),encoding="utf8")
    papers=[]
    for i in (1,2):
        title=f"Methods for repeated measurement of calibration signals {i}"
        doc=f"{title}. " + "A discussion of a public maintenance facility. "*26
        for name in ("Detailed procedure","Interpreting observations"):
            doc+="\f"+name+". "+("Repeated measurements give information about calibration and the instrument. "*18)
        doc+=" References. Smith and Lee reviewed sensors."
        (tmp_path/f"source{i}.txt").write_text(doc,encoding="utf8")
        papers.append(dict(file=f"source{i}.txt",title=title,doi=f"10.9000/test{i}",
                           url=f"https://example.org/article{i}",version="Author manuscript",
                           venue="Testing",year=2001+i,authors=f"Jones {i}"))
    manifest=save(tmp_path/"public.json",dict(queries=["instrument calibration"],
                  topics=dict(instrument=["calibration","measurements"]),papers=papers))
    monkeypatch.setattr(stats,"DRAWS",80)
    return project,plan,manifest


def local(example):
    p,design,texts=example
    assert app.execute(p,"register",path=design)["next_stage"]=="run"
    assert app.execute(p,"run",path=design)["next_stage"]=="evidence"
    assert app.execute(p,"evidence",path=texts)["next_stage"]=="write"
    return p


def narrative(n,conclusion):
    return dict(title="Comparison of recorded instrument responses",short="Instrument responses",
                opening="We compared paired response times.",implication="Differences depend on the test setting.",
                introduction=["We evaluated methods [R2]. Literature also describes an alternative [R1]."],
                methods=["Operators followed a shared test procedure."],
                reading=["The effect depends on the observations."]*n,
                discussion=["The comparison has implications for test design."],
                limitations=["Our measurements share a test environment."],conclusion=conclusion)


def issue():
    return dict(location="Conclusion",problem="Clarify the setting",change="Give the boundary.")


def assessment(accept):
    return dict(verdict="accept" if accept else "minor_revision",assessment="Independent recommendation",
        evidence="Tables cited",scientific_contribution="Instrument comparison",reproducibility="Recorded",
        limitations="Small",required=[] if accept else [issue()])


def double(monkeypatch,p,answers):
    calls=[]
    def request(packet,schema,project,*,batched,timeout):
        assert p==project and batched and timeout==900
        assert all(k not in packet for k in ["private-","unseen-","observations.csv","repeat.csv",str(p),"source1.txt"])
        calls.append(packet)
        return answers.pop(0)
    monkeypatch.setattr(app.model,"request",request)
    return calls


def step(p,name):
    waiting=app.execute(p,"verify",preview=True)
    assert waiting["next_stage"]==name, waiting["errors"]
    return app.execute(p,name,consent=waiting["token"])


def followup(example):
    _,design,_=example
    cfg=dict(original=str(design),sources=[dict(label="Other",files=["repeat.csv"])],direction="increase")
    return save(design.parent/"new.json",dict(kind="measurements",config=cfg,hypothesis="Time still increases.",
            criterion="We require a positive estimated difference.",limits="Different devices in one facility."))


def test_registration_replay_consent_and_text_integrity(example,monkeypatch):
    p=local(example)
    _,path,manifest=example
    monkeypatch.setattr(app.model,"request",lambda *a,**kw:pytest.fail("Unexpected account request"))
    with pytest.raises(ValueError,match="registered"):
        app.execute(p,"register",path=path)
    with pytest.raises(ValueError,match="frozen"):
        app.execute(p,"run",path=path)
    assert app.execute(p,"replay",path=path)["current_code"]
    assert app.execute(p,"check-texts",path=manifest)["references"]==2
    with pytest.raises(ValueError,match="fresh confirmation"):
        app.execute(p,"write",consent="bad")
    assert not (p/"journal/write.request.json").exists()
    with pytest.raises(ValueError,match="preceding"):
        app.execute(p,"review",consent="bad")
    raw=path.parent/"observations.csv"
    raw.write_text(raw.read_text(encoding="utf8")+"private-1,B,30\n",encoding="utf8")
    with pytest.raises(ValueError,match="no longer"):
        app.execute(p,"replay",path=path)
    doc=path.parent/"source1.txt"
    doc.write_text(doc.read_text(encoding="utf8")+" Another line.",encoding="utf8")
    with pytest.raises(ValueError,match="changed"):
        app.execute(p,"check-texts",path=manifest)
    file=p/"journal/protocol.json"
    save(file,{**checked(file),"question":"A new research question?"})
    with pytest.raises(ValueError,match="Edited record"):
        app.execute(p,"verify")


def test_figure_tiff_alignment_is_deterministic():
    from io import BytesIO
    from PIL import Image
    from journal_figures import tiff_padding
    for width in (1,2):
        stream=BytesIO()
        Image.new("RGB",(width,1),"white").save(stream,"TIFF",compression="tiff_lzw")
        data=stream.getvalue()
        with Image.open(BytesIO(data)) as img:
            end=img.tag_v2[273][-1]+img.tag_v2[279][-1]
            assert img.tag_v2.offset-end==width%2
        if width==1:
            altered=data[:end]+b"X"+data[end+1:]
            assert tiff_padding(altered)==data[:end]+b"\0"+data[end+1:]
        else:
            assert tiff_padding(data)==data


def test_measurement_exhibits(example,monkeypatch):
    p,path,_=example
    root=path.parent
    def fingerprint(file):
        return sha256(file.read_bytes()).hexdigest()
    plan=json.loads(path.read_text(encoding="utf8"))
    csv=root/"observations.csv"
    data=dict(inputs={csv.name:fingerprint(csv)},supplement=[],tables=[
        dict(title="Repeated trials",columns=["Set","A","B"],rows=[["All","1","3"]],note="All trials.")])
    prepared=save(root/"summary.json",data)
    (p/"journal").mkdir()
    script=p/"journal/S2_Check.py"
    script.write_text("raise RuntimeError('Do not run a supplied file')",encoding="utf8")
    plan["exhibits"]=dict(file=prepared.name,sha256=fingerprint(prepared),
        methods=["We tabulated repeated trials."],description="S2 File. Study code.",
        artifacts={script.name:fingerprint(script)},figure=dict(table=3,rows=[["All",0]],
        series=[["A",1],["B",2]],axis="Seconds",caption="Trial means."))
    save(path,plan)
    local(example)
    assert app.execute(p,"replay",path=path)["current_code"]
    def reading(n):
        return dict(narrative(n,"The difference varies."),reading=["We measured {{1,2}}."]*n)
    audit=dict(experiment="sign",evidence="Checked",calculations="Checked",language="English",issues=[])
    calls=double(monkeypatch,p,[reading(3),audit,reading(4),
        dict(evidence="Sources",calculations="Recomputed",language="Clear",issues=[issue()]),
        reading(4),assessment(True)])
    for stage in ("write","audit","revise","check","polish","review"):
        step(p,stage)
    assert all("figure_data" in s and prepared.name not in s and "RuntimeError" not in s for s in calls)
    assert "Change is B minus A, computed before rounding." in calls[-1]
    assert "95% nominal marginal coverage" in calls[-1]
    state=app.execute(p,"export")
    assert state["arithmetic"]["exhibits"]==dict(points=1,linked_cells=4)
    assert state["files"][script.name]==fingerprint(script)
    assert state["files"]["Fig1.png"]==fingerprint(p/"journal/Fig1.png")
    sources=save(root/"list.json",dict(sources=plan["config"]["data"]["sources"]))
    assert app.execute(p,"reproduce",path=sources)["reproduction"]["identical_recorded_code"]
    s1=json.loads((p/"journal/S1_File.json").read_text(encoding="utf8"))
    s1["measurements"][2]["rows"][0][1]="2"
    with pytest.raises(ValueError,match="Figure"):
        verifier.verify(s1)
    save(prepared,dict(data,inputs={}))
    with pytest.raises(ValueError,match="Different aggregate"):
        app.execute(p,"replay",path=path)
    script.write_text("changed",encoding="utf8")
    with pytest.raises(ValueError,match="reproduction file"):
        app.execute(p,"verify")


def test_all_stages_and_unchanged_blind_verdict(example,monkeypatch):
    p=local(example)
    audit=dict(experiment="sign",evidence="FIRST_PRIVATE_NOTE",calculations="Checked",language="English",issues=[issue()])
    verified=dict(evidence="ANOTHER_PRIVATE_NOTE",calculations="Recomputed",language="Grammar",issues=[issue()])
    answers=[narrative(2,"Earlier result."),audit,narrative(3,"Revised result."),verified,
             narrative(3,"Checked result."),narrative(5,"The original conclusion."),
             assessment(False),narrative(5,"The conclusion applies to this facility."),
             dict(status="resolved",changes="Boundary stated",remaining=[])]
    calls=double(monkeypatch,p,answers)
    for stage in ("write","audit","revise","check","polish"):
        step(p,stage)
    cfg=followup(example)
    original=app.execute(p,"verify",preview=True)
    assert app.execute(p,"plan-followup",path=cfg)["next_stage"]=="followup"
    with pytest.raises(ValueError):
        app.execute(p,"review",consent=original["token"])
    assert app.execute(p,"followup",path=cfg)["next_stage"]=="integrate"
    assert app.execute(p,"replay-followup",path=cfg)["next_stage"]=="integrate"
    draft=step(p,"integrate")
    assert draft["followup"] and "additional samples" in draft["article"]
    abstract=draft["article"].split("## Introduction")[0]
    assert "34 pairs" in abstract and "means for A and B" in abstract and "1 of 1" not in abstract
    assert draft["article"].count("Normal (pointwise)")==2
    assert "Bonferroni divisor was one" in draft["article"]
    assert "95% family coverage" not in draft["article"]
    packet=app.execute(p,"verify",preview=True)["preview"]
    assert all(s not in packet for s in ["FIRST_PRIVATE_NOTE","ANOTHER_PRIVATE_NOTE",
               "Earlier result.","Revised result.","Checked result.","Clarify the setting","verdict"])
    supplied=json.loads(packet.split("EVIDENCE JSON\n")[1])
    assert supplied["manuscript"]==draft["article"]
    assert [s["citation_number"] for s in supplied["sources"]]==[2,1]
    assert step(p,"review")["next_stage"]=="respond"
    step(p,"respond")
    final=step(p,"resolve")
    assert final["next_stage"] is None and not final["accepted_as_written"] and final["corrections_verified"]
    assert final["reviewed_hash"]==draft["article_hash"]!=final["article_hash"]
    assert len(calls)==9 and not answers
    out=app.execute(p,"export")
    assert out["review"]["verdict"]=="minor_revision" and len(out["author_checks"])==5
    assert not any(v in calls[-1] for v in ["Independent recommendation","FIRST_PRIVATE_NOTE"])
    assert out["arithmetic"]["followup"]["sources"]==1
    folder=p/"journal"
    assert "replay-followup" in (folder/"report.md").read_text(encoding="utf8")
    template=folder/"author.json"
    form=json.loads(template.read_text(encoding="utf8"))
    assert form["article_sha256"]==final["article_hash"] and form["ethics_statement"]==""
    with pytest.raises(ValueError,match="confirmations"):
        app.execute(p,"author",path=template)
    form["confirmed"]=dict.fromkeys(form["confirmed"],True)
    form["authors"]=[dict(name="Example Researcher",affiliations=["Test Lab & Institute, Test City"],
                          corresponding_email="test@example.org")]
    with pytest.raises(ValueError,match="ethics"):
        app.execute(p,"author",path=save(template,form))
    form.update(ethics_statement="Test statement for synthetic data.",code_availability="Synthetic code statement.",
                author_verification="We reviewed the synthetic materials.",
                cover=dict.fromkeys(form["cover"],"Example text for a test only."))
    body=app.execute(p,"author",path=save(template,form))["author_material"]
    assert r"Test Lab \& Institute" in body["paper"] and "Ethics statement" in body["paper"]
    assert "test@example.org" in body["cover"] and "withheld for internal assessment" not in body["paper"]
    assert "test@example.org" not in json.dumps(app.execute(p,"verify")) and len(calls)==9
    form["article_sha256"]="0"*64
    with pytest.raises(ValueError,match="current"):
        journal_author.prepare(final,[],True,form)
    supp=(folder/"S1_File.json").read_text(encoding="utf8")
    assert not any(t in supp for t in ["unseen-","private-","observations.csv","repeat.csv","FIRST_PRIVATE_NOTE"])
    assert app.execute(p,"verify")["exported"]
    with pytest.raises(ValueError,match="overwritten"):
        app.execute(p,"export")
    with pytest.raises(ValueError):
        app.execute(p,"review",consent=original["token"])
    (folder/"paper.md").write_text("Edited",encoding="utf8")
    with pytest.raises(ValueError,match="Edited file"):
        app.execute(p,"verify")


@pytest.mark.parametrize("design", ["paired","independent"])
def test_portable_measurements_without_an_author_project(example,monkeypatch,design):
    project,path,_=example
    cfg=json.loads(path.read_text(encoding="utf8"))
    cfg["config"]["design"]=design
    save(path,cfg)
    if design=="independent":
        for name in ("observations.csv","repeat.csv"):
            f=path.parent/name
            f.write_text(f.read_text(encoding="utf8").replace(",B,", "-other,B,"),encoding="utf8")
    local(example)
    audit=dict(experiment="weights",evidence="Test",calculations="Checked",language="English",issues=[])
    check={k:v for k,v in audit.items() if k!="experiment"}
    calls=double(monkeypatch,project,[narrative(2,"Draft."),audit,narrative(3,"Revised."),check,
                                      narrative(5,"In this setting."),assessment(True)])
    for stage in ("write","audit","revise","check"):
        step(project,stage)
    extra=followup(example)
    # File count and independent sample count are different quantities.
    repeat=path.parent/"repeat.csv"
    rows=repeat.read_text(encoding="utf8").splitlines(keepends=True)
    repeat.write_text("".join(rows[:35]),encoding="utf8")
    (path.parent/"rest.csv").write_text(rows[0]+"".join(rows[35:]),encoding="utf8")
    specification=json.loads(extra.read_text(encoding="utf8"))
    sources=specification["config"]["sources"]
    sources[0]["files"].append("rest.csv")
    save(extra,specification)
    app.execute(project,"plan-followup",path=extra)
    app.execute(project,"followup",path=extra)
    for stage in ("integrate","review"):
        step(project,stage)
    app.execute(project,"export")
    plan=save(path.parent/"files.json",dict(sources=cfg["config"]["data"]["sources"],
              followup=sources))
    state=app.execute(project,"reproduce",path=plan)
    assert state["reproduction"]==dict(study="measurements",primary_samples=1,additional_samples=1,
                                       files=3,identical_recorded_code=True,observations_matched=True)
    assert len(calls)==6 and "private-" not in json.dumps(state)
    s1=project/"journal"/"S1_File.json"
    data=json.loads(s1.read_text(encoding="utf8"))
    data["measurements"][1]["rows"][0][1]="425"
    with pytest.raises(ValueError,match="table values"):
        reproduce.reproduce(save(path.parent/"changed.json",data),plan)
    (path.parent/"repeat.csv").write_text("replacement",encoding="utf8")
    with pytest.raises(ValueError,match="additional inputs"):
        reproduce.reproduce(s1,plan)


def test_block_unfinished_and_no_duplicate_calls(example,monkeypatch):
    p=local(example)
    def broken(*args,**kwargs):
        raise ValueError("transport unavailable")
    monkeypatch.setattr(app.model,"request",broken)
    pending=app.execute(p,"verify",preview=True)
    with pytest.raises(ValueError,match="transport"):
        app.execute(p,"write",consent=pending["token"])
    state=app.execute(p,"verify",preview=True)
    assert state["next_stage"]=="write" and state["requests"]==1
    assert state["preview"]==pending["preview"] and state["token"]!=pending["token"]
    with pytest.raises(ValueError,match="attempt"):
        app.execute(p,"write",consent=pending["token"])
    calls=double(monkeypatch,p,[narrative(2,"A result.")])
    done=app.execute(p,"write",consent=state["token"])
    assert done["requests"]==2 and done["next_stage"]=="audit" and calls==[pending["preview"]]
    assert len(list((p/"journal").glob("write*.request.json")))==2
    with pytest.raises(ValueError):
        app.execute(p,"write",consent=state["token"])
    assert len(calls)==1


def test_reject_shared_ids_and_unsupported_numbers(example,monkeypatch):
    p=local(example)
    reg=checked(p/"journal/protocol.json")
    original=checked(p/"journal/observations.json")
    path=followup(example)
    cfg=json.loads(path.read_text(encoding="utf8"))["config"]
    repeat=path.parent/"repeat.csv"
    repeat.write_text(repeat.read_text(encoding="utf8").replace("unseen-","private-"),encoding="utf8")
    with pytest.raises(ValueError,match="identifier"):
        repetition.measure(cfg,reg,original,path.parent)
    article=narrative(3,"The calculated difference was 88.7654 seconds.")
    assert writing.numeric_issues(article,reg,{},{} )
    assert not writing.numeric_issues(article,reg,dict(result="Difference 88.7654"),{})
    audit=dict(experiment="weights",evidence="Example",calculations="Checked",language="English",issues=[])
    technical={k:v for k,v in audit.items() if k!="experiment"}
    calls=double(monkeypatch,p,[narrative(2,"Earlier version"),audit,narrative(3,"Second version"),
                                 technical,assessment(True)])
    for command in ("write","audit","revise","check"):
        step(p,command)
    bad=save(path.parent/"wrong.json",[dict(field="conclusion",before="Absent text",after="New text")])
    with pytest.raises(ValueError,match="once"):
        app.execute(p,"correct",path=bad)
    edits=save(path.parent/"edits.json",[dict(field="conclusion",before="Second version",after="Bounded effect")])
    state=app.execute(p,"correct",path=edits)
    assert "Bounded effect" in state["article"]
    assert step(p,"review")["accepted_as_written"]
    assert len(calls)==5
    assert app.execute(p,"export")["arithmetic"]["primary_arithmetic"]["sources"]==1


def test_author_typesetting_preserves_reviewed_counts_and_prose():
    counts="1 errors among 31 passes and 11 errors among 11 passes. At q = 1 + sqrt(0.001)."
    blocks=[("p",counts),("p","0 errors among 1 passes and 1 errors among 1 passes.")]
    paper=journal_author.typeset(blocks,["Test"])
    assert r"1 error among 31 passes and 11 errors among 11 passes. At $q=1+\sqrt{0.001}$." in paper
    assert "0 errors among 1 pass and 1 error among 1 pass." in paper
    assert blocks[0][1]==counts


def test_ordered_review_citations_keep_terminal_punctuation(example):
    p=local(example)
    reg,source,result=analysis.inspect(p,"verify")
    book=lit.bind(p/"journal",reg["sha256"])
    for w in book["works"]:
        w.update(authors="Same Author",title="Same title?")
    text="1. Same Author. Same title? Venue.\n2. Same Author. Same title? Venue."
    def numbers(order):
        packet,_=writing.request("review",reg,source,result,book,text,citation_order=order)
        return [s["citation_number"] for s in json.loads(packet.split("EVIDENCE JSON\n")[1])["sources"]]
    assert numbers(None)==[None,None]  # Replay of an older request.
    assert numbers(["R2","R1"])==[2,1]
    with pytest.raises(ValueError,match="reference order"):
        numbers(["R1","R1"])
    blocks=[("title","Title"),("short","Short"),("section","Abstract"),("p","Same content.")]
    compact=latex(blocks,compact_title=True)
    assert r"\vspace{25pt}" not in compact and "Same content." in compact
    assert r"\vspace{25pt}" in latex(blocks)


def test_presentation_escape_and_citation_checks():
    assert tex("See Table 6 and S1 File.")=="See Table~6 and S1~File."
    assert tex("1e-10 and F1")==r"$10^{-10}$ and $F_1$"
    assert r"\input{" not in tex(r"\input{private}")
    assert r"\include{" not in tex(r"https://example.org/\include{private}")
    assert r"\%" in tex("95%")
    source=latex([("title","Safe title"),("short","Headline"),("section","Introduction"),("p","A & B."),("reference","R. & C.")])
    assert source.index(r"\newgeometry")<source.rindex(r"\doublespacing")<source.index(r"\section*{Introduction}")
    assert r"\linenumbers" in source and r"A \& B." in source and "withheld" in source
    assert writing.input_issues(dict(plan=dict(kind="thresholds")),dict(methods=["We skipped the first 2 lines."]))
    assert not writing.input_issues(dict(plan=dict(kind="thresholds")),dict(methods=["We removed two columns."]))
    assert not lit.text.has_bibliography(["Paper","Discussion [1] a short citation [2] short [3] short."])
    refs=" ".join(f"[{n}] Authors. A documented comparison of instruments, 2001." for n in (1,2,3))
    assert lit.text.has_bibliography(["Paper",refs,"Figure notes"])
    with pytest.raises(ValueError,match="queries"):
        lit.search_plan(dict(queries=["name@domain.org"],topics={}))


def test_early_references_before_a_long_appendix():
    appendix=["Additional plots on individual examples."]*9
    items=" ".join(f"{name}, A. A technical study, Journal 1, 200{n}."
                   for n,name in enumerate(("Birch","Cherry","Oak")))
    assert lit.text.has_bibliography(["Abstract","Results","References "+items,*appendix])
    assert not lit.text.has_bibliography(["Abstract","See References for details.",items,*appendix])
    assert not lit.text.has_bibliography(["Abstract","References Birch, A. Test, 2020.",*appendix])


def test_oscillator_oracle_and_scale_witness():
    s=dict(masses=[1,2,3],springs=[.125,.5,2])
    assert osc.reference(s["masses"],s["springs"])[1]==pytest.approx(verifier.oscillator_reference(s),rel=1e-12)
    assert shape.shape_error([1.1,1.1,1.1],.001)==pytest.approx(0)
    assert shape.shape_error([.9,1.,1.1],.001)==pytest.approx(.1)
    cfg=dict(systems=[dict(masses=[1,1],springs=[.25]),s],windows=[["primary",.1,5],["challenge",.4,3]],
             seeds=[13],trials=3,sizes=[4,7],tolerance=.001)
    results=osc.measure(cfg)
    base=osc.analyze(cfg,results)
    s1=dict(config=cfg,observations=results,measurements=base["tables"])
    assert verifier.physics(s1)["pairs"]==4
    copy=deepcopy(s1)
    copy["measurements"][1]["rows"][0][2]="9"
    with pytest.raises(ValueError):
        verifier.physics(copy)
    equivalent=dict(masses=[2,1,3],springs=[.125,2,.5])
    with pytest.raises(ValueError,match="Hamiltonian"):
        shape.validate(dict(systems=[equivalent],seeds=[47],windows=[[.3,3]]),dict(plan=dict(config=cfg)),None,None)


def test_classifier_endpoint_proof_interior_and_feature_layout(tmp_path):
    observations=[(4,0),(3,1),(2,1),(2,0),(1,0),(.1,1)]
    pts=thresholds.sweep(observations)
    assert [s for s,_ in pts]==[3,2,1,None]
    limits=[.02,.8]
    for _,cell in pts:
        def keep(q,chosen=cell):
            return verifier.score(chosen,q)/max(verifier.score(other,q) for _,other in pts)
        assert float(min(keep(i/100) for i in range(2,81)))==pytest.approx(min(keep(q) for q in limits))
    d=dict(file="example.zip",member="data",header=True,separator=",",positive="yes",negative="no",
           skip=0,trailing=1,block=False,sentinel=None,counted=False)
    with ZipFile(tmp_path/"example.zip","w") as z:
        z.writestr("data","p,x,target,label\n1,2,2,yes\n2,1,-1,no\n")
    rows,n=transfer.dataset(tmp_path,d)
    assert n["features"]==2 and rows==[((1.,2.),1,None),((2.,1.),0,None)]
    d.update(counted=True,sentinel=-999,separator="space",file="signal.zip",trailing=0)
    with ZipFile(tmp_path/"signal.zip","w") as z:
        z.writestr("data","2 2\n-999 -999\n1 4\n-999 -999\n3 2\n")
    rows,n=transfer.dataset(tmp_path,d)
    assert n["removed"]==2 and [y for _,y,_ in rows]==[1,0]


def test_time_first_key_uses_same_id_and_strict_gap(tmp_path):
    start=datetime(2025,1,1)
    keys=sorted(("one","two"),key=lambda key:sha256(("person|"+key).encode()).digest())
    lines=["event_time,event_type,user_id,user_session"]
    for day in range(6):
        stamp=(start+timedelta(days=day)).strftime("%Y-%m-%d %H:%M:%S UTC")
        if day==0:
            lines.append(f"{stamp},view,person,{keys[1]}")
        if day==1:
            lines.append(f"{stamp},purchase,person,{keys[0]}")
            lines.append(f"{stamp},purchase,person,{keys[1]}")
        lines.append(f"{stamp},other,,")
    (tmp_path/"events.csv").write_text("\n".join(lines),encoding="utf8")
    sample=dict(name="Site",period="Original",files=["events.csv"])
    row=dict(boundaries=["2025-01-01","2025-01-02","2025-01-03"],days=[1,3],minutes=1440)
    result=entry.scan(tmp_path,sample,row,dict(threshold=1,view="view",outcome="purchase"))
    assert result["gaps"]==[0,1] and result["switched"]==1
    assert result["cells"]==[[1,1,1,1,1,0,2,3,2,2,1]]
    fingerprint=sha256((tmp_path/"events.csv").read_bytes()).hexdigest()
    source=dict(row,name="Site",period="Original",gaps=0,pairs=[[1,1,1,1,1,1]])
    s1=dict(observations=dict(samples=[source],cohorts=dict(threshold=1,view="view",outcome="purchase")),
            archives=[dict(source="Site",sha256=fingerprint)],
            followup=dict(settings=[dict(name="Site",period="Original",file_count=1)],inputs=[fingerprint],
                          observations=[result]))
    proof=raw_events.reproduce(s1,tmp_path,{fingerprint:"events.csv"})
    assert proof==dict(primary_samples=1,additional_samples=1)
    source["gaps"]=1
    with pytest.raises(ValueError,match="paired table differs"):
        raw_events.reproduce(s1,tmp_path,{fingerprint:"events.csv"})


def test_only_listed_archives_and_no_duplicate_contents(tmp_path):
    for name in ("one.zip","two.zip"):
        (tmp_path/name).write_bytes(b"fixture")
    with pytest.raises(ValueError,match="Repeated"):
        reproduce.archives(tmp_path,dict(files=["one.zip","two.zip"]))
    with pytest.raises(ValueError,match="sibling"):
        reproduce.archives(tmp_path,dict(files=["../other.zip"]))
    assert len(reproduce.archives(tmp_path,dict(files=["one.zip"])))==1


def test_column_selection_never_sees_held_out_values_and_treats_ties_uniformly():
    single,pooled,counts=selection.policies([(1,0,1),(0,1,1)])
    assert single==[.25,.25,1] and pooled==[0,0,1]
    assert not counts["stable"] and counts["tied_single"]==counts["tied_pool"]==1
    changed_a,changed_b,_=selection.policies([(0,0,1),(1,1,1)])
    assert changed_a[0]==.75 and changed_b[0]==1
    assert counts["single_deficit"]+counts["single_edge"]==counts["oracle"]-selection.average(single)
    assert counts["pool_deficit"]+counts["pool_edge"]==counts["oracle"]-selection.average(pooled)


def test_intervals_have_separate_divisors_and_preserve_reviewed_tables():
    a=dict(rows=[1,2],note="Initial")
    b=dict(rows=[1],note="Other")
    raw=dict(methods=["Methods","Recorded"],tables=[a,{},b,{}],followup={"settings":{}})
    fixed=app.details.describe_intervals(raw)
    assert "adjusted across 2 sources" in fixed["tables"][0]["note"]
    assert "Normal (pointwise)" in fixed["tables"][2]["note"]
    assert "no simultaneous coverage" in fixed["methods"][1]
    assert a["note"]=="Initial" and b["note"]=="Other" and raw["methods"][1]=="Recorded"


def test_preserve_numbers_in_a_processing_note():
    content=narrative(2,"Recheck.")
    table=dict(title="Input definitions",rows=[["Controls","A","Rule 2 excludes ties."]])
    record=dict(original=app.digest(content),
                edits=[dict(field="processing",before="Rule 2 excludes ties.",after="Rule 2 includes ties.")])
    assert app.edit(content,record,[table])==content
    assert table["rows"][0][-1]=="Rule 2 excludes ties."
    record["edits"][0]["after"]="Rule 9 includes ties."
    with pytest.raises(ValueError,match="numbers"):
        app.edit(content,record,[table],apply=True)
    record["edits"][0]["after"]="Rule 2 includes ties."
    app.edit(content,record,[table],apply=True)
    assert table["rows"][0][-1]=="Rule 2 includes ties."
    table["rows"][0][1]="Source https://example.org/file digest "+"a"*64
    record["edits"]=[dict(field="fields",before="Source",after="Data source")]
    app.edit(content,record,[table],apply=True)
    assert table["rows"][0][1].startswith("Data source ")
    for before,after in [("example.org","example.com"),("a"*64,"b"*64)]:
        record["edits"]=[dict(field="fields",before=before,after=after)]
        with pytest.raises(ValueError,match="digests"):
            app.edit(content,record,[table],apply=True)


@pytest.fixture
def score_files(tmp_path):
    plan=save(tmp_path/"selection.json",dict(scores=[dict(label=k,published=k,file=k+".csv") for k in "AB"],
                                           membership="more.csv",fixed="A",omit="0"))
    (tmp_path/"A.csv").write_text("Unit,0,1,2\ns,1,0,1\nt,0,0,1\nu,1,1,1\nv,1,0,0\n",encoding="utf8")
    alt="Unit,0,1,2\nv,0,1,1\nu,0,0,0\nt,0,1,1\ns,0,1,1\n"
    (tmp_path/"B.csv").write_text(alt,encoding="utf8")
    membership=tmp_path/"more.csv"
    membership.write_text("Unit,A,B\nu,1,0\nv,0.333333,0.666667\n",encoding="utf8")
    return plan,membership,alt


def test_score_replay_keeps_the_original_method_and_requires_matching_results(tmp_path,score_files,monkeypatch):
    matrix=score_files[0]
    for panel in ("original","additional"):
        selection.run(matrix,panel,tmp_path/(panel+".csv"))
    cfg=dict(design="paired",data=dict(unit="task",group="policy",groups=["Single","Pooled"],value="accuracy",
             measure="percentage points",references=[],sources=[dict(label="First",files=["original.csv"])]))
    original=dict(kind="measurements",config=cfg)
    primary=save(tmp_path/"original.json",original)
    reg=dict(plan=original,files=analysis.adapter("measurements").validate(cfg,tmp_path))
    path=save(tmp_path/"new.json",dict(kind="measurements",hypothesis="Accuracy increases on average.",
         criterion="We require a positive difference.",limits="Only the selected tasks.",
         config=dict(original=str(primary),selection=matrix.name,direction="increase",
                     sources=[dict(label="Other",files=["additional.csv"])])))
    def step(name):
        return app.followup.prepare(tmp_path,reg,dict(sha256="original"),"Primary.",name,path)[0]
    frozen=step("plan-followup")["selection_code_sha256"]
    settings=repetition.settings
    def changed(cfg):
        return dict(settings(cfg),selection_code_sha256="a"*64)
    with monkeypatch.context() as patch:
        patch.setattr(repetition,"settings",changed)
        with pytest.raises(ValueError,match="before measurement"):
            step("followup")
    step("followup")
    monkeypatch.setattr(repetition,"settings",changed)
    assert not step("verify")["current_code"]
    with pytest.raises(ValueError,match="replay-followup"):
        step("integrate")
    measure=repetition.measure
    def different(*args):
        raw=measure(*args)
        raw["selection"]["original"]["counts"]["wins"]+=1
        return raw
    with monkeypatch.context() as patch:
        patch.setattr(repetition,"measure",different)
        with pytest.raises(ValueError,match="measurements changed"):
            step("replay-followup")
    assert not (tmp_path/"followup-replay.json").exists()
    assert step("replay-followup")["current_code"]
    assert step("verify")["selection_code_sha256"]==frozen
    assert step("integrate")["current_code"]


def test_scores_match_rows_and_columns_before_selecting_alternatives(tmp_path,score_files):
    plan,membership,alt=score_files
    reports={}
    for panel,units in (("original",{"s","t"}),("additional",{"u","v"})):
        out=tmp_path/(panel+".csv")
        report=selection.run(plan,panel,out)
        reports[panel]=report
        assert report["units"]==2 and report["repeats"]==3
        lines=out.read_text(encoding="utf8").splitlines()[1:]
        assert len(lines)==12 and {line.split(",")[0] for line in lines}==units
        assert selection.run(plan,panel,out,verify=True)==report
        with pytest.raises(FileExistsError):
            selection.run(plan,panel,out)
        out.write_text("wrong",encoding="utf8")
        with pytest.raises(ValueError,match="does not match"):
            selection.run(plan,panel,out,verify=True)
    def moments(panel):
        return [dict(sizes=[2,2],means=[reports[panel]["means"][key] for key in ("single","pooled")])]
    extra=dict(observations=moments("additional"))
    s1=dict(moments=moments("original"),measurements=[selection.loss_table(reports),{},{}],
            support=[selection.controls(reports)])
    assert verifier.selection_losses(s1,extra)==4
    s1["measurements"][0]["rows"][2][-1]="99"
    with pytest.raises(ValueError,match="deficit"):
        verifier.selection_losses(s1,extra)
    membership.write_text("Unit,A,B\nu,0,1\nv,0.333333,0.666667\n",encoding="utf8")
    with pytest.raises(ValueError,match="row mean"):
        selection.run(plan,"original",tmp_path/"other.csv")
    (tmp_path/"B.csv").write_text(alt.replace("0,1,2","1,0,2"),encoding="utf8")
    with pytest.raises(ValueError,match="Match every task"):
        selection.run(plan,"original",tmp_path/"other.csv")


def test_replay_proof_bound_to_original(example,monkeypatch):
    p=local(example)
    monkeypatch.setattr(analysis,"code",lambda kind:dict(updated="new"))
    status=app.execute(p,"verify")
    assert not status["current_code"]
    with pytest.raises(ValueError,match="code"):
        app.execute(p,"write",consent=status["token"])
    assert app.execute(p,"replay",path=example[1])["current_code"]
    assert app.execute(p,"verify")["current_code"]
    monkeypatch.setattr(analysis,"code",lambda kind:dict(updated="yet another"))
    assert not app.execute(p,"verify")["current_code"]


def test_inline_requirements_preserve_original_and_reject_conflicts():
    summary="The calculation is supported. required — ① Identify the units. ② Report the interval. ③ Clarify Table 5."
    original=dict(verdict="minor_revision",assessment=summary,required=[])
    assert [r["problem"] for r in response.issues(original)]==[
        "Identify the units.","Report the interval.","Clarify Table 5."]
    assert not original["required"] and original["assessment"]==summary
    for text in ("① Missing label.", "Not required — ① Example.", "Required — ② First.",
                 "required: ① A ③ B", "required — ① A ① B", "required — ① A. 2) B.",
                 "required — ① A. required — ① B.", "required — ① A.\nOther notes."):
        assert not response.issues(dict(original,assessment=text))
    embedded='{"required":[{"location":"A","problem":"B","change":"C"}]}'
    assert not response.issues(dict(original,evidence=embedded))
    assert not response.issues(dict(original,verdict="accept"))


def test_numbered_requirements_preserve_the_source_and_block_inconsistent_verdicts(example,monkeypatch):
    original=assessment(False)
    original.update(assessment="Summary.\n\nrequired\n1. Correct the units.\n2. Identify the file.",required=[])
    extracted=response.issues(original)
    assert [row["problem"] for row in extracted]==["Correct the units.","Identify the file."]
    assert not original["required"]
    for text in ("Summary only","1. Issue", "required\n2. Missing item", "required\n1. First\n3. Third"):
        assert not response.issues(dict(original,assessment=text))
    p=local(example)
    audit=dict(experiment="sign",evidence="Example",calculations="Checked",language="English",issues=[])
    double(monkeypatch,p,[narrative(2,"First"),audit,narrative(3,"Second"),
                          {k:v for k,v in audit.items() if k!="experiment"},dict(original,assessment="Missing")])
    for stage in ("write","audit","revise","check"):
        step(p,stage)
    final=step(p,"review")
    assert final["next_stage"]=="inconsistent" and final["errors"] and not final["accepted_as_written"]
    with pytest.raises(ValueError,match="assessment"):
        app.execute(p,"export")


def test_archive_mapping_is_local_and_authenticated_by_content(tmp_path):
    src=tmp_path/"local-only.bin"
    src.write_bytes(b"public measurement input")
    spec=dict(file=src.name,source="Collection",url="https://example.org/public.zip",
              sha256=sha256(src.read_bytes()).hexdigest())
    plan=dict(directory=str(tmp_path),archives=[spec])
    public=response.archives(plan)
    assert public[0]["filename"]=="public.zip" and "local-only" not in str(public) and str(tmp_path) not in str(public)
    with pytest.raises(ValueError,match="URL"):
        response.archives(dict(plan,archives=[dict(spec,url=spec["url"]+"?token=private")]))
    src.write_bytes(b"modified")
    with pytest.raises(ValueError,match="changed"):
        response.archives(plan)


def test_crossing_checks_both_key_assignments():
    sample=dict(name="Site",cells=[[0,4,4,1,1,0,4,4,1,1,2],[1,0,0,0,0,1,1,4,1,1,1]])
    t=response.crossings([sample])
    assert t["rows"][5][-3:]==["0","1","1"]
    s1=dict(followup=dict(observations=[sample]),support=[t])
    assert verifier.validate_crossings(s1)==8
    t["rows"][5][-1]="0"
    with pytest.raises(ValueError,match="counts"):
        verifier.validate_crossings(s1)


def test_alternative_rank_check_catches_a_dominated_choice():
    groups=([4.,3.,1.],[6.,6.,5.])
    pts=frontier.candidates(groups)
    assert pts[0]==(6.,(2,0,3,3)) and pts[1]==(5.,(3,0,3,3))
    def selection(i):
        cut,c=pts[i]
        return cut,c,c
    ok=selection(1)
    assert frontier.verify_selected(pts,groups,[ok,ok],[.1,.5])==len(pts)
    with pytest.raises(ValueError,match="strictly"):
        frontier.verify_selected(pts,groups,[selection(-1),ok],[.1,.5])
    with pytest.raises(ValueError,match="optimum"):
        frontier.verify_selected(pts,groups,[ok,ok],[.1,.5],[pts[0][1],pts[1][1]])

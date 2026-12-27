"""Offline tests for research revisions. All records and model replies are synthetic."""
from copy import deepcopy
from datetime import datetime, timedelta
from itertools import product
import json
import math
from pathlib import Path
from random import Random
import sys

import pytest
import test_journal as original

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import journal_choice as costs
import journal_compare as compare
import journal_coupled as coupled
import journal_fragility as fragile
import journal_gaps as gaps
import journal_modes as modes
import journal_package as package
import journal_portable as portable
import journal_regret as regret
import journal_revision as revision
import journal_round as rounds
import journal_thresholds as thresholds
import journal_variants as variants
from journal_values import table

example=original.example


def test_equal_coverage_within_groups_and_removing_a_unit():
    rows=[dict(block=x,ref=a,baseline=b) for x,a,b in [
        ("a",.1,.4),("a",.3,.2),("b",.8,.01),("b",.7,.01),("b",.2,.9)]]
    methods=["ref","baseline"]
    assert compare.matched(rows,"ref",methods,.2)=={"ref":{0,4},"baseline":{2,3}}
    assert compare.matched(rows,"ref",methods,.2,strata="block")["baseline"]=={1,2}
    assert compare.omitted(rows,"block",len)=={"a":3,"b":2}
    assert compare.balanced(rows,["block"],lambda x:x["ref"])==pytest.approx((.2+1.7/3)/2)


def test_exact_repulsion_scales_and_symmetry_is_checked():
    cfg=dict(a=[1],couplings=[.5],masses=[2],windows=[[.3,3]],sizes=[2,4],seeds=[81],
             trials=4,tolerances=[.01])
    e,r=modes.exact(1,.5,2)
    e2,r2=modes.exact(.25,.5,2)
    assert e==pytest.approx(5+1.5*math.sqrt(2))
    assert r[1]**2-r[0]**2/4==pytest.approx(1.5/math.sqrt(2))
    assert e2==pytest.approx(e/4)
    assert r2==pytest.approx([2*d for d in r])
    assert rounds.screen(dict(kind="oscillators",config=cfg),dict(protocol=dict(kind="oscillators")))==[]
    rows=coupled.collect(cfg,None,{})["rows"]
    _,panels=modes.coupled(cfg,rows)
    assert panels[0][0]["shape"]<=panels[0][0]["error"]
    rows[0][-1][3]*=1.1
    with pytest.raises(ValueError,match="symmetry"):
        modes.coupled(cfg,rows)


def test_regret_hull_compared_to_all_thresholds_and_dense_prior_grid():
    rng=Random(81)
    inside=False
    limits=(.02,.84)
    for _ in range(36):
        points=thresholds.sweep([(rng.randrange(18),i%2) for i in range(26)])
        hull=regret.envelope(points)
        all_cells=[c for _,c in points]
        qs=[limits[0]+i*(limits[1]-limits[0])/800 for i in range(801)]
        best=[max(thresholds.f1(c,q) for c in all_cells) for q in qs]
        for cell in [*all_cells,(0,0,13,13)]:
            loss,x,oracle=regret.continuous(cell,hull,limits)
            assert loss==pytest.approx(regret.continuous(cell,all_cells,limits)[0],abs=1e-12)
            q=1/(1+x)
            assert loss==pytest.approx(thresholds.f1(oracle,q)-thresholds.f1(cell,q))
            grid=[v-thresholds.f1(cell,q) for v,q in zip(best,qs,strict=True)]
            assert loss+1e-12>=max(grid)
            inside |= loss>max(grid[0],grid[-1])+1e-4
        cutoff=regret.decide(points,limits)[-1]
        chosen=dict(points)[cutoff]
        assert regret.continuous(chosen,hull,limits)[0]==pytest.approx(
            min(regret.continuous(c,all_cells,limits)[0] for c in all_cells))
    assert inside


def test_training_only_selection_and_standardized_copy_exclusion():
    pytest.importorskip("scipy")
    import numpy as np
    import journal_budget as budget
    seen=set()
    budget.unique((3,[(b"1,2,3",b"a")]),seen)
    assert not budget.unique((3,[(b"12,14,16",b"b")]),seen)
    cfg=dict(splits=11,seed=81,validation_fraction=.25,samples=81,policies=["NN1","NN5","Centroid"],
             fixed="NN1")
    train=[(np.array([0.,i%2,i]),str(i%2)) for i in range(12)]
    answers=[budget.evaluate("task",train,[(train[0][0],str(y))],cfg) for y in (0,1)]
    a,b=answers
    assert a["scores"]==b["scores"] and a["outer"]!=b["outer"]
    assert all(x[0]+y[0]==pytest.approx(100) for x,y in zip(a["curve"],b["curve"],strict=True))
    costs.check_rows([a],cfg,exhaustive=True)
    a["curve"][-1][0]+=1
    with pytest.raises(ValueError):
        costs.check_rows([a],cfg,exhaustive=True)


def test_exact_budget_ties_and_nested_sampling():
    np=pytest.importorskip("numpy")
    from journal_curve import curve
    raw=[[1,2,1,0,2,1,2,1,2]]*2
    r=curve(raw,2,np.random.default_rng(11),70,([1,3],4))
    assert [x[0] for x in r["curve"]]==pytest.approx([50]*8)
    assert r["curve"][3][1:]==[70,0]
    assert r["curve"][2][1:]==[math.comb(9,3),0]
    assert r["omit"]==[[75.,75.],[25.,25.]]
    with pytest.raises(ValueError):
        curve(raw,2**63,np.random.default_rng(11),50)


def test_gap_cutoffs_include_ties_at_purchase_and_at_gap():
    item=gaps.History(0,b"k",b"r",[7])
    for when,event in ((0,1),(2,2),(2,1),(9,1)):
        item.record(when,event,[7],3)
    _,values=item.signature(5,[9,10],[2,3])
    assert values[0]==((4,4),(4,4))
    assert values[1]==((1,4),(1,1))


def joint():
    # Identical horizons are allowed. A non-buyer and a buyer stay in both strata.
    rows=[[*([g,*([state]*4)]*2),3] for g,state in product(range(2),range(4))]
    return rows+[[1,1,4,1,1,0,1,4,1,1,2],[0,4,4,4,4,0,1,4,1,4,1]]


def test_paired_removal_recomputed_on_every_unit_and_with_empty_groups():
    rows=joint()
    summary=fragile.scenario(rows,False)
    for j in (0,1):
        result=variants.components(rows,summary,j)
        assert result["exposure"]+result["outcome"]==pytest.approx(result["change"])
    brute=[]
    for i,row in enumerate(rows):
        v=deepcopy(rows)
        v[i][-1]-=1
        values=[x["point"] for x in fragile.scenario([x for x in v if x[-1]],False)["estimates"]]
        brute.extend([values]*row[-1])
    for k,est in enumerate(summary["estimates"]):
        assert est["lo"]==pytest.approx(min(x[k] for x in brute))
        assert est["hi"]==pytest.approx(max(x[k] for x in brute))
        assert est["change"]==sum(compare.direction(est["point"])*compare.direction(x[k])<=0 for x in brute)
    sparse=[[g,*([v]*4),1] for g,v in product(range(2),(0,3))]
    item=fragile.scenario(sparse,True)["estimates"][0]
    assert item["missing"]==4 and not item["stable"]
    with pytest.raises(ValueError):
        fragile.scenario(rows+rows,False)


def test_disjoint_panel_requires_every_removed_unit():
    cells=[[g,*([s]*4),3] for g,s in product(range(2),(0,3))]
    full=dict(name="site",units=12,visitors=15,excluded_before=1,excluded_after=2,pooled=True,
              days=[5,9],boundaries=["a","b","c"],
              scenarios=[dict(threshold=8,gap=7,cells=cells,affected=[2])])
    filtered=deepcopy(full)
    filtered.update(units=11,visitors=14)
    filtered["scenarios"][0]["cells"][0][-1]-=1
    t,message=fragile.exclusion(full,filtered,1)
    assert t["rows"][0][6]=="0" and "11 eligible" in message
    filtered["scenarios"][0]["cells"][0][-1]+=1
    with pytest.raises(ValueError,match="not a subset"):
        fragile.exclusion(full,filtered,1)


def test_rank_enumeration_with_a_tie_an_excluded_id_and_a_missing_key(tmp_path):
    start=datetime(2019,1,1)
    file=tmp_path/"stream.csv"
    data="event_time,event_type,user_id,user_session\n"
    for d,uid,key in [(-1,"past",""),(0,"past","d"),(0,"first","b"),(0,"first","a"),
                      (0,"missing",""),(1,"earlier","f"),(3,"earlier","g"),(4,"x","f"),
                      (5,"x","f"),(6,"x","f"),(7,"x","f"),(8,"x","f")]:
        data+=f"{start+timedelta(days=d)} UTC,view,{uid},{key}\n"
    file.write_text(data,encoding="utf8")
    panel=dict(name="site",period="Holdout",files=[file.name])
    base=dict(name="site",days=[1,3],boundaries=["2019-01-01","2019-01-03","2019-01-05"])
    cohort=dict(threshold=1,view="view",outcome="buy")
    paths={file.name:file}
    settings=dict(thresholds=[1],gaps=[2])
    with pytest.raises(ValueError,match="Incomplete event follow-up"):
        gaps.keyed(paths,panel,base,cohort,settings)
    data=data.replace("2019-01-04","2019-01-03 00:00:00 UTC,view,earlier,f\n2019-01-04")
    file.write_text(data,encoding="utf8")
    earlier=gaps.keyed(paths,panel,base,cohort,settings)
    row=variants.screen_panel(panel,earlier,cohort,paths,2,4)
    assert [row[k] for k in ("present","invalid","excluded","multiple","ties")]==[4,1,1,2,1]
    assert "past" not in json.dumps(row) and len(row["variants"])==4


def test_content_is_bound_to_paths_removed_from_the_numerical_evidence():
    doc=dict(format="Think Tank revision S1",inputs_sha256={"set.csv":"aa"})
    doc["content_sha256"]=portable.content_hash(doc)
    assert portable.content_hash(json.loads(json.dumps(doc)))==doc["content_sha256"]
    doc["inputs_sha256"]["set.csv"]="bb"
    with pytest.raises(ValueError,match="Changed supplement"):
        portable.check(doc)


def test_new_design_preserves_human_safeguards_and_fails_before_consuming_data():
    cfg=dict(thresholds=[3],gaps=[2],minimum=10,external=dict(days=[7,15],scale=1,
             columns=["time","id","kind"],file="other",boundaries=["a","b","c"]),
             panels=[dict(name="site",period="first")])
    old=dict(protocol=dict(kind="linkage"),observations=dict(matches=0,cohorts=dict(threshold=3),
             samples=[dict(name="site",period="first",minutes=2880)]),
             followup=dict(observations=cfg["panels"]))
    plan=dict(kind="linkage",config=cfg,human_data=False)
    with pytest.raises(ValueError,match="human data"):
        rounds.screen(plan,old)
    plan["human_data"]=True
    assert rounds.screen(plan,old)==["other"]
    cfg["gaps"]=[3]
    with pytest.raises(ValueError,match="gap"):
        rounds.screen(plan,old)


@pytest.mark.parametrize("late_appendix",[False,True])
def test_revision_consent_corrections_independence_and_version_lock(example,monkeypatch,late_appendix):
    p=original.local(example)
    folder=p/"journal"
    reg=original.checked(folder/"protocol.json")
    reg["plan"].update(prior_knowledge="Earlier comparisons were known.",comparison="Paired effects",
                       ethics="Synthetic public material only.")
    book=original.checked(folder/"evidence.json")
    source=dict(python="3.15",sha256="local",observations=dict(hidden="personal-row-id"))
    result=dict(revision=True,diagnostic="selection",abstract="The signal changed.",methods=["Test conditions."],
                tables=[table("Observed effects",["Mean"],[[2]],"Recorded figures.")],
                results=["The value was measured."],supplement=[table("Details",["N"],[[7]],"Initial note.")],
                checks=["Signal checked"])
    a,b=original.narrative(1,"Preliminary."),original.narrative(1,"Follow-up.")
    fix=original.assessment(False)
    fix["assessment"]="Private assessment"
    answers=[a,fix,b,fix,fix,*([fix] if late_appendix else []),original.assessment(True)]
    calls=original.double(monkeypatch,p,answers)
    def act(command="verify",token=None,path=None):
        state={}
        revision.advance(folder,reg,source,result,book,state,command,path,token,True)
        return state
    def request(name):
        current=act()
        assert current["next_stage"]==name and not current["errors"]
        return act(name,current["token"])
    with pytest.raises(ValueError,match="exact new input"):
        act("redraft","bogus")
    assert not calls
    request("redraft")
    request("scrutinize")
    request("amend")
    reviewed=request("referee")
    assert reviewed["editable"] and reviewed["reviewed_hash"]==reviewed["article_hash"]
    assert not reviewed["accepted_as_written"]
    with pytest.raises(ValueError):
        act("rereview",reviewed["token"])
    def correct(edits):
        return act("correct",path=original.save(p/"change.json",edits))
    with pytest.raises(ValueError,match="Only explanatory"):
        correct([dict(field="fixed_tables",before="2",after="100")])
    state=correct([dict(field="fixed_methods",before="Test conditions.",after="Controlled conditions."),
                   dict(field="fixed_history",before="Earlier comparisons were known.",after="We reused the same dates.")])
    assert reg["plan"]["prior_knowledge"]=="Earlier comparisons were known."
    assert "We reused the same dates." in state["article"] and reg["plan"]["test"] in state["article"]
    assert state["reviewed_hash"]!=state["article_hash"] and not state["accepted_as_written"]
    request("rereview")
    source["inputs"]={"measured.csv":"a"*64}
    changes=[
        dict(field="fixed_support_notes",before="Initial note.",after="Estimated figures."),
        dict(field="conclusion",before="Follow-up.",after="Limited to our sample.")]
    state=correct(changes if late_appendix else dict(appendix=["Order by date."],edits=changes))
    assert state["next_stage"]=="postcheck" and "Estimated figures." in state["preview"]
    final=request("postcheck")
    if late_appendix:
        assert final["needs_new_evidence"] and final["editable"] and not final.get("token")
        changes=[dict(field="fixed_support_notes",before="Estimated figures.",after="See the reconstruction appendix.")]
        with pytest.raises(ValueError,match="new numerical"):
            correct(changes)
        state=correct(dict(appendix=["Order by date."],edits=changes))
        assert not state["accepted_as_written"] and state["article_hash"]!=final["article_hash"]
        final=request("evidence-review")
    assert "Order by date." in state["article"] and "measured.csv" in state["preview"]
    assert not final["editable"] and final["accepted_as_written"] and final["requests"]==6+late_appendix
    assert [x["required"] for x in final["assessments"]]==[1]*(3+late_appendix)+[0]
    assert all("personal-row-id" not in t and "Private assessment" not in t for t in calls)
    for i in (1,*range(3,len(calls))):
        public=json.loads(calls[i].split("\n\nEVIDENCE JSON\n")[1])
        assert set(public)=={"manuscript","question","sources","datasets","supporting_tables"}
        assert "Clarify the setting" not in calls[i]
        assert [x["citation_number"] for x in public["sources"]]==[2,1]
    assert "Clarify the setting" in calls[2] and "Limited to our sample." in calls[-1]
    with pytest.raises(ValueError):
        correct([dict(field="conclusion",before="Limited",after="Unlimited")])
    with pytest.raises(ValueError,match="full assessment"):
        package.bundle(folder,{},dict(next_stage=None,article_hash="new",reviewed_hash="old"),
                       reg,source,result,[],book,[],[fix],True)
    (folder/"referee.request.json").unlink()
    with pytest.raises(ValueError):
        act()


def test_additional_evidence_is_finite_and_never_an_unmodified_retry():
    result=dict(additional=dict(grid=[{}],settings=dict(analysis="paired")))
    plan=dict(kind="linkage")
    assert revision.available_checks(plan,result)==["appendix","tolerances","rate_counts","agreement"]
    result["appendix"]={"steps":["Method."]}
    result["additional"]["settings"]["tolerances"]=[.01]
    assert revision.available_checks(plan,result)==["rate_counts","agreement"]
    result["additional"]["settings"]["rate_counts"]=True
    result["additional"]["settings"]["agreement"]=True
    assert not revision.available_checks(plan,result)


def test_deterministic_package_contains_no_model_or_account_helpers():
    from io import BytesIO
    from zipfile import ZipFile
    for kind in portable.REPORTS:
        doc=dict(protocol=dict(kind=kind),reconstruction=["Verify this file."])
        if kind=="linkage":
            doc.update(additional={"variants":[]})
        data=package.code(doc)
        assert package.code(doc)==data
        with ZipFile(BytesIO(data)) as z:
            assert {"__main__.py","LICENSE","README.txt","journal_verify.py"}<=set(z.namelist())
            assert not {"_scholar_model.py","journal_revision.py","journal_sources.py"}&set(z.namelist())
            if kind=="linkage":
                assert "journal_variants.py" in z.namelist()


def test_interrupted_request_requires_a_fresh_confirmation_and_counts_attempts(example,monkeypatch):
    p=original.local(example)
    folder=p/"journal"
    reg=original.checked(folder/"protocol.json")
    reg["plan"].update(prior_knowledge="An earlier result was known.",comparison="Two conditions",
                       ethics="Synthetic test inputs")
    book=original.checked(folder/"evidence.json")
    src=dict(python="3.15",sha256="private")
    result=dict(revision=True,diagnostic="example",abstract="Measured.",methods=["Methods."],
                tables=[table("Result",["Mean"],[[2]],"Fixed.")],
                results=["A positive value."],supplement=[],checks=[])
    prompts=[]
    def fake(prompt,*a,**kwargs):
        prompts.append(prompt)
        if len(prompts)==1:
            raise ValueError("timeout")
        return original.narrative(1,"Independent.")
    monkeypatch.setattr(revision.model,"request",fake)
    def run(key=None):
        state={}
        revision.advance(folder,reg,src,result,book,state,"verify" if not key else "redraft",None,key,True)
        return state
    first=run()
    with pytest.raises(ValueError,match="timeout"):
        run(first["token"])
    after=run()
    assert after["requests"]==1 and first["preview"]==after["preview"] and first["token"]!=after["token"]
    with pytest.raises(ValueError,match="exact"):
        run(first["token"])
    assert len(prompts)==1
    done=run(after["token"])
    assert done["requests"]==2 and done["next_stage"]=="scrutinize" and run()["requests"]==2
    assert len(prompts)==2 and prompts[0]==prompts[1]
    assert len(list(folder.glob("redraft*.request.json")))==2
    with pytest.raises(ValueError):
        run(after["token"])


def test_typeset_revision_math_preserves_archived_tex_and_escapes_prose():
    from journal_export import latex
    blocks=[("p",r"5% sqrt(Y + X/4), sqrt(D)(U + V x) = sqrt(V)(A + D x). \input{ignored}")]
    current=latex(blocks,revision=True)
    assert "sqrt(Y + X/4)" in latex(blocks)
    assert r"$\sqrt{Y+X/4}$" in current and r"5\%" in current and r"\input{ignored}" not in current
    assert r"\sqrt{D}(U+Vx)=\sqrt{V}(A+Dx)" in current


def test_future_reporting_uses_the_actual_default_cost_and_expected_losses():
    report=dict(methods=[],abstract="Results.")
    plan=dict(kind="measurements",config=dict(policies=["A","B"],fixed="B",splits=10))
    obs=dict(rows=[dict(panel=2,curve=[[x]],fixed=80) for x in (79,80,84)])
    revision.reporting(plan,obs,report)
    assert "18 logical" in report["abstract"] and "1.0000" in report["abstract"]
    assert "1 of 3" in report["abstract"] and "S3 Inputs" in report["package_note"]
    assert "simulation error" in report["methods"][0]
    result=dict(methods=["The other two exact pair lengths both equal sqrt(Y + X/4) by isotropy."])
    revision.reporting(dict(kind="oscillators",config={}),{},result)
    assert "even in x" in result["methods"][0] and "isotropy" not in result["methods"][0]


def test_input_guide_contains_settings_without_private_aggregates():
    doc=dict(protocol=dict(kind="linkage",data="Example public archive",config=dict(
             panels=[dict(name="demo",period="initial",files=["a.gz"])],external=dict(
                 file="events.zip",name="external",member="events.csv"))),
             baseline=dict(config={},observations=dict(cohorts=dict(view="view",outcome="buy",threshold=20),
                 samples=[dict(name="demo",period="initial",boundaries=["a","b","c"],days=[9,22],
                               minutes=4320,pairs=["private-cell"])]),
                 archives=[dict(filename="x.gz",source="demo",sha256="abc",url="https://example.org")]),
             python="3.15",article_sha256="paper",inputs_sha256={"a.gz":"abc","events.zip":"xyz"},
             observations={"person":"private-code"},additional={"variants":[{"variants":["private-rows"]}]})
    guide=package.inputs_only(doc)
    assert guide["archive_roles"]["a.gz"]["provided_name"]=="x.gz"
    assert guide["keys"]["threshold"]==20 and "private-" not in json.dumps(guide)

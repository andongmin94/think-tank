"""Independent, local checks of paired analyses, measurement links and blind assessments."""
from copy import deepcopy
from hashlib import sha256
from itertools import combinations, product
from math import lcm
from pathlib import Path
import json
import sys

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import journal_challenge as challenge
import journal_claims as claims
from journal_coupled_errors import scale
from journal_figures import ticks
import journal_opportunity as events
from journal_package import requirements
import journal_response as response
from journal_round import reuse_scope
import journal_robustness as robust
from journal_values import table
from journal_writing import numeric_issues


def test_environment_guide_keeps_identical_bytes_after_sorted_serialization():
    versions={"numpy":"1","scipy":"2","scikit-learn":"3","threadpoolctl":"4"}
    loaded=json.loads(json.dumps(versions,sort_keys=True))
    assert requirements(loaded)==requirements(versions)=="numpy==1 scipy==2 scikit-learn==3 threadpoolctl==4"


def test_reconstruction_uses_only_public_names_and_verified_digests():
    from journal_writing import reconstruction
    code=sha256(b"record").hexdigest()
    item=reconstruction({"public.csv":code},["Sort by date."])
    assert "".join(item["files"][0].split()[1:])==code
    for name in ("../private.csv","folder/file.csv","C:/data.csv","name@example.org"):
        with pytest.raises(ValueError):
            reconstruction({name:code},["Sort by date."])
    with pytest.raises(ValueError):
        reconstruction({"test.csv":"broken"},["Sort by date."])


def test_duration_average_conditions_on_common_settings():
    from journal_fixed_entry import duration_comparisons
    def display(changes):
        return dict(rows=[["A",v,7,"0","0",x] for v,x in enumerate(changes)])
    support=[display(["-1","2","0"]),display(["NA","1","0.5"]),{},{}]
    a,b=duration_comparisons(support,[1,2])
    assert (a["defined"],a["mean"],a["decreases"])==(2,1,0)
    assert (b["defined"],b["mean"],b["decreases"])==(2,.75,0)
    support[1]["rows"].reverse()
    with pytest.raises(ValueError):
        duration_comparisons(support,[1,2])


def test_explicit_tolerances_preserve_both_boundaries_and_every_unit():
    rows=[dict(reference=0,candidate=x) for x in (-3,-1,0,1,2)]
    values=robust.audit(rows,minimize=True,tolerances=[0,1,2])["comparisons"]["main"]
    assert values["wins"]==values["losses"]==2
    assert values["tolerances"]==[dict(limit=0,negative=2,tied=1,positive=2),
                                  dict(limit=1,negative=1,tied=3,positive=1),
                                  dict(limit=2,negative=0,tied=4,positive=1)]
    for invalid in ([],[-1],[True],[2,1],[0,0],[float("inf")]):
        with pytest.raises(ValueError):
            robust.audit(rows,tolerances=invalid)


def test_decimal_csv_differences_respect_the_stated_band_in_both_directions():
    rows=[dict(reference=x,candidate=y) for x,y in
          (("0.3","0.4"),("0.4","0.3"),("0.3","0.40000000001"),("12.3","12.2"))]
    for minimize in (False,True):
        data=robust.audit(rows,minimize=minimize,tolerances=[.1],loss=.1)["comparisons"]["main"]
        assert data["tolerances"]==[dict(limit=.1,negative=int(minimize),tied=3,positive=int(not minimize))]
        assert data["large"]==int(minimize)
    for invalid in ("","x","NaN","Inf"):
        with pytest.raises(ValueError):
            robust.audit([dict(reference=invalid,candidate="0.3")])


def test_reuse_compares_contents_and_half_open_windows_without_claiming_independence():
    original=dict(name="A",boundaries=["2020-01-01","2020-01-05","2020-01-10"])
    plan=dict(kind="linkage",challenge=dict(external=deepcopy(original)))
    previous=dict(inputs_sha256={"a":"same"},baseline=dict(observations=dict(samples=[original])))
    status=reuse_scope(plan,previous,{"renamed":"same","b":"different"})
    assert status["reused_files"]==1 and status["identical_window"]
    target=plan["challenge"]["external"]
    target["boundaries"]=["2020-01-09","2020-01-15","2020-01-29"]
    scope=reuse_scope(plan,previous)
    assert scope["overlapping_windows"]==1 and not scope["identical_window"]
    target["boundaries"][0]="2020-01-10"
    assert not reuse_scope(plan,previous)["overlapping_windows"]
    target["name"]="B"
    target["boundaries"]=original["boundaries"]
    assert not reuse_scope(plan,previous)["overlapping_windows"]


def test_paired_tradeoff_and_concentration():
    pairs = [
        dict(group=g,weight=w,reference=0,candidate=x,controlled_reference=0,controlled_candidate=-x,
             secondary_reference=0,secondary_candidate=y)
        for g,w,x,y in (("a",1,1,2),("a",2,1,-1),("b",8,-1,3))]
    observed = robust.audit(pairs,loss=.9)
    first = observed["comparisons"]["main"]
    assert first["wins"]==2 and first["losses"]==first["large"]==1
    assert first["sensitive"] and first["fragile"] and first["both_worse"]==0
    assert (first["mean"],first["weighted"],first["balanced"])==pytest.approx((1/3,-5/11,0))
    assert first["drop_group"]==[-1,1]
    assert first["drop_unit"]==pytest.approx([-7/9,1])
    assert first["cost_ratio"]==pytest.approx(24/5)
    assert first["control_shift"]==pytest.approx(-2/3)
    assert robust.audit(pairs,minimize=True,loss=1)["comparisons"]["main"]["large"]==0
    pairs[-1]["secondary_candidate"]=-1
    assert robust.audit(pairs)["comparisons"]["main"]["both_worse"]==1
    assert robust.cost_ratio(0,4) is None and robust.cost_ratio(-5,-3) is None
    assert robust.cost_ratio(18,-16)==pytest.approx(16/18)
    assert robust.influence([1,2],[1e27,1],["a","b"])[2]["a"]==2


def test_matched_control_uses_joint_omissions_without_group_labels():
    values=[(2,1,2,"a"),(3,2,1,"a"),(-2,1,1,"b"),(0,-3,1,"c")]
    rows=[dict(reference=0,candidate=x,controlled_reference=0,controlled_candidate=y,weight=w,group=g)
          for x,y,w,g in values]
    def change(items):
        return (abs(sum(y*w for x,y,w,g in items))-abs(sum(x*w for x,y,w,g in items)))/sum(w for x,y,w,g in items)
    main=robust.audit(rows)["comparisons"]["main"]
    assert main["magnitude_change"]==pytest.approx(change(values))
    by_row=[change(values[:i]+values[i+1:]) for i in range(len(values))]
    by_group=[change([r for r in values if r[-1]!=g]) for g in ("a","b","c")]
    for name,estimates in (("joint_unit",by_row),("joint_group",by_group)):
        assert main[name]==pytest.approx(dict(n=len(estimates),low=min(estimates),high=max(estimates),
                                            changed=sum(v>=0 for v in estimates),reversed=sum(v>0 for v in estimates)))
    assert "joint_unit" not in robust.audit(rows[:1])["comparisons"]["main"]


@pytest.mark.parametrize("wrong",[dict(weight=0),dict(weight=float("inf")),dict(group=""),
                                   dict(candidate=float("nan")),dict(secondary_reference=1),
                                   dict(controled_reference=2)])
def test_unpaired_or_nonfinite_data_fail(wrong):
    with pytest.raises(ValueError):
        robust.audit([dict({"reference":0,"candidate":1},**wrong)])


def test_csv_is_local_and_only_aggregates_leave_the_reader(tmp_path):
    data=tmp_path/"측정.csv"
    data.write_text("reference,candidate,group\n1,2,private_group\n2,1,second\n",encoding="utf-8-sig")
    spec=tmp_path/"paired.json"
    spec.write_text(json.dumps(dict(csv=str(data),loss=0,minimize=False)),encoding="utf-8")
    state=robust.local(spec)
    assert state["requests"]==0 and state["token"] is None and state["records"]==2
    assert "private_group" not in json.dumps(state)
    assert {p.name for p in tmp_path.iterdir()}=={data.name,spec.name}
    for body in ("reference,candidate,candidate\n1,1,1","reference,candidate\n1,2,3","reference,candidate\n1"):
        data.write_text(body,encoding="utf-8")
        with pytest.raises(ValueError):
            robust.local(spec)


def test_claims_allow_count_ratios_but_not_identifiers_or_stale_cells():
    t=table("Effects",["Site","Difference","Wins"],[["Trial 2","-0.012","4/1/2"]],"One row")
    s=table("Other",["Site","Estimate"],[["B","8.05e-09"]],"Small effect")
    text,links,issues=claims.bind([t,s],["Effect {{1,2}}, record {{1,3}}.","Difference {{1,2}}."])
    assert not issues and text==["Effect -0.012, record 4/1/2.","Difference 8.05e-09."]
    assert claims.check([t,s],links)==3
    assert claims.bind([t,s],["Value {{1,1}}"])[2]
    assert claims.bind([t],["Missing {{2,1}}"])[2]
    assert claims.bind([t],["Value {{1,2}} and 0.013"])[2]
    t["rows"][0][1]="0.012"
    with pytest.raises(ValueError):
        claims.check([t,s],links)


def test_decimal_precision_and_chart_binding():
    t=table("Outcomes",["Group","A","B"],[["X","1.625000","1.6"]],"Note")
    assert not numeric_issues({"discussion":["Cost ratio 1.625"]},{"plan":{}},t,{})
    assert numeric_issues({"discussion":["Cost ratio 1.6251"]},{"plan":{}},t,{})
    f=challenge.chart(1,t,[("Panel",0)],[("Ref",1),("Alt",2)],"Cost","Paired")
    assert f["points"][0]["values"]==[1.625,1.6]
    for row,cols in ((-1,(1,2)),(0,(2,2)),(0,(1,3))):
        with pytest.raises(ValueError):
            challenge.chart(1,t,[("X",row)],list(zip(("X","Y"),cols,strict=True)),"Units","Title")
    for values in ([0,0],[-.1,.6],[1e-9,3e-9]):
        marks=ticks(values)
        assert min(marks)<=min(values) and max(marks)>=max(values) and 0 in marks


def test_measured_table_heading_keeps_figure_source_and_cells_in_sync():
    from journal_portable import retitle
    t=table("Prior",["Initial","New"],[[1,5]],"Preserve these values")
    fig=challenge.chart(1,t,[("A",0)],[("Old",0),("New",1)],"Value","Comparison")
    retitle([t],[["Prior","Matched groups"]],fig)
    assert t["title"]==fig["source"]=="Matched groups" and t["rows"]==[["1","5"]]
    with pytest.raises(ValueError):
        retitle([t],[["Prior","Wrong"]],fig)


def test_ambiguous_embedded_requirements_are_never_selected():
    problem={"location":"Methods","problem":"Missing denominator","remedy":"Specify n"}
    raw=json.dumps({"required":[problem]})
    r={"verdict":"minor_revision","assessment":"Methods","required":[],"limitations":raw}
    before=deepcopy(r)
    assert response.issues(r)==[dict(location="Methods",problem="Missing denominator",change="Specify n")]
    assert before==r
    assert not response.issues(dict(r,evidence=raw))
    assert not response.issues(dict(r,limitations=json.dumps({"required":[{"problem":"Missing"}]})))


def test_event_windows_and_duplicate_seconds():
    uid=b"id"
    keys=sorted([bytes([i]) for i in range(10)],key=lambda k:sha256(uid+b"|"+k).digest())
    entries={}
    for k,t in zip(reversed(keys[:5]),[10,10,16,17,20],strict=True):
        events.assign(entries,uid,k,t,20,7)
    full,first,limited=entries[uid]
    assert [x.key for x in (full,first,limited)]==[keys[1],keys[3],keys[2]]
    record=events.Entry(b"a",b"rank",10)
    for t,action in [(10,1),(10,1),(13,2),(20,1)]:
        record.add(t,action,7,2)
    assert record.cut==20
    assert record.state(11,[10,11],False)==(0,3,3,3,3)
    assert record.state(10,[10,11],True)==(1,1,4,1,1)


def test_remove_same_code_from_both_absolute_differences():
    from journal_fixed_entry import joint_deletion
    # Each arm has a low and high group. A later post-purchase crossing only affects
    # the continuous long clock in group B. Compute the answer from individual rates.
    cells = [[g,*([v]*12),n] for g in range(2) for v,n in [(0,3),(2,2),(3,2)]]
    cells.extend([[1,1,4,1,1,*([1]*8),2],[1,*([1]*8),1,4,1,1,1]])
    rows = [r[:-1] for r in cells for _ in range(r[-1])]
    def magnitude(sample):
        def contrast(index):
            values = [row[index] for row in sample if row[0]==1]
            a,b,c,d,m = [values.count(j) for j in range(5)]
            return 100*(d/(c+d)-(b+m)/(a+b+m)-(d+m)/(c+d+m)+b/(a+b))
        return abs(contrast(6)-contrast(10))-abs(contrast(6)-contrast(2))
    deleted = [magnitude(rows[:i]+rows[i+1:]) for i in range(len(rows))]
    effects,minimum,stops = joint_deletion(cells,1)
    assert minimum==[3,3,3]
    assert effects[0][0]==pytest.approx(stops[1]-stops[0])
    assert effects[1][0]==pytest.approx(stops[1]-stops[2])
    assert effects[-1][:3]==pytest.approx([magnitude(rows),min(deleted),max(deleted)])
    assert effects[-1][3:]==(2,0,0)
    sparse=[[g,*([v]*12),1] for g in range(2) for v in (0,2)]
    assert joint_deletion(sparse,1)[0][-1]==(0,None,None,0,0,4)
    with pytest.raises(ValueError):
        joint_deletion([*cells,cells[-1]],1)


def test_event_input_specification_without_rare_profiles(tmp_path):
    pytest.importorskip("numpy")
    import journal_gaps
    import journal_package
    import journal_portable as portable
    import journal_post
    import journal_opportunity_report
    from journal_alternative_ranks import collect
    from datetime import datetime,timedelta
    paths,hashes,sources,refs,archives = {},{},[],[],[]
    for name in ("First","Second","Third"):
        filename=name+".csv"
        data=tmp_path/filename
        rows=[]
        def add(day,second,uid="",key="",event="view",rows=rows):
            t=datetime(2020,1,1)+timedelta(days=day,seconds=second)
            rows.append(f"{t:%Y-%m-%d %H:%M:%S} UTC,{event},{uid},{key}\n")
        for day in range(9):
            add(day,86399)
        for day in (0,3):
            for i in range(9):
                uid=f"private_{name}_{day}_{i}"
                add(day,0,uid,"a")
                if i>=3:
                    add(day,1,uid,"a")
                    add(day,2,uid,"a")
                if i>=6:
                    add(day,3,uid,"a","buy")
                if i==8:
                    add(day+1,1,uid,"b")
                    add(day+2,2,uid,"b","buy")
        add(0,0,"private_First_0_3","extra")
        data.write_text("event_time,event_type,user_id,user_session\n"+"".join(sorted(rows)),encoding="ascii")
        paths[filename]=str(data)
        hashes[filename]=sha256(data.read_bytes()).hexdigest()
        sources.append(dict(name=name,period="Original",files=[filename]))
        refs.append(dict(name=name,period="Original",days=[1,3],minutes=5,
                         boundaries=["2020-01-01","2020-01-04","2020-01-07"]))
        archives.append(dict(sha256=hashes[filename],source=name,filename=filename,url="local example"))
    cfg=dict(panels=sources[:2],gaps=[1,2],thresholds=[2,3],minimum=1,
             external=dict(file="unused.zip",name="Visitors",member="a.csv"))
    extra=dict(threshold=2,gap=1,opportunity=2,draws=20,ranks=2,seed=123,
               external=dict(sources[-1],boundaries=refs[-1]["boundaries"]))
    cohort=dict(view="view",outcome="buy",threshold=2)
    plan=dict(kind="linkage",config=cfg,challenge=extra,data="Local test")
    previous=dict(observations=dict(cohorts=cohort,samples=refs[:2]),config={},archives=archives)
    panels=[journal_gaps.keyed(paths,s,r,cohort,cfg) for s,r in zip(cfg["panels"],refs[:2],strict=True)]
    obs=dict(panels=[*panels,dict(pooled=True)])
    obs["challenge"]=events.collect(cfg,extra,previous,paths,obs)
    assert obs["challenge"]["panels"][-1]["common"]==1
    spec=journal_post.collect(plan,previous,obs,hashes,dict(analysis="paired",spans=[1,2],files=paths,
                                                        tolerances=[1e-10,.01],rate_counts=True,agreement=True))
    assert spec["assignments"]==collect(plan,previous,obs,paths,hashes)
    with pytest.raises(ValueError):
        collect(plan,previous,obs,paths,hashes,[2,1])
    main=journal_opportunity_report.report(cfg,extra,obs,previous)
    other=journal_post.report(plan,previous,obs,spec)
    doc=dict(protocol=plan,baseline=previous,python="3",article_sha256="a",inputs_sha256=hashes,
             additional=spec,analysis_libraries={},package_sha256="b",support=other["supplement"],
             measurements=main["tables"]+other["tables"])
    doc["headings"]=[[main["tables"][0]["title"],"Selection within the same entrants"]]
    portable.retitle(doc["measurements"],doc["headings"],main["figure"])
    guide=journal_package.inputs_only(doc)
    assert "private_" not in json.dumps(guide)
    assert not any(f'"{s}":' in json.dumps(guide) for s in ("cells","counts","assignments","profiles"))
    result=portable.keyed_replay(guide,paths)
    assert result["verified_tables"]==5 and result["verified_grid_tables"]==7
    assert result["main"]==portable.tables(doc["measurements"])
    assert len(result["grid"][0][2])==12 and len(result["grid"][3][2])==12 and "private_" not in json.dumps(result)
    outcomes=result["grid"][2][2]
    for site,g,n,rule,*counts in result["grid"][1][2]:
        margins={r[3]:r[4:8] for r in outcomes if r[:3]==[site,g,n]}
        for j in range(4):
            assert int(counts[2*j])-int(counts[2*j+1])==int(margins["First"][j])-int(margins[rule][j])
    assert len(outcomes)==18
    for _,_,n,_,a,b,c,d,net,_,unit in outcomes:
        assert int(net)==int(d)-int(c)-int(b)+int(a)
        assert float(unit)==pytest.approx(100/int(n))
    with pytest.raises(ValueError,match="Keyed results"):
        changed=dict(guide,keyed_tables_sha256="wrong")
        changed["content_sha256"]=portable.content_hash(changed)
        portable.keyed_replay(changed,paths)
    data.write_bytes(b"changed")
    with pytest.raises(ValueError,match="version"):
        portable.keyed_replay(guide,paths)
    guide["keys"]["view"]="changed"
    with pytest.raises(ValueError,match="unchanged"):
        portable.keyed_replay(guide,paths)


def test_dilation_energy_stationary_at_reported_scale():
    for t,v,c in ((1,16,0),(7,3,2),(3,9,10)):
        optimum=scale(t,v,c)
        assert 2*v*optimum**4-c*optimum==pytest.approx(2*t,rel=1e-12)
        for p in (1-1e-5,1+1e-5):
            trial=optimum*p
            assert t/optimum**2+v*optimum**2+c/optimum < t/trial**2+v*trial**2+c/trial
    with pytest.raises(ValueError):
        scale(1,-1,2)


def test_exact_nested_risk_matches_brute_force_ties_and_omissions():
    np=pytest.importorskip("numpy")
    from journal_nested_risk import joint
    data=[[2,1,2,2,2],[1,3,0,3,2],[3,1,1,0,3]]
    indices=list(combinations(range(5),2))
    unit=lcm(1,2,3)
    matrix=np.zeros((3,3),dtype=int)
    def winners(cols):
        scores=[sum(r[i] for i in cols) for r in data]
        return [i for i,v in enumerate(scores) if v==max(scores)]
    for initial in indices:
        a=winners(initial)
        for omit in set(range(5))-set(initial):
            b=winners(set(range(5))-{omit})
            for i,j in product(b,a):
                matrix[i,j]+=unit**2//(len(a)*len(b))
    assert int(matrix.sum())==len(indices)*3*unit**2
    assert joint(data,np.asarray(indices).T,unit)==matrix.tolist()

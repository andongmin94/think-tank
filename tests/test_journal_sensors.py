"""Synthetic sensor records. Never send a packet or retrieve observations from these tests."""
from itertools import combinations_with_replacement
import json
from pathlib import Path
import sys

import pytest

np = pytest.importorskip("numpy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import journal
import retained_rank as rank
import sensor_metrics as sm


def save(file, data):
    file.write_text(json.dumps(data), encoding="utf-8")
    return file


def test_all_profiles_and_degenerate_spans():
    rng = np.random.default_rng(1487)
    z = rng.integers(-1000,1001,size=(3500,12))
    cases = [[-1000]*n+[-1000+w]*(12-n)
             for n in range(1,12) for w in (0,1,22,23,30,31,73,74,2000)]
    z = np.vstack((z, cases, [[1000]*12]))
    frames = rank.encode(z)
    assert len(frames)==6*len(z)
    result = rank.decode(frames)
    assert result[0][-1] == 2
    assert set(result[0]) == {0,1,2}
    rounding, lower, upper = rank.scaled(z)
    observed = np.sort(z,axis=1)
    assert ((lower<=observed)&(observed<=upper)).all()
    assert ((lower<=rounding)&(rounding<=upper)).all()
    for q in (-1000,-999,-963,0,1000,1001):
        n = (z<q).sum(1)
        lo,hi = rank.bounds(result,q)
        assert ((lo<=n)&(n<=hi)&(hi-lo<=2)).all()
    with pytest.raises(ValueError):
        rank.decode(bytes([255])*6)
    with pytest.raises(ValueError):
        rank.decode(b"empty")
    with pytest.raises(ValueError):
        rank.encode(np.full(12,1001))
    with pytest.raises(ValueError):
        rank.pack([1<<48])


def test_minimum_count_and_finite_checks():
    # For small cases compare the cardinality with the exact packed family.
    for d in (1,2,3):
        for keep in (True,False):
            k = (7-2*keep)//d+2*keep
            family = []
            for x in combinations_with_replacement(range(4),k):
                left = [x[0]] if keep else []
                mid = x[1:-1] if keep else x
                fill = [x[-1] if keep else 3]*(7-len(left)-len(mid)*d)
                z = left+[v for v in mid for _ in range(d)]+fill
                family.append((z[0],z[-1],np.searchsorted(z,[1,2,3])))
            assert len(family)==rank.messages(7,4,d,endpoints=keep)
            assert all((keep and (a,b)!=(c,e)) or max(abs(t-u))>=d
                       for i,(a,b,t) in enumerate(family) for c,e,u in family[:i])
    checks = sm.challenges()
    assert checks["binary_checks"]==16384 and checks["positive_tight"]==34
    assert checks["bits"]=={"free":[103,57,40],"extrema":[103,65,48]}
    assert checks["repeated_word"]=="3cbe6f275bf4"


def test_exact_cells_and_integrated_loss():
    x = np.array([[0]*4+[i]*6+[w]*2 for w in (1,12,23,35,126) for i in range(w+1)])
    _, lo, hi = rank.scaled(x)
    for i, arr in enumerate(x):
        w = int(arr[-1])
        equiv = [j for j in range(w+1) if (44*j+w)//(2*w)==(44*int(arr[4])+w)//(2*w)]
        assert (lo[i,4],hi[i,4])==(min(equiv),max(equiv))
    for fixed in (False,True):
        dec = rank.decode(rank.encode(x,fixed=fixed))
        loss = rank.audit(x,dec)
        direct = np.zeros_like(loss)
        for q in range(128):
            a,b = rank.bounds(dec,q)
            direct += abs(a+b-2*(x<q).sum(1))
        assert np.array_equal(loss,direct)
    adversary = np.array([[-1000]+[-1]*10+[1000]])
    result, _ = sm.measurements(adversary.reshape(1,1,12),[0])
    truth,pred,_ = result[0]
    assert truth[0]==11 and pred["Scale"][0,0]==1 and pred["Cell"][0,0]==6
    assert abs(pred["Nested"][0,0]-truth[0])<=1


def test_one_bit_changes_a_whole_block():
    stored = rank.encode(np.full((1,12),-1))
    other = bytes([stored[0]^1])+stored[1:]
    assert stored.hex()=="648de32a23fa"
    assert other==rank.encode(np.zeros((1,12),dtype=int))
    assert tuple(int(t[0]) for t in rank.bounds(rank.decode(stored),0))==(12,12)
    assert tuple(int(t[0]) for t in rank.bounds(rank.decode(other),0))==(0,0)


@pytest.mark.parametrize("defects_only",[False,True])
def test_plan_holdout_and_replay(tmp_path,monkeypatch,defects_only):
    text = "A comparison on a fixed grid with different electronic sensors."
    def panel(name,role):
        return dict(name=name,role=role,network="network-"+name,unit="mV",sensor="sensor-"+name,
                    grid=text,screen=text,period=name,side="ge",thresholds=[0,-3,3],
                    sites=["test"],min_cases=1,min_sites=1)
    plan = dict(question=text,minutes=3,blocks=2,block=12,bits=48,cutoffs=[9,15],
                panels=[panel("A","reference"),panel("B","external")],assumptions=text,
                decision=text,budget_test=text,scope=text)
    save(tmp_path/"research.json",dict(question=text))
    go = lambda name, p: journal.execute(tmp_path,name,path=save(tmp_path/"data.json",p))
    bad = json.loads(json.dumps(plan))
    bad["panels"][0]["sensor"]="sensor-B"
    with pytest.raises(ValueError,match="differ"):
        go("sensor-plan",bad)
    go("sensor-plan",plan)
    extra=dict(parent="B",name="C",period="separate",learned=text,decision=text,limitations=text,
               candidate="Scale",comparator="Nested")
    go("sensor-reserve",extra)
    entries=[]
    def put(name,clock):
        row=[clock,-1]+[-4,0,1,5]*6
        (tmp_path/(name+".csv")).write_text(",".join(map(str,row))+"\n",encoding="ascii")
    for name in "ABC":
        put(name,ord(name))
        entries.append(dict(panel=name,site="test",kept=1,scheduled=2,source_sha256="c"*64,file=name+".csv"))
    cfg = dict(sources=entries)
    put("C",ord("B"))
    with pytest.raises(ValueError,match="Repeated"):
        go("sensor-run",cfg)
    put("C",ord("C"))
    result=go("sensor-run",cfg)
    assert result["records"]==3
    assert result["sensor_results"]["report"]["temporal"]["result"]=="failed"
    assert go("sensor-check",cfg)["sensor_results"]==result["sensor_results"]
    with pytest.raises(ValueError):
        go("sensor-run",cfg)
    put("C",ord("D"))
    with pytest.raises(ValueError,match="changed"):
        go("sensor-check",cfg)
    put("C",ord("C"))
    from _publication_files import digest_file
    import journal_transactions as paper
    evidence=dict(local="A.csv",sha256=digest_file(tmp_path/"A.csv"),url="https://example.org/study",
                  basis=text,locator="Eq. 2")
    spec=dict(title="Short records",abstract=" ".join([text]*16),keywords=["Digital","Methods","Sensors"],
              transition_bands=dict(limits=[1,5],manifest="data.json"),
              sections=[dict(heading="Input",body=["From [@source] with <<A.sites>> sites.",
                                                   {"equation":r"a=\frac12"},
                                                   {"chain":dict(rows=[["Stream","Daily"],["Record","Count"]],
                                                                 caption="Processing")},
                                                   {"plot":dict(panel="B",series=["Nested","Scale"],
                                                                axis="Daily",caption="Comparison")}])],
              references=[dict(id="source",authors="Examples",title="Records",journal="Test",
                               doi="10.1234/EX.22")],guidance=[evidence],evidence={"source":evidence},
              profile=dict(min_pages=5,max_pages=8,max_bytes=10000000,category="Regular",
                           classifications=["one","two"],required_classes=2,venue="Engineering",
                           scope=text*3,instructions="https://example.org/guide",route="traditional"),
              ai_system="Editor",disclosure="Editor "+text*3,supplement_notes=[],portal_notes=[],
              author_checks=["Approval"],method_evidence=[text])
    # Keep the evidence file and exported input apart from the next private form.
    status=journal.execute(tmp_path,"sensor-paper",path=save(tmp_path/"paper.json",spec))
    assert status["exported"] and status["next_stage"]=="sensor-pdf"
    folder=tmp_path/"journal"
    supplement=(folder/"supplement.txt").read_text(encoding="utf8")
    assert "TEST" not in status["article"] and "test " not in supplement
    assert "72-minute window" in supplement and "daily" not in supplement.lower()
    assert "original fine reference" not in supplement
    (folder/"paper.pdf").write_bytes(b"sample receipt for the Python contract; Rust validates actual PDFs")
    save(folder/"pdf.json",{"paper.pdf":digest_file(folder/"paper.pdf"),"paper.tex":status["article_hash"]})
    before=journal.execute(tmp_path,"verify",preview=True)
    assert str(tmp_path) not in before["preview"] and "previous decision" not in before["preview"]
    with pytest.raises(ValueError):
        journal.execute(tmp_path,"review",consent="0"*64)
    calls=[]
    def response(*args,**kwargs):
        calls.append(True)
        return dict(publication_recommendation="minor_revision",recommendation="revise_before_submission",
                    assessment=text,uncertainty=text,dimensions=dict.fromkeys(paper.DIMENSIONS,text),
                    required=[] if defects_only else [dict(location="Eq. 2",problem="Units",change="Add unit")],
                    essential_defects=["Clarify the units in Eq. 2."] if defects_only else [],future_work=[])
    monkeypatch.setattr(journal.model,"request",response)
    status=journal.execute(tmp_path,"review",consent=before["token"])
    assert status["reviewed_hash"]==status["article_hash"] and not status["accepted_as_written"]
    assert status["criterion_met"] and status["requests"]==1
    original=(folder/"review.json").read_bytes()
    assert len(status["required"])==1
    if defects_only:
        assert not status["review"]["required"]
        assert status["required"][0]["problem"]==status["review"]["essential_defects"][0]
        (folder/"review.md").unlink()
    with pytest.raises(ValueError):
        journal.execute(tmp_path,"review",consent=before["token"])
    assert len(calls)==1
    author=dict(first="Alex",last="Doe",name="Alex Doe",affiliations=["Example"],
                email="nobody@example.org",orcid="0000-0002-1825-0097",corresponding=True)
    details=dict(article_sha256=status["article_hash"],authors=[author],prior_publication="Check")
    private=go("sensor-prepare",details)
    assert "Alex Doe" in private["author_material"]["paper"] and "Alex Doe" not in private["article"]
    assert not private["accepted_as_written"] and private["author_material"]["draft"]
    assert "필수 지적 1건" in private["author_material"]["portal"]
    assert (folder/"review.json").read_bytes()==original and len(calls)==1
    assert journal.execute(tmp_path,"verify")["required"]==status["required"]
    (folder/"review.md").write_text("edited",encoding="utf8")
    with pytest.raises(ValueError,match="internal assessment"):
        go("sensor-prepare",details)
    (folder/"paper.tex").write_text("changed",encoding="utf8")
    with pytest.raises(ValueError,match="edited"):
        journal.execute(tmp_path,"verify")


def test_block_guard_and_review_logic():
    import journal_transactions as jt
    import transactions_text as tt
    for source in [r"\input{file}",r"\write18{abc}",r"\end{document}",r"a^^42",r"\csname a\endcsname","{a"]:
        with pytest.raises(ValueError):
            tt.math(source)
    for text in [r"\input{data}",r"$x+2",r"$a$ \openout"]:
        with pytest.raises(ValueError):
            tt.words(text)
    assert tt.expand("<<s.a.0:.2f>>",dict(s={"a":[1.246]}),{})=="1.25"
    with pytest.raises(ValueError):
        jt.decision(dict(publication_recommendation="accept",dimensions=dict.fromkeys(jt.DIMENSIONS,"ok"),
                         required=["issue"],essential_defects=[]))
    for label,advice,defects in (("accept","consider_submission",["Missing reference"]),
                                 ("minor_revision","consider_submission",["Missing reference"]),
                                 ("minor_revision","revise_before_submission",[" "]),
                                 ("major_revision","revise_before_submission",[])):
        with pytest.raises(ValueError):
            jt.decision(dict(publication_recommendation=label,recommendation=advice,
                             dimensions=dict.fromkeys(jt.DIMENSIONS,"ok"),required=[],essential_defects=defects))

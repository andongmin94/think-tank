"""Numerical and end-to-end checks for retained public binary classification studies."""

import hashlib
import importlib.util
import json
import math
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _classification as stats
import _scholar_large as large
import classification as study
import test_scholar as old
from test_scholar_large import install

offline = old.offline
PLAN = dict(group="period", score="a", outcome="label", positive="1", negative="0",
            groups=["A", "B"], primary=2, thresholds=[1, 2, 4], stratum=dict(column="type", value="x"),
            question="Does the association vary by period?", hypothesis="The direction is constant.",
            queries=["public binary classification"])
BODY = (b"a,label,period,type\n1,0,A,x\n2,1,A,x\n3,1,A,y\n2,0,A,y\n"
        b"1,1,B,x\n3,0,B,y\n3,0,B,x\n1,1,B,y\n")


@pytest.fixture(scope="module")
def scipy_stats():
    # NumPy queries the Windows version on import, before the offline fixture blocks subprocesses.
    return pytest.importorskip("scipy.stats")


def test_full_input_and_domain(tmp_path, monkeypatch):
    install(monkeypatch, BODY, 8)
    table = large.search(["Measurements"], tmp_path)
    freq = stats.observations(tmp_path, table, PLAN)
    assert stats.explore(PLAN, freq) == {"A": dict(n=4, cells=[2, 1, 0, 1], distinct_scores=3),
                                         "B": dict(n=4, cells=[0, 2, 2, 0], distinct_scores=2)}
    assert stats.cells(freq, 2, subset=True) == {"A": [1, 0, 0, 1], "B": [0, 1, 1, 0]}
    assert stats.followup(PLAN, freq, "rank") == {"A": .875, "B": 0.}
    for bad in (dict(groups=["A", "C"]), dict(negative="1"), dict(negative="2"), dict(score="noncolumn"),
                dict(thresholds=[1, 2, 2]), dict(primary=0), dict(outcome="period"), dict(groups=["A", "A"]),
                dict(thresholds=[1, True]), dict(stratum=dict(column="type", value="absent"))):
        with pytest.raises(ValueError):
            stats.observations(tmp_path, table, {**PLAN, **bad})
    original = large._load

    def change(db, path, meta):
        original(db, path, meta)
        db.execute("UPDATE observations SET label = 0 WHERE period = 'B'")

    monkeypatch.setattr(large, "_load", change)
    with pytest.raises(ValueError, match="disagree"):
        stats.observations(tmp_path, table, PLAN)


def test_missing_values_are_not_excluded(tmp_path, monkeypatch):
    install(monkeypatch, BODY.replace(b"1,0,A,x", b"MISSING,0,A,x"), 8)
    table = large.search(["Measurements"], tmp_path)
    with pytest.raises(ValueError, match="complete"):
        stats.observations(tmp_path, table, PLAN)


def test_planned_family():
    rows = [dict(p=x) for x in [.04, .01, .02, .01, None]]
    stats.holm(rows)
    assert [r["holm"] for r in rows] == [.08, .05, .06, .05, None]


@pytest.mark.usefixtures("scipy_stats")
def test_reference_intervals_and_pooled_composition():
    def population(rows):
        return {(g, score, outcome, keep): n
                for (g, keep), counts in rows.items()
                for (score, outcome), n in zip([(3, True), (3, False), (1, True), (1, False)], counts, strict=True)}

    main = {("A", True): [40, 10, 10, 40], ("B", True): [20, 30, 20, 30]}
    other = {("A", False): [5, 5, 5, 5], ("B", False): [5, 5, 5, 5]}
    freq = population({**main, **other})
    complement = {(g, x, y, not keep): n for (g, x, y, keep), n in freq.items()}
    result = stats.compare(PLAN, freq, ["A", "B"], complement)
    assert result["family"] == 3 and result["total"] == 240 and result["excluded"] == 0
    assert result["standardized"] == pytest.approx({"A": .5, "B": .0})
    x = result["direct"]["subset"]["B"]
    assert x["estimate"] == pytest.approx(.6)
    assert x["ci"] == pytest.approx([.6-2.3939798*math.sqrt(.016), .6+2.3939798*math.sqrt(.016)])
    # For a binary score the placements have variance one quarter of a Bernoulli variance.
    estimate, variance = stats.ranks(population(main), "A")
    assert estimate == pytest.approx(.8)
    assert variance == pytest.approx(2*.25*.8*.2/49)
    with pytest.raises(ValueError, match="distinct"):
        stats.compare(PLAN, freq, ["A", "A"])
    with pytest.raises(ValueError, match="support"):
        stats.compare(PLAN, freq, ["A", "B"], population({**main, ("A", True): [1, 1, 0, 0]}))


@pytest.mark.usefixtures("scipy_stats")
def test_intervals_and_fisher_with_no_overlap():
    # For 10 successes vs 10 failures the inner Wilson margin is z²/(10+z²).
    row = stats.contrast([10, 0, 0, 10])
    z2 = 1.95996398454**2
    assert row["difference"] == 1
    assert row["ci"] == pytest.approx([1-math.sqrt(2)*z2/(10+z2), 1])
    assert row["p"] == pytest.approx(2 / math.comb(20, 10))
    sparse = stats.contrast([0, 0, 2, 4])
    assert sparse["below"] == 1/3
    assert all(sparse[k] is None for k in ("difference", "precision", "ci", "p"))


@pytest.mark.usefixtures("scipy_stats")
def test_interaction_is_not_a_difference_of_significance():
    tables = {"A": [8, 2, 2, 8], "B": [2, 8, 8, 2], "C": [0, 0, 1, 3]}
    # Equal and opposite odds ratios, fitted common OR = 1 and all eight fitted cells = 5.
    result = stats.heterogeneity(tables)
    assert result["df"] == 1 and result["groups"] == ["A", "B"]
    assert result["deviance"] == pytest.approx(8*(8*math.log(8/5)+2*math.log(2/5)))
    tables["B"] = [80, 20, 20, 80]
    assert stats.heterogeneity(tables)["p"] == pytest.approx(1., abs=1.e-6)
    assert stats.heterogeneity({"A": [2, 1, 0, 0]})["p"] is None


def test_public_search_only_transmits_short_queries(monkeypatch):
    seen = []

    def lookup(args):
        seen.append(args)
        return "limited"

    monkeypatch.setattr(study.reading, "_search_one", lookup)
    with pytest.raises(ValueError):
        study.search(dict(queries=["private@example.com"]), {})
    assert not seen
    with pytest.raises(ValueError, match="No new"):
        study.search(PLAN, {})
    assert seen == [(s, PLAN["queries"][0], 8) for s in ("Crossref", "OpenAlex")]


@pytest.fixture
def retained(offline, monkeypatch):
    project, _, _, cli = old.v3_csv(offline, monkeypatch)

    def csv(meta, target, *args):
        target.write_bytes(BODY)
        return len(BODY), hashlib.sha256(BODY).hexdigest()

    monkeypatch.setattr(large, "_download", csv)
    assert cli("run", *old.DATA, "--paper-limit", "30")["status"] == "completed"
    plan = project.parent / "plan.json"
    plan.write_text(json.dumps(PLAN), encoding="utf-8")
    out = project.parent / "results"

    def run(name, *args):
        return study.sc.main(["classify", name, str(project), str(out), *args])

    def search(args):
        assert args[1] == PLAN["queries"][0]
        if args[0] == "OpenAlex":
            return "limited"
        return [dict(DOI="10.1234/example", title=["Public title"], abstract="Relevant indexed abstract")]

    monkeypatch.setattr(study.reading, "_search_one", search)
    return project, out, run, ["--plan", str(plan), "--max-requests", "8"]


def model_answer(schema):
    return {k: (v.get("enum") or ["Plain text"])[0] for k, v in schema["properties"].items()}


@pytest.mark.usefixtures("scipy_stats")
@pytest.mark.parametrize("planned", [True, False])
def test_review_is_blind_preserves_adverse_findings_and_replays(retained, monkeypatch, planned):
    project, out, run, opts = retained
    before = {p: p.read_bytes() for p in project.rglob("*") if p.is_file()}
    assert run("start", *opts) == 2 and not out.exists()
    comparisons = ["--compare", "A", "B"]
    assert run("start", *opts, "--allow-search", *(comparisons if planned else [])) == 0
    monkeypatch.setattr(study.reading, "_search_one", old.blocked)
    assert run("run") == 2 and not study.load(out)["calls"]
    requests = []

    def ask(prompt, schema, folder, *, batched):
        assert folder == out and batched
        assert "private-" not in prompt and str(project) not in prompt
        assert "sample_rows" not in prompt and "dataset.csv" not in prompt
        context = json.loads(prompt.split("\nDATA\n")[1])
        assert "rows" not in context["dataset"]
        answer = model_answer(schema)
        stage = study.load(out)["calls"][-1]["stage"]
        requests.append(stage)
        if stage == "hypothesis":
            assert "analysis" not in context and "exploration" in context
            answer["experiment"] = "subset"
        elif stage == "novelty":
            answer["comparisons"] = [dict(source="N1", text="Related work.")]
        elif stage == "review":
            assert list(context["followups"]) == ["subset"] and "subset" not in context["options"]
            assert "4 records" in context["paper"]
            answer.update(decision="major_revision", critique="earlier opinion", experiment="rank")
        elif stage in ("draft", "revise"):
            answer["results"] = "{{g1_n}} records."
            if stage == "draft" and requests.count(stage) == 1:
                answer["results"] = "Incorrect count of 9999 in {{N}}."
            if stage == "revise":
                assert "earlier opinion" in prompt and "rank" in context["followups"]
                assert ("additional_results" in context) == planned
        else:
            assert stage == "verdict" and "earlier opinion" not in prompt and "major_revision" not in prompt
            assert "0.875" in context["paper"]
            assert ("Direct comparisons" in context["paper"]) == planned
            answer["decision"] = "reject"
        return answer

    monkeypatch.setattr(study.model, "request", ask)
    assert run("run", "--allow-codex") == 0
    assert requests == ["hypothesis", "novelty", "draft", "draft", "review", "revise", "verdict"]
    assert "게재 거절" in (out / "review.md").read_text("utf-8")
    assert all(p.read_bytes() == body for p, body in before.items())
    monkeypatch.setattr(study.model, "request", old.blocked)
    reviewed = (out / "paper.md").read_bytes()
    if not planned:
        assert run("supplement", *comparisons) == 0
        assert (out / "paper.md").read_bytes() == reviewed
        assert b"after the automated verdict" in (out / "supplement.md").read_bytes()
    assert run("supplement", *comparisons) == 2
    original = {p: p.read_bytes() for p in out.iterdir()}
    assert run("verify") == 0
    assert original == {p: p.read_bytes() for p in out.iterdir()}
    (out / "review.md").write_bytes(b"accept")
    assert run("verify") == 2
    (out / "review.md").write_bytes(original[out / "review.md"])
    rec = study.load(out)
    rec["analysis"]["grid"][0]["difference"] = 123.
    study.save(out, rec)
    assert run("verify") == 2


def test_no_search_or_requests_without_scipy(retained, monkeypatch):
    _, out, run, opts = retained
    monkeypatch.setattr(study.reading, "_search_one", old.blocked)
    monkeypatch.setattr(study.model, "request", old.blocked)
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    assert run("start", *opts, "--allow-search") == 2 and not out.exists()


@pytest.mark.usefixtures("scipy_stats")
def test_spent_request_is_reserved_on_failure(retained, monkeypatch):
    _, out, run, opts = retained
    assert run("start", *opts, "--allow-search") == 0
    monkeypatch.setattr(study.reading, "_search_one", old.blocked)

    def timeout(*args, **kwargs):
        raise ValueError("timeout")

    monkeypatch.setattr(study.model, "request", timeout)
    assert run("run", "--allow-codex") == 2
    state = study.load(out)
    assert len(state["calls"]) == 1 and not state["answers"]
    state["calls"] *= state["max_requests"]
    study.save(out, state)
    monkeypatch.setattr(study.model, "request", old.blocked)
    assert run("run", "--allow-codex") == 2
    assert len(study.load(out)["calls"]) == 8
    assert run("verify") == 2

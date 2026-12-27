"""Shared study protocol with real reductions and a bounded, offline referee double."""
from pathlib import Path
import hashlib
import json
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _event_analysis as event
import _scholar_sources as sources
import _study_stats as stats
import study
import study_literature as literature


def test_seeded_group_draws_match_python_315():
    from _binomial import Random as LegacyRandom

    # Fixed reference from Python 3.15.3, including both sides of the np=10 boundary.
    groups = [(1, .2), (1, .9), (0, .1), (8, .5), (70, .01), (100, .1), (100, .9), (20, .5),
              (50000, .99), (25000, .4), (1000000, .5), (1000000, .0001), (10, 1), (16, 0), (200, .04), (12, .8)]
    for generator in {LegacyRandom, stats.Random, event.Random}:
        rng = generator(14371)
        assert [rng.binomialvariate(n, p) for n, p in groups] == [
            0, 1, 0, 3, 1, 4, 88, 11, 49496, 10047, 499672, 112, 10, 0, 3, 6]
        assert rng.random() == 0.3605391126204387


def article():
    rec = dict(id="S1", title="Repeated measurement and calibration", authors=["Example"], year=2020,
               venue="Research", doi="10.1234/example", url="https://doi.org/10.1234/example",
               abstract="Repeated measurements can share a calibration error. We use paired samples to compare two instruments.",
               provider="Crossref", retrieved_at="2025-01-02T00:00:00+00:00")
    rec["sha256"] = sources._digest(rec)
    return rec


@pytest.fixture
def lab(tmp_path, monkeypatch):
    project = tmp_path / "실험"
    project.mkdir()
    (project / "research.json").write_text(json.dumps(dict(schema_version=1, question="Is the instrument offset stable?",
        status="ready", runs=[], hypothesis="Two instruments agree.")), encoding="utf-8")
    data = dict(unit="probe", group="method", groups=["before", "after"], value="duration", measure="seconds",
                sources=[dict(label="Timing", files=["raw.csv"])], references=[])
    plan = dict(design="paired", data=data, queries=["instrument calibration"], concepts=["calibration", "measurement"])
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan), encoding="utf-8")
    raw = tmp_path / "raw.csv"
    raw.write_text("probe,method,duration\nprivate-a,before,2\nprivate-a,before,4\nprivate-a,after,6\n"
                   "private-b,before,8\nprivate-b,after,10\nprivate-c,before,1\nprivate-c,after,\n,after,1\n",
                   encoding="utf-8")
    monkeypatch.setattr(stats, "DRAWS", 100)
    monkeypatch.setattr(event, "DRAWS", 25)
    return project, path, raw


def test_four_pass_research_and_blind_review(lab, monkeypatch):
    project, path, raw = lab
    monkeypatch.setattr(sources, "search", lambda queries: [article()])
    calls = []
    def ask(prompt, schema, where, **kwargs):
        assert where == project
        assert not any(x in prompt for x in ["private-", str(raw), raw.name, "probe,method,duration"])
        calls.append(prompt)
        if "opening" in schema["properties"]:
            text = {k: "First text" if len(calls) == 1 else "Updated text" for k in schema["properties"]}
            text["comparison"] = {"S1": dict(overlap="Same method", difference="Distinct measure", scope="adjacent")}
            return text
        response = dict(verdict="minor_revision", assessment="Reassessed", evidence="Complete pairs", revisions="Explain")
        if len(calls) == 2:
            response.update(experiment="influence", concern="OUTLIER_CONCERN", adverse="Reversal", verdict="major_revision")
        return response
    monkeypatch.setattr(study.model, "request", ask)
    study.execute(project, "prepare", plan=path)
    result = study.execute(project, "run")
    check = result["audit"]["checks"][0]
    assert check["units"] == 2 and check["estimate"] == 2.5 and check["bootstrap"] == [2, 3]
    assert "private-" not in (project / "study/observations.json").read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="public queries"):
        study.execute(project, "search", consent="no")
    for stage in ("search", "author", "review", "revise", "reassess"):
        assert result["next_stage"] == stage
        result = study.execute(project, stage, consent=result["token"])
        if stage == "review":
            assert "one independent unit" in result["audit"]["followup"]
        if stage == "revise":
            correction = path.with_name("edit.json")
            edit = dict(section="limitations", before="Updated text", after="New statement about precision")
            correction.write_text(json.dumps(dict(edit, after="Unverified 123")), encoding="utf8")
            with pytest.raises(ValueError, match="Unverified numeric"):
                study.execute(project, "correct", plan=correction)
            correction.write_text(json.dumps(edit), encoding="utf8")
            original = result["token"]
            result = study.execute(project, "correct", plan=correction)
            assert original != result["token"] and len(calls) == 3
            with pytest.raises(ValueError, match="exact input"):
                study.execute(project, "reassess", consent=original)
    assert result["next_stage"] is None and result["review"]["verdict"] == "minor_revision"
    assert "OUTLIER_CONCERN" in calls[2] and "major_revision" in calls[2]
    assert "OUTLIER_CONCERN" not in calls[3] and "major_revision" not in calls[3]
    assert "First text" not in calls[3] and "Updated text" in calls[3] and "one independent unit" in calls[3]
    assert "New statement about precision" in calls[3]
    with pytest.raises(ValueError, match="once before"):
        study.execute(project, "correct", plan=correction)
    assert study.execute(project, "verify", replay=True, plan=path) == result
    assert len(calls) == 4
    folder = project / "study"
    saved = study.read(folder / "followup.json")
    saved["results"][0]["low"] = -5
    (folder / "followup.json").write_text(json.dumps(saved), encoding="utf-8")
    with pytest.raises(ValueError, match="Follow-up"):
        study.execute(project, "verify")
    assert len(calls) == 4


def test_separate_units_not_rows(lab):
    project, path, raw = lab
    plan = study.read(path)
    plan["design"] = "independent"
    path.write_text(json.dumps(plan), encoding="utf-8")
    with pytest.raises(ValueError, match="both independent"):
        study.execute(project, "prepare", plan=path)
    raw.write_text("probe,method,duration\na,before,1\na,before,3\nb,before,8\nc,after,10\nd,after,12\n",
                   encoding="utf-8")
    study.execute(project, "prepare", plan=path)
    result = study.execute(project, "run")
    assert result["audit"]["checks"][0]["estimate"] == 6
    data = study.read(project / "study/analysis.json")["rows"][0]
    assert data["weighted"] == 7 and data["groups"] == [2, 2] and data["repeated"] == 1
    assert result["audit"]["checks"][0]["interval"] is None
    assert "shopping" not in result["article"] and "purchase" not in result["article"]
    obs = study.check_observations(project, path)
    assert stats.follow_up(obs, "median") == [{"effect": 6}]
    assert stats.follow_up(obs, "trim") == [{"effect": 6, "trim": [0, 0]}]
    with pytest.raises(ValueError, match="Unsupported"):
        stats.follow_up(obs, "run_command")
    raw.write_text("tampered", encoding="utf-8")
    with pytest.raises(ValueError, match="raw file"):
        study.execute(project, "verify", plan=path)


def test_literature_needs_abstract_and_bound_plan(lab):
    _, path, _ = lab
    plan = study.read(path)
    rec = article()
    doc = dict(plan=study.digest(plan), records=[rec])
    chosen = literature.candidates(plan, doc)[0]
    assert rec["abstract"][chosen["offset"]:].startswith(chosen["excerpt"])
    rec["abstract"] = ""
    with pytest.raises(ValueError):
        literature.candidates(plan, doc)
    rec["sha256"] = sources._digest(rec)
    assert not literature.candidates(plan, doc)
    plan["queries"][0] = "other"
    with pytest.raises(ValueError, match="different plan"):
        literature.candidates(plan, doc)

def test_time_boundaries_inactivity_and_selection(lab):
    project, path, raw = lab
    plan = study.read(path)
    plan.update(design="events", gaps_minutes=[30, 60, 1440], data={
        "sources": plan["data"]["sources"], "references": [], "boundaries": ["2024-01-01", "2024-01-02", "2024-01-03"],
        "days": [1, 2], "thresholds": [2, 4], "view": "hit", "purchase": "finish"})
    path.write_text(json.dumps(plan), encoding="utf-8")
    lines = []
    for day in (1, 2):
        for i, actions in enumerate([["open"], ["finish"], ["hit", "hit"], ["hit", "hit", "finish"]]):
            for sec, action in enumerate(actions):
                lines.append(f"2024-01-0{day} 00:00:0{sec} UTC,{action},private{day}{i},key{i}\n")
    lines.extend(["2024-01-02 00:00:00 UTC,hit,private11,key1\n"] * 2)
    lines.extend(["2024-01-03 00:00:00 UTC,finish,private10,key0\n",
                  "2024-01-05 00:00:00 UTC,hit,late,ignored\n"])
    def save():
        raw.write_text("event_time,event_type,user_id,user_session\n" + "".join(sorted(lines)), encoding="utf-8")
    save()
    with pytest.raises(ValueError, match="empty calendar"):
        study.execute(project, "prepare", plan=path)
    lines.append("2024-01-04 00:00:00 UTC,hit,late,ignored\n")
    save()
    study.execute(project, "prepare", plan=path)
    out = study.execute(project, "run")
    assert out["audit"]["checks"][0]["estimate"] == pytest.approx(200/3)
    obs = study.check_observations(project, path)
    x = study.read(project / "study/analysis.json")["rows"][0]
    assert x["episode"] == dict(estimate=0, changed=0, affected=1)
    assert x["gaps"][0]["median_seconds"] == 86400 and x["transitions"][4]["risk"] == [1, 1]
    assert sum(x["contributions"]) == pytest.approx(x["estimate"])
    assert x["bootstrap"]["valid"] < 100
    assert stats.follow_up(obs, "timeouts")[0]["episodes"][1]["estimate"] == 0
    result = stats.follow_up(obs, "timeouts")[0]
    assert "| 60 | A | 0 | 0/1 | 0/1 |" in study.paper.episode_table(plan, obs["sources"][0], result)
    result["episodes"][0]["changed"] += 1
    with pytest.raises(ValueError, match="Cohort totals"):
        study.paper.episode_table(plan, obs["sources"][0], result)
    assert stats.follow_up(obs, "paired_timeout")[0]["delta"] == pytest.approx(-200/3)
    assert stats.follow_up(obs, "cohorts")[0]["held"][0] == 0
    assert study.execute(project, "verify", plan=path, replay=True) == out


def test_consent_changed_before_call(lab, monkeypatch):
    project, path, _ = lab
    monkeypatch.setattr(sources, "search", lambda queries: [article()])
    monkeypatch.setattr(study.model, "request", lambda *a, **kw: pytest.fail("Unexpected model call"))
    study.execute(project, "prepare", plan=path)
    out = study.execute(project, "run")
    study.execute(project, "search", consent=out["token"])
    with pytest.raises(ValueError, match="exact input"):
        study.execute(project, "author", consent="wrong")
    with pytest.raises(ValueError, match="prerequisite"):
        study.execute(project, "revise", consent="wrong")
    assert not (project / "study/author.request.json").exists()


def test_rare_nonzero_rates_stay_distinguishable_in_print():
    rate = study.paper.rate
    assert rate(1, 2_141_639, False) == "0.0000%"
    assert rate(1, 2_141_639, True) == "0.0000467%"
    assert rate(1, 2_883_598, True) == "0.0000347%"
    assert rate(0, 2_141_639, True) == "0.0000%"
    assert rate(0, 0, True) == "NA"
    assert rate(1, 10**12, True) != rate(0, 10**12, True)
    boot = dict(interval=[-1.762657e-7, 0.0], valid=3000, draws=3000)
    assert "-1.76e-07 to 0.0000" in study.paper.precision(boot, adaptive=True)
    boot["interval"] = [1.234501, 1.234502]
    assert "1.234501 to 1.234502" in study.paper.precision(boot, adaptive=True)


def test_later_device_cohorts_and_crossing_context(lab, monkeypatch):
    project, path, raw = lab
    plan = study.read(path)
    plan.update(design="events", gaps_minutes=[30, 2880, 2881, 4320],
                unit_note="A device mode may recur.", population="Devices recorded on this bench.",
                history=dict(boundaries=["2024-01-02", "2024-01-04", "2024-01-06"],
                             lookback_days=1, context="mode"),
                data=dict(sources=plan["data"]["sources"], references=[],
                          boundaries=["2024-01-01", "2024-01-04", "2024-01-06"],
                          days=[1, 3], thresholds=[2], view="trigger", purchase="fault"))
    lines = []

    def add(day, device, key, *events, mode="m0"):
        for second, action in enumerate(events):
            lines.append(f"2024-01-{day:02} 00:00:{second:02} UTC,{action},{mode},{device},{key}\n")

    def keys(device):
        return sorted(["x", "y"], key=lambda key: hashlib.sha256(f"{device}|{key}".encode()).digest())

    best, other = keys("faulty")
    add(1, "recent", "earlier", "open")
    add(2, "recent", "later", "open")  # exactly one day of history
    add(2, "faulty", best, "fault")
    add(3, "faulty", other, "open", mode="m1")
    add(4, "faulty", best, "trigger", "trigger")  # gap of exactly two days
    first, last = keys("moved")
    add(1, "moved", last, "open")
    add(4, "moved", first, "open")
    for day in (2, 4):
        for i, events in enumerate([["open"], ["fault"], ["trigger", "trigger"], ["trigger", "trigger", "fault"]]):
            add(day, f"private{day}{i}", "on", *events)
    add(5, "private40", "on", "open")
    for day in range(6, 10):
        add(day, "late", "ignored", "open")
    raw.write_text("event_time,event_type,mode,user_id,user_session\n" + "".join(sorted(lines)), encoding="utf-8")
    path.write_text(json.dumps(plan), encoding="utf-8")
    study.execute(project, "prepare", plan=path)
    out = study.execute(project, "run")
    h = out["audit"]["checks"][0]["history"]
    assert h["migration"] == [[6, 1], [0, 4]]
    assert h["linkage"] == [dict(before=1, after=4, n=1, known=1, same=1, intervening=1)]
    assert [r["buyers"] for r in h["periods"]] == [[0, 0], [0, 0], [1, 0], [1, 0]]
    assert h["restarted"]["groups"] == [6, 5] and h["screened"]["groups"] == [5, 5]
    assert h["periods"][-1]["estimate"] == out["audit"]["checks"][0]["estimate"]
    assert all(s not in out["article"] for s in ("buyer", "purchase", "private", "faulty"))
    assert "Devices recorded" in out["article"] and "trigger" in out["article"]
    src = study.check_observations(project, path)["sources"][0]
    assert "private" not in json.dumps(src) and "faulty" not in json.dumps(src)
    follow = study.history.screening_effect(src)
    assert follow["delta"] == pytest.approx(h["screened"]["estimate"] - h["restarted"]["estimate"])
    assert follow["active"]["groups"] == [1, 0]
    assert study.execute(project, "verify", replay=True) == out
    monkeypatch.setattr(sources, "search", lambda q: [article()])
    prompts = []

    def answer(prompt, schema, where, **kwargs):
        assert where == project and "faulty" not in prompt and "private" not in prompt
        prompts.append(prompt)
        if "opening" in schema["properties"]:
            text = {k: "Instrument comparison" for k in schema["properties"]}
            text["comparison"] = {"S1": dict(scope="methodological", overlap="Shared calibration",
                                             difference="Event counts")}
            return text
        review = dict(verdict="major_revision", assessment="Review", revisions="Test", evidence="Records")
        if len(prompts) == 2:
            review.update(experiment="history_screen", concern="Hidden concern", adverse="Instability")
        return review

    monkeypatch.setattr(study.model, "request", answer)
    for stage in ("search", "author", "review", "revise", "reassess"):
        out = study.execute(project, stage, consent=out["token"])
        if stage == "review":
            options = json.loads(prompts[1].split("\n\nDATA\n\n")[1])["permitted_experiments"]
            choices = study.paper.schema("review", "history", [])["properties"]["experiment"]["enum"]
            assert set(options) == set(choices) == {"paired_timeout", "cohorts", "influence", "history_screen"}
            token = out["token"]
            out = study.execute(project, "influence")
            assert out["token"] != token and len(prompts) == 2
            assert "Supplementary influence check" in out["audit"]["followup"]
            values = study.read(project / "study/influence.json")["results"][0]
            assert values["units"] == 11 and values["low"] <= 0 <= values["high"]
    assert "Hidden concern" in prompts[2] and "Hidden concern" not in prompts[3]
    with pytest.raises(ValueError, match="before requesting revision"):
        study.execute(project, "influence")
    assert "Screened minus unrestricted" in prompts[3] and "2 d |" in prompts[3]
    assert out["audit"]["prior"][0]["scope"] == "methodological"
    assert study.execute(project, "verify") == out and len(prompts) == 4
    assert study.execute(project, "counts", plan=path) == out
    supplement = (project / "study/counts.md").read_text(encoding="utf-8")
    assert "private" not in supplement and "faulty" not in supplement
    assert "| A | 6 | 1 | 16.6667% |" in supplement
    assert supplement.count("| Day | Rule |") == 7 and "different key" in supplement.lower()
    src["migration"][0][-1] += 1
    with pytest.raises(ValueError, match="assignment"):
        study.history.analyze(src, plan)
    plan["history"]["lookback_days"] = 2
    with pytest.raises(ValueError, match="prior history"):
        study.protocol(plan)


def test_abstract_scope_and_missing_topic(lab):
    _, path, _ = lab
    plan = study.read(path)
    plan["concepts"].append("synchronization")
    plan["topics"] = [["calibration"], ["synchronization"]]
    doc = dict(plan=study.digest(plan), records=[article()], evidence="abstract")
    refs = literature.candidates(plan, doc)
    assert literature.uncovered(plan, refs) == [["synchronization"]]
    schema = study.paper.schema("author", "paired", refs)
    scope = schema["properties"]["comparison"]["properties"]["S1"]["properties"]["scope"]
    assert "direct" not in scope["enum"] and "methodological" in scope["enum"]
    assert "history_screen" in study.paper.experiments("history")
    assert "timeouts" not in study.paper.experiments("history")
    plan["topics"] = [["undeclared"]]
    with pytest.raises(ValueError, match="topics|coverage"):
        study.protocol(plan)


def test_registered_measurements_and_full_text(lab, monkeypatch):
    base, path, raw = lab
    monkeypatch.setattr(sources, "search", lambda q: [article()])
    study.execute(base, "prepare", plan=path)
    original = study.execute(base, "run")
    study.execute(base, "search", consent=original["token"])
    p = base.parent / "replication"
    p.mkdir()
    (p/"research.json").write_bytes((base/"research.json").read_bytes())
    future = raw.with_name("later.csv")
    table = raw.read_text(encoding="utf8").replace("private-", "new-")
    future.write_text(table.replace("new-a", "private-a"), encoding="utf8")
    plan = dict(base=str(base), replication=dict(unit_policy="disjoint"),
                sources=[dict(label="Retest", files=[future.name])],
                prediction="Latency increases under the new setting.", references=[])
    spec = raw.with_name("repeat.json")
    spec.write_text(json.dumps(plan),encoding="utf8")
    assert study.execute(p,"register",plan=spec)["next_stage"] == "validate"
    spec.write_text(json.dumps(dict(plan,prediction="Changed after registration")),encoding="utf8")
    with pytest.raises(ValueError, match="registered plan"):
        study.execute(p,"validate",plan=spec)
    spec.write_text(json.dumps(plan),encoding="utf8")
    with pytest.raises(ValueError, match="ID overlap"):
        study.execute(p,"validate",plan=spec)
    future.write_text(table, encoding="utf8")
    result = study.execute(p,"validate",plan=spec)
    assert "disjoint Retest sample" in result["article"] and "new-a" not in result["article"]
    paper = raw.with_name("report.txt")
    paper.write_text(article()["title"] + "\n" + "Measurement device calibration. "*60
                     + "\f" + "Experimental analysis of latencies. "*60 + "\nReferences", encoding="utf8")
    docs = raw.with_name("texts.json")
    docs.write_text(json.dumps(dict(dimensions={"Devices":["measurement"]},papers=[
        dict(id="S1", file=paper.name,url="https://example.org/paper", version="Author version",
             anchors=[[1,"device calibration"],[2,"analysis of latencies"]])])),encoding="utf8")
    attached = study.execute(p,"evidence",plan=docs)
    assert result["token"] != attached["token"] and attached["audit"]["prior"][0]["pages"] == 2
    assert "We did not verify full texts" not in attached["article"]
    assert "1 full text and 0 abstract-only records" in attached["article"]
    assert study.execute(p,"check-texts",plan=docs) == attached
    paper.write_text(paper.read_text(encoding="utf8") + "\nChanged version",encoding="utf8")
    with pytest.raises(ValueError,match="Changed full-text"):
        study.execute(p,"check-texts",plan=docs)
    future.write_text("changed",encoding="utf8")
    with pytest.raises(ValueError,match="raw file"):
        study.execute(p,"verify",plan=spec)


def test_new_events_remove_old_ids_and_require_coverage(lab):
    import study_replication as rep

    _, _, raw = lab
    rule = dict(boundaries=["2025-05-01","2025-05-02","2025-05-03"],gap_minutes=600)
    data = dict(view="signal",purchase="alarm",thresholds=[2],days=[1,2])
    cfg = dict(label="Devices",files=[raw.name])
    rows = ["event_time,event_type,user_id,user_session\n"]
    for day in (1,2):
        for device, events in enumerate([["open"],["alarm"],["signal","signal"],["signal","signal","alarm"]]):
            for action in events:
                rows.append(f"2025-05-0{day} 00:00:00 UTC,{action},id{day}{device},mode\n")
    rows += ["2025-05-02 00:00:00 UTC,signal,id11,mode\n"]*2
    rows.append("2025-05-03 00:00:00 UTC,open,id14,mode\n")
    raw.write_text("".join(rows),encoding="utf8")
    with pytest.raises(ValueError,match="too early"):
        rep.event_sample(raw.parent,cfg,data,rule,{b"id20"})
    rows += ["2025-05-04 23:59:59 UTC,open,another,mode\n"]
    raw.write_text("".join(rows),encoding="utf8")
    result = rep.event_sample(raw.parent,cfg,data,rule,{b"id20"})
    result.update(secondary=False,boundaries=rule["boundaries"],days=data["days"])
    summary = rep.event_result(result)
    assert result["retained"] == 7 and result["excluded"] == 1
    assert summary["original"]["buyers"] == [1,0]
    assert summary["restricted"]["buyers"] == [0,0]
    assert "id11" not in json.dumps(result)
    import study_counts
    obs = dict(question="Device activity", plan=dict(design="events", data=data),
               validation=dict(results=[summary], digest="test"))
    tables = study_counts.transitions(obs, [])
    assert tables.count("| A |") == tables.count("| B |") == 10
    assert "id11" not in tables and "Gap limit" in tables
    summary["original"]["changes"][0] += 1
    with pytest.raises(ValueError, match="Transition matrix"):
        study_counts.transitions(obs, [])


def test_reviewed_event_extension(lab, monkeypatch):
    base, plan_path, raw = lab
    plan = study.read(plan_path)
    plan.update(design="events", gaps_minutes=[30, 60], data=dict(
        sources=[dict(label="Bench", files=[raw.name, "tail.csv"])], references=[],
        boundaries=["2024-01-01","2024-01-02","2024-01-03"], days=[1,2], thresholds=[2],
        view="signal", purchase="fault"))
    plan_path.write_text(json.dumps(plan), encoding="utf8")
    def sample(name, start, length):
        lines = []
        for d in range(start, start+length):
            for i, events in enumerate([["open"], ["fault"], ["signal"]*2, ["signal","signal","fault"]]):
                for sec, action in enumerate(events):
                    lines.append(f"2024-01-{d:02} 00:00:0{sec} UTC,{action},hidden-{d}-{i},k\n")
        if start > 1:
            lines.append(f"2024-01-{start:02} 00:00:01 UTC,open,hidden-1-1,k\n")
            lines.extend([f"2024-01-{start+1:02} 00:00:00 UTC,signal,hidden-{start}-1,k\n"]*2)
        raw.with_name(name).write_text("event_time,event_type,user_id,user_session\n"+"".join(sorted(lines)),
                                      encoding="utf8")
    sample(raw.name, 1, 2)
    sample("tail.csv",3,4)
    sample("prior.csv",7,5)
    sample("later.csv",12,5)
    sample("other.csv",18,5)
    lines = (raw.parent/"other.csv").read_text(encoding="utf8").splitlines()
    lines += ["2024-01-20 00:00:00 UTC,fault,hidden-19-0,other"]
    (raw.parent/"other.csv").write_text(lines[0]+"\n"+"\n".join(sorted(lines[1:]))+"\n",encoding="utf8")
    def new(name):
        p = base.parent / name
        p.mkdir()
        (p/"research.json").write_bytes((base/"research.json").read_bytes())
        return p
    monkeypatch.setattr(sources, "search", lambda q: [article()])
    calls = []
    def answer(prompt, schema, where, **kwargs):
        assert "hidden-" not in prompt and "tail.csv" not in prompt
        calls.append(prompt)
        if "opening" in schema["properties"]:
            text = {key:"Instrument study" for key in schema["properties"]}
            text["comparison"] = {"S1":dict(scope="methodological", overlap="Calibration", difference="Unit")}
            return text
        review = dict(verdict="minor_revision", assessment="Prior assessment", evidence="Checks",
                      revisions="PRIOR_CRITIQUE")
        if "experiment" in schema["properties"]:
            review.update(experiment="cohorts", concern="Prior concern", adverse="Adverse result")
        return review
    monkeypatch.setattr(study.model, "request", answer)
    study.execute(base,"prepare",plan=plan_path)
    result=study.execute(base,"run")
    study.execute(base,"search",consent=result["token"])
    prior=new("prior")
    def boundaries(d):
        return [f"2024-01-{j:02}" for j in range(d,d+3)]
    spec=dict(base=str(base),replication=dict(boundaries=boundaries(7),gap_minutes=30),
              sources=[dict(label="Bench",files=["prior.csv"])],prediction="A positive contrast.",references=[])
    plan_path.write_text(json.dumps(spec),encoding="utf8")
    study.execute(prior,"register",plan=plan_path)
    result=study.execute(prior,"validate",plan=plan_path)
    for stage in ("author","review","revise","reassess"):
        result=study.execute(prior,stage,consent=result["token"])
    for mode, start in (("archive",3),("later",12)):
        p=new(mode)
        settings=dict(previous=str(prior),source="Bench",mode=mode,boundaries=boundaries(start),
                      prior_checks={"Bench":["positive"]},checks=["earlier_higher","attenuation"],
                      magnitude=0.05,availability="Recorded bench events.",references=[])
        if mode=="later":
            settings["files"]=["later.csv"]
        plan_path.write_text(json.dumps(dict(settings,boundaries=boundaries(1))),encoding="utf8")
        with pytest.raises(ValueError, match="entry windows"):
            study.execute(p,"register",plan=plan_path)
        plan_path.write_text(json.dumps(settings),encoding="utf8")
        assert study.execute(p,"register",plan=plan_path)["audit"]["validation_mode"]==mode
        result=study.execute(p,"validate",plan=plan_path)
        assert result["next_stage"]=="revise"
        assert all(x["met"] for x in result["audit"]["predictions"][1:])
        saved=study.read(p/"study/validation.json")["sample"]
        assert saved["excluded"]==1 and saved["retained"]==8
        for stage in ("revise","reassess"):
            result=study.execute(p,stage,consent=result["token"])
        assert "PRIOR_CRITIQUE" in calls[-2] and "PRIOR_CRITIQUE" not in calls[-1]
        assert "minor_revision" not in calls[-1] and "Prior assessment" not in calls[-1]
        assert "Joint transitions" in calls[-1] and "purchase" not in result["article"]
        assert ("internal temporal check" in result["article"])==(mode=="archive")
        supplemented=study.execute(p,"counts",plan=plan_path)
        assert supplemented["article"]==result["article"]
        assert "본문 외 보충 검산" in supplemented["audit"]["replication"][-1]
        assert study.execute(p,"verify")==supplemented
        if mode=="archive":
            study_dir=new("linkage")
            source=(p/"study/paper.md").read_bytes()
            link=study.execute(study_dir,"linkage",plan=p/"research.json")
            assert link["next_stage"]=="revise" and link["audit"]["linkage"]
            assert "conservative 95%" in link["article"]
            assert "Supplementary check outside" not in link["article"]
            for step in ("revise","reassess"):
                link=study.execute(study_dir,step,consent=link["token"])
            assert "PRIOR_CRITIQUE" in calls[-2] and "PRIOR_CRITIQUE" not in calls[-1]
            assert "minor_revision" not in calls[-1] and "Prior assessment" not in calls[-1]
            assert "Joint counts for linkage" in calls[-1] and "purchase" not in link["article"]
            assert (p/"study/paper.md").read_bytes()==source
            assert study.execute(study_dir, "verify", plan=plan_path)==link
            with pytest.raises(ValueError,match="empty study"):
                study.execute(study_dir,"linkage",plan=p/"research.json")
            separated = new("holdout")
            frozen = dict(linkage=str(study_dir), target="Bench", source="Other bench",
                          files=["other.csv"], boundaries=boundaries(18), direction="decrease",
                          dominant="exposure", description="Separate test stand.", references=[])
            test_plan = raw.parent/"holdout.json"
            def set_plan(output=test_plan, settings=frozen, **changes):
                output.write_text(json.dumps(dict(settings, **changes)),encoding="utf8")
            set_plan(boundaries=boundaries(11))
            with pytest.raises(ValueError,match="calendars"):
                study.execute(separated,"register",plan=test_plan)
            set_plan()
            pending = study.execute(separated,"register",plan=test_plan)
            assert pending["next_stage"]=="validate" and pending["audit"]["validation_mode"]=="external"
            set_plan(direction="increase")
            with pytest.raises(ValueError,match="unchanged"):
                study.execute(separated,"validate",plan=test_plan)
            set_plan()
            ready = study.execute(separated,"validate",plan=test_plan)
            stored = study.read(separated/"study/validation.json")
            assert stored["matches"]==stored["sample"]["excluded"]==1
            assert stored["sample"]["retained"]==8 and stored["sample"]["gaps"]==1
            assert "J equals G minus U" in ready["article"] and "D equals G" not in ready["article"]
            assert len([r for r in ready["audit"]["predictions"] if r["stage"]=="holdout"])==2
            frozen_checks = ready["audit"]["predictions"]
            pooled = study.execute(separated,"pool-keys",plan=test_plan)
            assert study.read(separated/"study/pooled.json")["gaps"]==2
            assert pooled["audit"]["predictions"]==frozen_checks
            assert "Exploratory pooling of keys" in pooled["article"] and "hidden-" not in pooled["article"]
            with pytest.raises(ValueError,match="before writing"):
                study.execute(separated,"pool-keys",plan=test_plan)
            ready = pooled
            for step in ("revise","reassess"):
                ready=study.execute(separated,step,consent=ready["token"])
            assert "PRIOR_CRITIQUE" in calls[-2] and "PRIOR_CRITIQUE" not in calls[-1]
            assert "minor_revision" not in calls[-1] and "Prior assessment" not in calls[-1]
            assert "Test on a separate observation calendar" in calls[-1]
            for heading in ("Abstract","Conclusion"):
                section = ready["article"].split("## "+heading)[1].split("## ")[0]
                assert "predicted decrease" in section and "signed change" in section
            assert study.execute(separated,"verify",plan=test_plan)==ready
            with pytest.raises(ValueError,match="once"):
                study.execute(separated,"validate",plan=test_plan)
            external=new("opportunities")
            sample("third.csv",24,5)
            goal=dict(frozen,reviewed=str(separated),source="Third bench",boundaries=boundaries(24),
                      files=["third.csv"])
            test_plan.write_text(json.dumps(goal),encoding="utf8")
            pending=study.execute(external,"register",plan=test_plan)
            assert pending["audit"]["validation_mode"]=="opportunities"
            check=study.execute(external,"validate",plan=test_plan)
            assert "Test on a separate observation calendar" in check["article"]
            assert "Uncertainty in the two contributions" in check["article"]
            assert "Post hoc single-ID influence" in check["article"] and "possible omissions" in check["article"]
            assert "Key reselection" in check["article"]
            assert "purchase" not in check["article"]
            assert len([r for r in check["audit"]["predictions"] if r["stage"]=="comparator"])==2
            assert len([s for s in check["audit"]["linkage"] if "공백 경험" in s])==6
            assert len([s for s in check["audit"]["linkage"] if "노출 기여 − 결과 기여" in s])==6
            assert len(check["paired_counts"]) == 6
            assert check["cohorts"]["holdout"] == goal["boundaries"]
            snapshot=study.read(external/"study/validation.json")
            assert snapshot["sample"]["gaps"]==1 and snapshot["matches"]==1
            assert all(0<=x["changed"]<=x["gaps"]<=x["units"] for x in snapshot["counts"])
            with pytest.raises(ValueError,match="unpooled"):
                study.execute(external,"pool-keys",plan=test_plan)
            for step in ("revise","reassess"):
                check=study.execute(external,step,consent=check["token"])
            assert "PRIOR_CRITIQUE" in calls[-2] and "PRIOR_CRITIQUE" not in calls[-1]
            assert "minor_revision" not in calls[-1] and "Prior assessment" not in calls[-1]
            assert study.execute(external,"verify",plan=test_plan)==check
            with pytest.raises(ValueError,match="once"):
                study.execute(external,"validate",plan=test_plan)
            assert (p/"study/paper.md").read_bytes()==source
        (p/"study/counts.md").write_text("changed",encoding="utf8")
        if mode=="archive":
            with pytest.raises(ValueError,match="Linked inputs"):
                study.execute(study_dir,"verify")
        with pytest.raises(ValueError,match="transition tables"):
            study.execute(p,"verify")
    assert len(calls)==14


def test_calendar_prefix_and_strict_gap_observation(tmp_path):
    import study_replication as rep
    path = tmp_path/"timing.csv"
    path.write_text("""event_time,event_type,user_id,user_session
2024-01-01 12:00:00 UTC,seen,prior,one
2024-01-02 00:00:00 UTC,seen,prior,two
2024-01-02 00:00:00 UTC,seen,x,k
2024-01-02 00:00:00 UTC,seen,y,k
2024-01-02 00:00:00 UTC,seen,z,k
2024-01-03 00:00:00 UTC,seen,x,k
2024-01-04 00:00:00 UTC,seen,y,k
2024-01-04 00:00:00 UTC,seen,z,different
2024-01-05 00:00:00 UTC,seen,other,k
2024-01-06 00:00:00 UTC,seen,other,k
""",encoding="utf8")
    entry=dict(boundaries=["2024-01-02","2024-01-03","2024-01-04"],gap_minutes=1440)
    data=dict(days=[1,2],thresholds=[3],view="signal",purchase="fault")
    test=rep.event_sample(tmp_path,dict(label="A",files=[path.name]),data,entry,set(),prefix=set(),count_gaps=True)
    assert test["excluded"]==1 and test["retained"]==3 and test["gaps"]==1
    assert test["pairs"]==[[0,0,0,0,0,3]]
    with pytest.raises(ValueError,match="ordered"):
        rep.event_sample(tmp_path,dict(label="A",files=[path.name]),data,entry,set())


def test_frozen_component_checks_require_the_signed_direction():
    from study_holdout import checks
    spec = dict(source="Bench", direction="decrease", dominant="exposure")
    def outcomes(delta, contribution):
        row = dict(delta=delta,exposure=contribution,days=[2,4])
        return [item["met"] for item in checks(spec,row)]
    assert outcomes(0,0)==[False,False]
    assert outcomes(1,-2)==[False,False]
    assert outcomes(-1,-0.5)==[True,False]
    assert outcomes(-1,-0.51)==[True,True]
    assert outcomes(-1,None)==[True,None]
    assert outcomes(None,None)==[None,None]


def test_separate_streams_match_timestamps_and_ties():
    from study_linkage import hybrid
    def direct(exposure,outcome,stop_e,stop_o):
        high = exposure < stop_e
        case = outcome < stop_o
        return int(high)*2 + int(case) + int(high and case and outcome <= exposure)
    for e in (0,3,5,6,30,100):
        for o in (0,3,5,6,30,100):
            for t in (4,5,6,20):
                full,limited=direct(e,o,31,31),direct(e,o,t,t)
                assert hybrid(full,limited)==(direct(e,o,t,31),direct(e,o,31,t))
    with pytest.raises(ValueError,match="prefix"):
        hybrid(4,2)


def test_linkage_algebra_and_missing_groups():
    from collections import Counter
    import study_linkage as linkage
    pairs=[[m,k,k,k,k,10] for m in (0,1) for k in range(4)]
    pairs.extend([[0,1,4,1,1,2],[1,0,4,0,0,1]])
    before,after=Counter(),Counter()
    for m,a,b,x,y,n in pairs:
        before[m,a,b]+=n
        after[m,x,y]+=n
    result=linkage.compare(pairs,before,after)
    assert result["delta"]==pytest.approx(result["exposure"]+result["outcome"])
    assert result["direction"]=="to zero" and result["changed"]==3
    with pytest.raises(ValueError,match="reference observations"):
        linkage.compare(pairs,after,before)
    empty=Counter({(m,0,0):1 for m in (0,1)})
    missing=linkage.compare([[m,0,0,0,0,1] for m in (0,1)],empty,empty)
    assert missing["direction"]=="undefined" and missing["delta"] is None


def test_paired_difference_and_fixed_crossing_counts(monkeypatch):
    from collections import Counter
    import study_linkage as linkage
    import study_opportunities as op
    import _study_stats as stats
    # Moving the high denominator can change the contrast with no new 1 -> 4 transitions.
    pairs = [[m,k,k,k,k,10] for m in range(2) for k in range(5)]
    pairs.extend([[0,0,2,0,0,1], [1,0,3,0,0,2], [0,4,4,1,1,1]])
    before,after = Counter(),Counter()
    for m,a,b,x,y,n in pairs:
        before[m,a,b] += n
        after[m,x,y] += n
    monkeypatch.setattr(stats, "DRAWS", 150)
    x = linkage.compare(pairs,before,after)
    assert x["full"] != 0 and x["limited"] == 0
    margins = op.margins(pairs)
    assert all(r["crossings"] == 0 for r in margins)
    assert margins[0]["cells"][0] == [21,31] and margins[1]["cells"][0] == [21,32]
    for start, field in ((0,"full"), (4,"limited")):
        a,b,c,d = [r["shift"] for r in margins[start:start+4]]
        assert a-b-c+d == pytest.approx(x[field])
    draws = op.contributions(x)
    def difference(sample):
        cells = [[*key,n] for s in sample for key,n in s.items()]
        full,limited = Counter(),Counter()
        for m,a,b,c,d,n in cells:
            full[m,a,b] += n
            limited[m,c,d] += n
        estimate = linkage.compare(cells,full,limited,bootstrap=False)
        return estimate["exposure"] - estimate["outcome"]
    paired = stats.cohort_strata(Counter({tuple(row[:5]): row[5] for row in pairs}))
    expected = stats.resample(paired, difference)
    assert draws["difference"]["interval"] == pytest.approx(expected["interval"])
    assert op.contributions(dict(x, exposure=None))["difference"] is None


def test_prediction_boundaries():
    row=dict(original=dict(estimate=0.0,buyers=[0,0],at_risk=[0,3]),restricted=dict(estimate=0.0))
    assert study.revision.verdict(row,"earlier_higher",0.05) is None
    assert not study.revision.verdict(row,"negative",0.05)
    assert not study.revision.verdict(row,"attenuation",0.05)
    row["original"]["estimate"]=-0.05
    assert study.revision.verdict(row,"absolute_at_most",0.05)
    assert study.revision.verdict(row,"negative",0.05)


def test_sparse_counts_and_single_change():
    import study_counts
    low, high = study_counts.binomial_bounds(0, 101)
    assert low==0 and high==pytest.approx(1-.0125**(1/101))
    low, high = study_counts.binomial_bounds(101, 101)
    assert low==pytest.approx(.0125**(1/101)) and high==1
    original=dict(buyers=[2,2],at_risk=[91,101])
    check=study_counts.crossing_check(dict(row=dict(original=original)))
    assert check["bounds"][0] < 0 < check["bounds"][1]
    assert [r[-1] for r in check["changes"]]==[False,True,True,False]
    assert check["met"]
    original["at_risk"][0]=0
    assert study_counts.crossing_check(dict(row=dict(original=original))) is None

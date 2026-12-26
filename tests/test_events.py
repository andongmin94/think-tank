"""Event studies, from source records to the exact input for a separate referee."""
import gzip
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _event_analysis as analysis
import _event_paper as paper
import events
import event_prepare as prep


@pytest.fixture
def study(tmp_path, monkeypatch):
    project = tmp_path / "연구"
    project.mkdir()
    (project / "research.json").write_text(json.dumps(dict(schema_version=1, question="Observe changes?",
        status="ready", runs=[], hypothesis="hypothesis")), encoding="utf-8")
    lines = []
    for day in (1, 3):
        for i, actions in enumerate([["open"], ["buy"], ["hit", "hit"], ["hit", "hit", "buy"]]):
            for sec, action in enumerate(actions):
                lines.append(f"2024-01-0{day} 00:00:0{sec} UTC,{action},private{day}{i},key{i}\n")
    lines.extend(["2024-01-02 00:00:00 UTC,hit,private11,key1\n"] * 2)
    lines.extend(["2024-01-03 00:00:00 UTC,buy,private10,key0\n",
                  "2024-01-04 00:00:00 UTC,hit,,no-user\n",
                  "2024-01-08 00:00:00 UTC,hit,outside,other\n"])
    log = tmp_path / "secret.csv.gz"
    with gzip.open(log, "wt", encoding="utf-8") as file:
        file.write("event_time,event_type,user_id,user_session\n" + "".join(sorted(lines)))
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(dict(boundaries=["2024-01-01", "2024-01-03", "2024-01-06"],
        days=[1, 2], thresholds=[2, 3], view="hit", purchase="buy",
        sources=[dict(label="S", files=[log.name])], references=["A public source"])), encoding="utf-8")
    monkeypatch.setattr(analysis, "DRAWS", 50)
    return project, plan


def test_raw_to_review(study, monkeypatch):
    project, plan = study
    prompts = []

    def ask(prompt, schema, where, **kwargs):
        assert where == project
        assert all(secret not in prompt for secret in ("private", "key0", "secret.csv", str(project)))
        prompts.append(prompt)
        if schema is paper.AUTHOR:
            return {k: "See [1]" if k == "related_work" else "New text" for k in schema["properties"]}
        return dict(verdict="major_revision", evidence="Counts", assessment="No transfer", revisions="Add logs")

    monkeypatch.setattr(events.model, "request", ask)
    events.execute(project, "prepare", plan=plan)
    folder = project / "events"
    assert "private" not in (folder / "counts.json").read_text(encoding="utf-8")
    output = events.execute(project, "run")
    source = output["sources"][0]
    assert source["users"] == 8 and source["changed"] == [1, 0]
    assert source["leading"]["held"] == 0 and source["c"] == pytest.approx(200 / 3)
    assert "3 views (NA)" in output["article"] and "dropped 1 rows" in output["article"]
    assert events.execute(project, "verify", plan=plan, replay=True) == output
    with pytest.raises(ValueError, match="Verify"):
        events.execute(project, "author", consent="wrong")
    with pytest.raises(ValueError, match="prerequisite"):
        events.execute(project, "review", consent=output["token"])
    assert not prompts
    draft = events.execute(project, "author", consent=output["token"])
    assert draft["authored"] and draft["next_stage"] == "review"
    assert "New text" not in prompts[0] and draft["article"] == (folder / "paper.md").read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="already recorded"):
        events.execute(project, "author", consent=output["token"])
    result = events.execute(project, "review", consent=draft["token"])
    assert result["next_stage"] is None and result["review"]["verdict"] == "major_revision"
    assert "New text" in prompts[1] and "major_revision" not in prompts[1]
    assert result == events.execute(project, "verify") and len(prompts) == 2
    (folder / "paper.md").write_text("different", encoding="utf-8")
    with pytest.raises(ValueError, match="manuscript"):
        events.execute(project, "verify")


def test_reject_changes_and_retry(study, monkeypatch):
    project, plan = study
    events.execute(project, "prepare", plan=plan)
    state = events.execute(project, "run")

    def unavailable(*args, **kwargs):
        raise ValueError("Offline")

    monkeypatch.setattr(events.model, "request", unavailable)
    with pytest.raises(ValueError, match="Offline"):
        events.execute(project, "author", consent=state["token"])
    with pytest.raises(ValueError, match="already recorded"):
        events.execute(project, "author", consent=state["token"])
    (plan.parent / "secret.csv.gz").write_bytes(b"changed")
    with pytest.raises(ValueError, match="source file"):
        events.execute(project, "verify", plan=plan)
    path = project / "events" / "counts.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["sources"][0]["earliest"][0][-1] += 1
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="Grouped data"):
        events.execute(project, "verify")


def test_states_and_coverage(study):
    project, path = study
    assert prep.state(5, 5, 6) == 4
    assert prep.state(5, 6, 6) == 2
    assert prep.state(5, 4, 5) == 1
    assert prep.state(5, 5, 5) == 0
    assert prep.state(4, 5, 6) == 3
    plan = json.loads(path.read_text(encoding="utf-8"))
    plan["days"] = [1, 3]
    path.write_text(json.dumps(plan), encoding="utf-8")
    with pytest.raises(ValueError, match="follow-up"):
        events.execute(project, "prepare", plan=path)
    plan["sources"][0]["files"] = ["../elsewhere.csv"]
    with pytest.raises(ValueError, match="sibling"):
        prep.check_plan(plan)
    with pytest.raises(ValueError, match="Invalid"):
        analysis.table([[0, 1, 3, 1]])


def test_paired_interval_and_independent_check():
    counts = analysis.table([[m, s, s, 100] for s in range(5) for m in range(2)] + [[0, 1, 4, 35], [1, 0, 1, 43]])
    c, windows = analysis.estimate(counts)
    lower, upper = analysis.paired_interval(counts, windows, c, 1)
    # Finite perturbation of a whole user's two observations.
    variance = 0
    for k, n in counts.items():
        values = []
        for direction in (-1, 1):
            x = counts.copy()
            x[k] += direction * 0.0001
            values.append(analysis.contrast(analysis.marginal(x, True))["r"]
                          - analysis.contrast(analysis.marginal(x, False))["r"])
        variance += n * ((values[1] - values[0]) / 0.0002)**2
    assert upper - lower == pytest.approx(2 * 1.959963985 * variance**0.5)
    windows[0]["rates"][1][0][1][1] += 1
    with pytest.raises(ValueError, match="denominators"):
        analysis.verify_arithmetic(counts, windows)


def test_repeated_users_and_uniform_choices():
    rows = {b"u|second": [0, 0, 5, 9], b"u|first": [1, 0, 9, 5], b"other|key": [12, 0, 14, 13]}
    out = prep.summarize(rows, 10, [6, 10], [2])
    assert analysis.table(out["selected"][0]).total() == 2
    assert analysis.table(out["every"]).total() == 3
    assert analysis.table(out["earliest"])[0, 1, 4] == 1
    out["profiles"][0][1] += 1
    with pytest.raises(ValueError, match="User options"):
        analysis.redraw(out)


def test_zero_change_and_different_driver():
    fixed = [[m, s, s, 30 + s] for m in (0, 1) for s in range(5)]

    def result(rows):
        return analysis.analyze(dict(selected=[rows], every=rows, earliest=rows), [7], 1)

    stable = result(fixed)
    assert stable["c"] == stable["cap"] == 0
    assert stable["leading"] is stable["interval"] is None
    shift = result(fixed + [[1, 0, 4, 21]])
    assert shift["c"] < 0 and shift["leading"]["before"] == 0
    assert shift["leading"]["n"] == [0, 21] and shift["leading"]["held"] == 0
    with pytest.raises(ValueError, match="empty high"):
        result([[0, 1, 1, 10], [1, 2, 2, 3]])


def test_reject_unverified_numbers_and_references(study):
    project, plan = study
    events.execute(project, "prepare", plan=plan)
    events.execute(project, "run")
    folder = project / "events"
    data = events.read(folder / "counts.json")
    results = events.read(folder / "analysis.json")["results"]
    narrative = {key: "Commentary" for key in paper.AUTHOR["properties"]}
    with pytest.raises(ValueError, match="Unknown reference"):
        paper.article(data, results, dict(narrative, related_work="See [2]"))
    with pytest.raises(ValueError, match="numeric assertion"):
        paper.article(data, results, dict(narrative, interpretation="An increase of 999 points"))
    path = folder / "analysis.json"
    saved = events.read(path)
    saved["results"][0]["c"] += 1
    path.write_text(json.dumps(saved), encoding="utf-8")
    with pytest.raises(ValueError, match="Recomputed"):
        events.execute(project, "verify")

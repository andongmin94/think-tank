"""Synthetic machine-forecast study, using no study-specific source files or AI calls."""

from copy import deepcopy
from itertools import combinations_with_replacement
import csv
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import journal
import journal_validation as validation
import journal_trials as trials
import journal_verify as verify
import study_fulltext
from _publication_files import digest_file


def save(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def csv_file(path, rows):
    with path.open("w", encoding="utf-8", newline="") as h:
        csv.writer(h).writerows(rows)


@pytest.fixture
def study(tmp_path):
    root = tmp_path / "test"
    root.mkdir()
    save(
        root / "research.json",
        dict(
            schema_version=1,
            question="Which forecasts miss the response target?",
            status="ready",
            runs=[],
            hypothesis="",
        ),
    )
    panels = [
        dict(
            name=name,
            role=role,
            network=origin,
            start=f"{y}-02-01",
            end=f"{y}-02-02",
            min_units=2,
            min_rows=2,
            units=[name + "1", name + "2"],
            intervals="observed",
        )
        for name, role, origin, y in [("Old", "development", "Plant A", 2020), ("New", "external", "Plant B", 2021)]
    ]
    plan = dict(
        cohorts=panels,
        methods=dict(Starts=2, Fixed=1, Smaller=1),
        pair=["Starts", "Fixed"],
        threshold=5,
        minimum_events=2,
        events=["A", "B"],
        prior_work=[],
        previous_article=None,
        budget=dict(candidate="Smaller", limit=8, unit="joules", reduction=0.25),
        intervals=dict(pair=["Raw", "Loose"], width_allowance=2),
        decisions=["Check the forecast reversal and the best method at a fixed electricity cost."],
    )
    profiles = [
        [
            "source",
            "unit",
            "day",
            "event",
            "stratum",
            "target",
            "Starts_1",
            "Starts_2",
            "Starts_cost",
            "Fixed_1",
            "Fixed_cost",
            "Smaller_1",
            "Smaller_cost",
        ]
    ]
    bounds = [
        [
            "source",
            "unit",
            "day",
            "target",
            "Raw_lo",
            "Raw_hi",
            "Loose_lo",
            "Loose_hi",
            "base",
            "part1",
            "part2",
            "both",
        ]
    ]
    for panel in panels:
        name = panel["name"]
        long = [["machine", "method", "error", "day"]]
        for i, uid in enumerate(panel["units"]):
            for k, date in enumerate([panel["start"], panel["end"]]):
                p = [name, uid, date]
                fixed = 5 if i == k == 0 else 1
                profiles.append(p + ["AB"[k], "cycle", 0, 8 * k, 8 * (1 - k), 8, fixed, 6, 1, 5])
                bounds.append(p + [0, 1, 3, 0, 4, 0, 1, 1, 2] if k else p + [0, 1, 3, -1, 1, 0, 1, 1, 2])
                long.extend([[uid, "Starts", 4, date], [uid, "Fixed", fixed, date]])
        csv_file(root / (name + ".csv"), long)
    csv_file(root / "profiles.csv", profiles)
    csv_file(root / "intervals.csv", bounds)
    data = dict(
        unit="machine",
        group="method",
        value="error",
        measure="seconds",
        groups=plan["pair"],
        sources=[dict(label=c["name"], files=[c["name"] + ".csv"]) for c in panels],
        references=[],
    )
    return root, plan, dict(design="paired", data=data)


def test_freeze_recalculate_and_portable_check(study):
    root, design, cfg = study
    locked = journal.execute(root, "plan-validation", path=save(root / "validation.json", design))
    assert locked["next_stage"] == "register" and locked["requests"] == 0
    assert journal.execute(root, "verify")["validation_lock"] == locked["validation_lock"]
    with pytest.raises(ValueError):
        journal.execute(root, "plan-validation", path=root / "validation.json")
    book = json.loads((root / "journal" / "validation-plan.json").read_bytes())
    spec = dict(
        design_sha256=book["design_sha256"],
        lock=locked["validation_lock"],
        files={n: digest_file(root / (n + ".csv")) for n in ("profiles", "intervals")},
    )
    plan = dict(
        kind="measurements",
        config=cfg,
        hypothesis="Both approaches produce different forecasts.",
        alternative="Both methods perform equally.",
        test="Check outcomes on the held-out group.",
        limits="Only these plants were tested.",
        data="The observations are synthetic.",
        human_data=False,
    )
    with pytest.raises(ValueError, match="frozen validation"):
        journal.execute(root, "register", path=save(root / "plan.json", plan))
    plan["validation"] = spec
    file = save(root / "plan.json", plan)
    journal.execute(root, "register", path=file)
    out = journal.execute(root, "run", path=file)
    x = out["validation"]["samples"][1]
    assert (x["reversal"], x["budget"], x["interval"]) == ("met", "met", "met")
    assert "New1" not in json.dumps(out)
    assert journal.execute(root, "replay", path=file)["validation"] == out["validation"]
    reg, source, res = journal.analysis.inspect(root, "verify")
    assert "New1" not in json.dumps(source)
    import journal_details

    abstract = journal_details.measurement_summary(cfg, res)["abstract"]
    assert "In New" in abstract and "In Old" not in abstract and "fixed settings" in abstract
    assert "observed summaries" in abstract and "8 joules" in abstract
    import journal_export

    s1 = journal_export.supplement(reg, source, {"queries": [], "works": []}, res, [])
    assert verify.verify(s1)["validation"]["panels"] == 2
    assert s1["verification"]["program"] == "S2_Code.zip"
    assert out["validation_detail"]["tables"] == source["values"]["validation"]["tables"]
    detail = next(x for x in s1["support"] if x["title"] == "Mean absolute errors by fixed setting")
    assert float(detail["rows"][0][3]) == 4.0
    changed = deepcopy(s1)
    changed["validation"]["evidence"][1]["setting_errors"]["Starts"][0][0] += 1
    with pytest.raises(ValueError, match="setting means"):
        verify.verify(changed)
    import journal_reproduce

    assert (
        journal_reproduce.continuous(s1, save(root / "inputs.json", {"sources": cfg["data"]["sources"]}))["files"] == 5
    )
    import subprocess
    import journal_package

    save(root / "S1_File.json", s1)
    (root / "S2_Code.zip").write_bytes(journal_package.validation_code())
    replay = subprocess.run(
        [sys.executable, "-I", "-B", "S2_Code.zip", "S1_File.json", "--inputs", "inputs.json"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert replay.returncode == 0, replay.stderr
    assert json.loads(replay.stdout)["replayed"]["files"] == 5
    s1["validation"]["samples"][1]["reversal"] = "failed"
    with pytest.raises(ValueError):
        verify.verify(s1)
    save(root / "validation.json", dict(design, threshold=9))
    with pytest.raises(ValueError, match="prespecified"):
        journal.execute(root, "replay", path=file)
    save(root / "validation.json", design)
    with (root / "profiles.csv").open("a") as f:
        f.write("\n")
    with pytest.raises(ValueError, match="registered input"):
        journal.execute(root, "replay", path=file)


@pytest.fixture
def scoped_forecasts(study):
    """One power-limited forecast reverses against the incumbent but ties another at the cutoff."""
    import journal_reporting

    root, design, cfg = study
    design["methods"]["Adjusted"] = 2
    anchor = "Expect Fixed minus Starts to be negative on A and B. Check the same signs against Adjusted."
    design["decisions"].append(anchor)
    rules = dict(variant="Adjusted", anchor=anchor, signs={"A": "-", "B": "-"})
    with (root / "profiles.csv").open(newline="", encoding="utf-8") as h:
        rows = list(csv.reader(h))
    rows[0].extend(["Adjusted_1", "Adjusted_2", "Adjusted_cost"])
    for row in rows[1:]:
        # Fixed minus Adjusted has mean zero on A, a failed strict negative prediction.
        row.extend([0, 6, 8] if row[3] == "A" else [6, 0, 8])
    csv_file(root / "profiles.csv", rows)
    locked = journal.execute(root, "plan-validation", path=save(root / "validation.json", design))
    save(root / "inputs.json", {"sources": cfg["data"]["sources"]})
    plan = dict(
        kind="measurements",
        config=cfg,
        hypothesis="The first forecast avoids costly errors.",
        alternative="All strategies have the same error.",
        test="Compare on a second plant.",
        limits="Only two plants were evaluated.",
        data="Synthetic example.",
        human_data=False,
        validation=dict(
            lock=locked["validation_lock"],
            design_sha256=json.loads((root / "journal/validation-plan.json").read_bytes())["design_sha256"],
            files={n: digest_file(root / f"{n}.csv") for n in ("profiles", "intervals")},
        ),
    )
    path = save(root / "plan.json", plan)
    journal.execute(root, "register", path=path)
    journal.execute(root, "run", path=path)
    reg, source, result = journal.analysis.inspect(root, "verify")
    data = journal_reporting.measure(root, design, rules)
    return root, design, data, reg, source, result


def test_report_comparators_signs_and_portable_replay(scoped_forecasts):
    import journal_export
    import journal_package
    import journal_refine
    import journal_reporting as reporting
    import journal_reproduce
    import subprocess

    root, _, data, reg, source, result = scoped_forecasts
    config = save(root / "rules.json", dict(inputs=str(root / "inputs.json"), rules=data["spec"]))
    result = journal.details.describe_intervals(result)
    result = journal_refine.apply(root / "journal", reg, result, "refine", config, None)
    assert result["reporting"] == data
    assert "Adjusted showed a strict reversal against Fixed and none against Smaller" in result["report_view"]["scope"]
    assert "97.5%" in result["tables"][0]["note"]
    with pytest.raises(ValueError, match="once"):
        journal_refine.apply(root / "journal", reg, result, "refine", config, None)
    s1 = journal_export.supplement(reg, source, {"queries": [], "works": []}, result, [])
    assert verify.verify(s1)["reporting"] == dict(directions=8, failed=1, untested=0, comparisons=8)
    decisions = next(t for t in s1["support"] if t["title"] == reporting.DECISIONS)
    assert decisions["rows"][1][-4:] == ["met", "met", "failed", "met"]
    assert decisions["rows"][0][-4:] == ["descriptive"] * 4
    assert journal_reproduce.continuous(s1, root / "inputs.json")["primary_samples"] == 2
    save(root / "S1_File.json", s1)
    (root / "S2_Code.zip").write_bytes(journal_package.validation_code())
    check = subprocess.run(
        [sys.executable, "-I", "-B", "S2_Code.zip", "S1_File.json", "--inputs", "inputs.json"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    assert check.returncode == 0, check.stderr
    assert json.loads(check.stdout)["reporting"]["failed"] == 1
    for key in (reporting.DECISIONS, reporting.DIRECTIONS, reporting.SCOPE):
        changed = deepcopy(s1)
        rows = next(t for t in changed["support"] if t["title"] == key)["rows"]
        if key == reporting.DECISIONS:
            rows[-1].pop()  # Retain the original three decisions and remove one new prediction.
        else:
            rows.pop()
        with pytest.raises(ValueError, match="Directional"):
            verify.verify(changed)
    changed = deepcopy(s1)
    changed["report_view"]["scope"] = "Every ranking reverses."
    with pytest.raises(ValueError, match="scope"):
        verify.verify(changed)
    changed = deepcopy(s1)
    changed["measurements"][0]["note"] = "All intervals are 95%."
    with pytest.raises(ValueError, match="interval family"):
        verify.verify(changed)
    changed = deepcopy(s1)
    changed["reporting"]["matched"][-1][-1] *= -1
    with pytest.raises(ValueError, match="case-level"):
        journal_reproduce.continuous(changed, root / "inputs.json")


def test_report_anchors_and_missing_cells(scoped_forecasts):
    import journal_reporting as reporting

    root, design, data, _, _, result = scoped_forecasts
    for change in ({"signs": {"A": "+"}}, {"anchor": "New rule after inspection"}, {"variant": "Fixed"}):
        with pytest.raises(ValueError):
            reporting.measure(root, design, dict(data["spec"], **change))
    with (root / "profiles.csv").open(encoding="utf-8", newline="") as h:
        rows = list(csv.reader(h))
    for row in rows[1:]:
        row[4] = row[3]  # Disjoint matching strata, despite enough overall cases.
    csv_file(root / "profiles.csv", rows)
    unpaired = reporting.measure(root, design, data["spec"])
    assert all(row[-3:] == [0, 0, None] for row in unpaired["matched"])
    broken = deepcopy(result)
    target = next(t for t in broken["supplement"] if t["title"] == "Matched sign diagnostics")
    with pytest.raises(ValueError, match="matched cell"):
        reporting.attach(broken, unpaired)
    for row in target["rows"]:
        row[2:] = ["0", "0", "NA"]
    fresh = reporting.attach(broken, unpaired)
    decisions = next(t for t in fresh["supplement"] if t["title"] == reporting.DECISIONS)
    assert decisions["rows"][1][-4:] == ["untested"] * 4
    assert len(reporting.attach(fresh, unpaired)["supplement"]) == len(fresh["supplement"])


def test_report_binding_and_interval_labels(scoped_forecasts):
    import journal_reporting as reporting

    _, _, data, _, _, result = scoped_forecasts
    view = reporting.attach(result, data)["report_view"]
    prose = dict(implication="We tested both methods. {{scope}}", conclusion="{{scope}}", reading=["Short reading."])
    rendered, issues = reporting.bind(prose, view)
    assert not issues and "Adjusted" in rendered["implication"] and "Smaller" in rendered["conclusion"]
    assert "{{scope}}" not in str(rendered)
    assert reporting.bind(dict(prose, reading=["We removed the reversal."]), view)[1]
    assert reporting.bind(dict(prose, implication="All comparisons agree."), view)[1]
    assert reporting.bind(dict(prose, conclusion="{{scope}} {{scope}}"), view)[1]
    assert "pointwise" in reporting.interval_note(1)
    for count, pct in ((2, "97.5%"), (5, "99%"), (10, "99.5%")):
        note = reporting.interval_note(count)
        assert pct in note and "95% family" in note and "pointwise 95%" in note
    with pytest.raises(ValueError):
        reporting.interval_note(0)


def test_carry_reviewed_study_without_leaking_feedback(scoped_forecasts, monkeypatch):
    root, _, reporting, _, _, result = scoped_forecasts
    # Isolate the workflow from actual paper searches and model accounts.
    save(root / "journal/evidence.json", {})
    monkeypatch.setattr(journal.literature, "bind", lambda *_: dict(works=[], queries=[]))
    review = dict(
        verdict="minor_revision",
        assessment="private earlier verdict",
        evidence="ok",
        scientific_contribution="limited",
        reproducibility="ok",
        limitations="limited",
        required=[dict(location="Abstract", problem="prior private issue", change="Narrow the claim.")],
    )
    n = len(result["tables"])
    draft = dict(
        title="Equipment errors",
        short="Forecasts",
        opening="We tested two facilities.",
        implication="Results depend on the schedule.",
        introduction=["Which forecast avoids errors?"],
        methods=["We used two procedures."],
        reading=["We found a difference."] * n,
        discussion=["Schedules matter."],
        limitations=["Few facilities."],
        conclusion="Check each facility.",
    )
    audit = dict(evidence="internal note", calculations="ok", language="ok", issues=[])
    answers = [
        draft,
        dict(audit, experiment="sign"),
        dict(draft, reading=draft["reading"] + ["Signs differed."]),
        audit,
        review,
        dict(review, assessment="new decision", verdict="accept", required=[]),
    ]
    packets = []

    def request(packet, *args, **kwargs):
        packets.append(packet)
        return answers.pop(0)

    monkeypatch.setattr(journal.model, "request", request)

    def step(path, stage):
        before = journal.execute(path, "verify", preview=True)
        assert before["next_stage"] == stage, before["errors"]
        return journal.execute(path, stage, consent=before["token"])

    for stage in ("write", "audit", "revise", "check", "review"):
        step(root, stage)
    old = journal.execute(root, "export")
    assert old["review"]["verdict"] == "minor_revision" and old["requests"] == 5
    child = root.parent / "new"
    child.mkdir()
    save(child / "research.json", json.loads((root / "research.json").read_bytes()))
    plan = save(
        child / "amend.json", dict(previous=str(root), inputs=str(root / "inputs.json"), rules=reporting["spec"])
    )
    before = journal.execute(child, "refine", path=plan)
    assert before["next_stage"] == "correct" and before["previous_requests"] == 5
    with pytest.raises(ValueError):
        journal.execute(child, "review", consent="unapproved")
    edits = [dict(field=k, before=draft[k], after="{{scope}}") for k in ("implication", "conclusion")]
    modified = journal.execute(child, "correct", path=save(child / "edit.json", edits))
    assert "Adjusted" in modified["article"] and "{{scope}}" not in modified["article"]
    step(child, "review")
    new = journal.execute(child, "export")
    payload = json.loads(packets[-1].split("EVIDENCE JSON\n")[1])
    assert new["refined"] and new["parent_article"] == old["reviewed_hash"] != new["reviewed_hash"]
    assert new["accepted_as_written"] and new["requests"] == 1 and not answers
    assert not any(
        private in packets[-1] for private in ("prior private", "private earlier", "internal note", str(root))
    )
    assert payload["manuscript"] == new["article"] and journal.execute(root, "verify")["files"] == old["files"]
    with pytest.raises(ValueError):
        journal.execute(child, "correct", path=child / "edit.json")
    (root / "journal/paper.md").write_text("modified", encoding="utf-8")
    with pytest.raises(ValueError, match="Edited file"):
        journal.execute(child, "verify")
    assert len(packets) == 6


def test_network_and_calendar_are_separate_from_identifier_overlap(study):
    _, spec, _ = study
    old, new = spec["cohorts"]
    for field, val in [("network", "plant a "), ("units", [" OLD2", "b"])]:
        copy = deepcopy(spec)
        copy["cohorts"][1][field] = val
        with pytest.raises(ValueError):
            validation.design(copy)
    new.update(start=old["start"], end=old["end"])
    with pytest.raises(ValueError, match="overlap"):
        validation.design(spec)


def test_observation_pairs_and_costs(study):
    root, spec, config = study
    spec["minimum_events"] = 10
    result = trials.assess(root, config, spec)
    assert result["samples"][0]["interval"] == "untested"
    assert result["samples"][1]["reversal"] == "untested"
    spec["budget"]["limit"] = 7
    with pytest.raises(ValueError, match="over budget"):
        trials.assess(root, config, spec)
    spec["budget"]["limit"] = 8
    path = root / "New.csv"
    path.write_text(path.read_text(encoding="utf-8").replace("New1,Fixed,5", "New1,Fixed,1"), encoding="utf-8")
    with pytest.raises(ValueError, match="matched measurement"):
        trials.assess(root, config, spec)


def test_exploration_keeps_frozen_cases_and_separate_code(study):
    root, _, _ = study
    digest = digest_file(root / "profiles.csv")
    plan = dict(validation={"files": {"profiles": digest}}, exhibits=dict(artifacts={"S3_Main.py": "a" * 64}))
    code = root / "S6_Extra.py"
    code.write_text("raise RuntimeError('Never run provided code')", encoding="utf8")
    extra = dict(
        profiles=digest,
        artifacts={code.name: digest_file(code)},
        methods=["Check another setting."],
        description="Supplemental calculation.",
        tables=[journal.table("Later", ["A"], [[3]], "A count.")],
    )
    journal.exploratory(root, plan, extra, ["Earlier"])
    with pytest.raises(ValueError, match="separate files"):
        journal.exploratory(root, plan, dict(extra, profiles="b" * 64), [])
    with pytest.raises(ValueError, match="distinct names"):
        journal.exploratory(root, plan, extra, ["Later"])
    code.write_text("changed", encoding="utf8")
    with pytest.raises(ValueError, match="reproduction file"):
        journal.exploratory(root, plan, extra, [])


def test_omissions_reconcile_all_fixed_counts_and_strict_ties(study):
    root, design, cfg = study
    v = trials.report(trials.assess(root, cfg, design))
    detail = journal.table(
        "Removed shifts",
        ["Sample", "Shift removed", "Remaining", "Mean first", "Fixed", "S1", "S2"],
        [["New", "Morning", 2, 0, 1, 1, 1], ["New", "Evening", 2, 0, 0, 1, 1]],
        "By work shift.",
    )
    brief = journal.table(
        "Summary",
        ["Sample", "Omitted", "Groups", "Persist", "Min", "Max"],
        [["New", "Shift", 2, 0, 0, 0]],
        "Strict comparisons.",
    )
    assert verify.omission_checks(v, [detail, brief]) == brief["rows"]
    brief["rows"][0][-1] = "1"
    with pytest.raises(ValueError, match="summary"):
        verify.omission_checks(v, [detail, brief])
    detail["rows"][0][-1] = "2"
    with pytest.raises(ValueError, match="sum to full counts"):
        verify.omission_checks(v, [detail])


def test_pdf_option_spelling_and_existing_edition():
    from journal_export import latex

    blocks = [("p", "Run python a.py --raw data --dry-run to check the A--B comparison.")]
    formatted = latex(blocks)
    assert r"\mbox{\texttt{-{}-raw}}" in formatted
    assert r"\texttt{-{}-dry-run}" in formatted
    assert "A--B" in formatted and "--raw data" in latex(blocks, literal_options=False)


def test_two_distinct_body_locations_required():
    doi = "10.0000/example"
    docs = [dict(doi=doi, document=dict(page_hashes=["a", "b", "c"], passages=[{"page": 1}, {"page": 2}]))]
    with pytest.raises(ValueError, match="body pages"):
        validation.literature(dict(prior_work=[doi]), docs)
    docs[0]["document"]["passages"].append({"page": 3})
    validation.literature(dict(prior_work=[doi]), docs)
    r = dict(
        doi=doi,
        pages=[2, 4],
        shared="Assessing request errors by event",
        difference="An additional budget is evaluated.",
    )
    with pytest.raises(ValueError):
        validation.compare_texts({"comparisons": [r]}, [doi], docs)
    r["pages"] = [2, 3]
    validation.compare_texts({"comparisons": [r]}, [doi], docs)
    assert not study_fulltext.has_bibliography(["Title", "Literatura citada 1. Nothing here"])
    assert study_fulltext.has_bibliography(["Title", "LITERATURA CITADA 1. A 1940. 2. B 1950. 3 . C 1960."])


def test_bounds_by_enumeration():
    np = pytest.importorskip("numpy")
    from retained_series import count_bounds, rounded_bounds

    for size in (3, 4, 5):
        for attained in (False, True):
            for q in (-1, 0, 1):
                rows = []
                for m in range(-2, 3):
                    for M in range(m, 3):
                        obs = list(combinations_with_replacement(range(m, M + 1), size))
                        for mean in range(-3, 4):
                            truth = {
                                sum(x < q for x in arr)
                                for arr in obs
                                if ((sum(arr) + size // 2) // size == mean)
                                and (not attained or (min(arr) == m and max(arr) == M))
                            }
                            rows.append((m, M, mean, truth))
                v = np.array([r[:3] for r in rows])
                lo, hi, valid = rounded_bounds(*v.T, size=size, cutoff=q, attained=attained)
                for (_, _, _, truth), left, right, ok in zip(rows, lo, hi, valid, strict=True):
                    assert (set(range(left, right + 1)) if ok else set()) == truth
    with pytest.raises(ValueError):
        count_bounds(1, 2, 3.2, 4, size=2)


def test_codec_saves_actual_bytes_without_cutoff_and_discloses_fallback():
    np = pytest.importorskip("numpy")
    from retained_series import BlockCodec, interpolate

    codec = BlockCodec(size=6, bound=100, gap_bits=2, width=4)
    x = np.array([[-100, -50, 0, 25, 50, 100], [99, 98, 99, 97, 100, 99], [-100] * 6, [100] * 6])
    blob = codec.encode(x)
    assert len(blob) == 16 and blob == codec.encode(x[:, ::-1])
    tag, y, low, high, total = codec.decode(blob)
    assert tag.tolist() == [True, False, False, False]
    assert np.array_equal(y, np.sort(x[1:], axis=-1))
    assert (low[0], high[0], total[0]) == (-100, 100, 25)
    assert codec.counts(blob, 100)[1:].tolist() == [5, 6, 0]
    assert interpolate([[1, 5]], 2, 1).tolist() == [[2, 2, 6, 10]]
    with pytest.raises(ValueError):
        BlockCodec(size=8, bound=100, gap_bits=4, width=3)
    with pytest.raises(ValueError):
        codec.encode(x + 1)


def test_extended_gap_competitor_fits_its_cost_and_respects_all_three_modes():
    np = pytest.importorskip("numpy")
    from retained_gaps import EscapeCodec

    enc = EscapeCodec(12, 1000, 3, 6, 6)
    x = np.array(
        [
            [2] * 12,
            [0] * 6 + [8] * 6,
            [0] * 4 + [66] * 4 + [70] * 4,
            [0] * 6 + [67] * 6,
            [0] * 3 + [3] * 3 + [6] * 3 + [14] * 3,
            [-1000] * 11 + [1000],
        ]
    )
    raw = enc.encode(x[:, ::-1])
    assert len(raw) == 36 and [v >> 6 for v in raw[5::6]] == [0, 1, 1, 2, 2, 2]
    tag, z, lo, hi, total = enc.decode(raw)
    assert np.array_equal(z, x[~tag])
    assert np.array_equal(np.stack([lo, hi, total]), np.stack([x[tag].min(1), x[tag].max(1), x[tag].sum(1)]))
    for threshold in (-1000, 0, 3, 8, 9, 42, 70, 1001):
        assert np.array_equal(enc.counts(raw, threshold)[~tag], (z < threshold).sum(1))
    with pytest.raises(ValueError, match="mode"):
        enc.decode(bytes([255] * 6))
    with pytest.raises(ValueError, match="room"):
        EscapeCodec(12, 1000, 3, 6, 14)

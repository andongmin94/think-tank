"""Defects from the validate-pyproject and tomlkit runs of 2026-12-18, both finished by a second agent."""
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _prepared_checks as prepared
from editorial_checks import _names_printed
import research_workspace as workspace
import submission_support as support
from _handover import hand_over


@pytest.mark.parametrize("text,parts", [
    ("It keeps CR LF. tomlkit's API writes LF.", 2),
    ("Python 3.13. uv converts it.", 2),
    ("The call `f()`. pip then fails.", 2),
    ("**Setup.** The runs used one machine.", 2),
    ("*Setup.* The runs used one machine.", 2),
    ("See e.g. foo and etc. bar, approx. three.", 1),
    ("Kort et al. studied it in Fig. 2 and Sec. three.", 1),
    ("J. smith wrote it.", 1)])
def test_sentences_that_open_with_a_lowercase_name_or_follow_a_label_are_split(text, parts):
    assert len(workspace.SENTENCE_END.split(text)) == parts


def test_one_rewritten_sentence_may_recheck_several_findings(tmp_path):
    record, paper = tmp_path / "v.json", tmp_path / "paper.md"
    paper.write_text("# T\n\nThe tool accepts both forms in every run.\n", encoding="utf-8")
    entries = [{"id": "V1", "claim": "a", "verdict": "partly", "resolution": "fixed: merged"},
               {"id": "V2", "claim": "b", "verdict": "wrong", "resolution": "fixed: merged"},
               {"id": "R1", "claim": "The tool accepts both forms in every run.", "verdict": "correct", "rechecks": ["V1", "V2"],
                "manuscript_quote": "The tool accepts both forms in every run."}]
    record.write_text(json.dumps(entries), encoding="utf-8")
    rows = [{"source": record, "path": "v.json"}]
    assert support._verification_findings(rows, [{"source": paper, "path": "paper.md"}])["open"] == []
    record.write_text(json.dumps([*entries[:2], {**entries[2], "rechecks": ["V1", "V9"]}]), encoding="utf-8")
    with pytest.raises(ValueError, match="unknown entry"):
        support._verification_findings(rows, [{"source": paper, "path": "paper.md"}])


def test_a_bold_keywords_label_is_named_in_the_finding():
    draft = "# T\n\n## Abstract\n\n" + " ".join(["word"] * 200) + "\n\n**Keywords:** a; b; c; d\n\n## Introduction\n\nBody.\n"
    item = next(i for i in prepared.validate_prepared(draft, "emse")["items"] if i["id"] == "keywords")
    assert item["status"] == "failed" and "plain 'Keywords:' line" in item["reason"]


@pytest.fixture
def study(tmp_path):
    root = tmp_path / "work"
    for name in ("paper.md", "source-snapshot/sources/a.py", "measurement/run.py", "measurement/sample-run/run.json",
                 "design/study-design.md", "design/design-review.json", "design/power.py", "design/power.txt",
                 "checks/claims-to-verify.json"):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
    return root


def test_a_measurement_folder_goes_to_every_reader(study, tmp_path):
    """tomlkit run: measurement/ (singular) was left out, and 135 of 192 claims cited it."""
    for role in ("challenger", "reviewer"):
        assert "measurement" in hand_over(study, role, tmp_path / role)["copied"]
    assert "measurement" in hand_over(study, "verifier", tmp_path / "v", claims="checks/claims-to-verify.json")["copied"]


def test_a_power_calculation_may_be_given_but_not_the_design_text(study, tmp_path):
    """tomlkit run: the challenger is asked whether the test is large enough, and a claim rested on power.txt."""
    result = hand_over(study, "verifier", tmp_path / "v", claims="checks/claims-to-verify.json",
                       include=["design/power.py", "design/power.txt"])
    assert (tmp_path / "v/design/power.txt").is_file() and not (tmp_path / "v/design/study-design.md").exists()
    assert hand_over(study, "challenger", tmp_path / "c", include=["design/power.txt"])["file_count"] >= 2
    for role, extra in (("verifier", {"claims": "checks/claims-to-verify.json"}), ("challenger", {})):
        for name in ("design", "design/design-review.json", "design/study-design.md"):
            if role == "challenger" and name == "design/study-design.md":
                continue
            with pytest.raises(ValueError, match="does not get"):
                hand_over(study, role, tmp_path / f"{role}-{name.replace('/', '-')}", include=[name], **extra)
    assert result["role"] == "verifier"


def test_a_file_selected_twice_is_named(tmp_path):
    (tmp_path / "notes.md").write_text("x", encoding="utf-8")
    plan = {"venue_id": "emse", "title": "T", "files": [{"role": "notes", "path": "notes.md"}, {"role": "witness", "path": "notes.md"}]}
    (tmp_path.parent / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    with pytest.raises(ValueError, match="notes.md is selected twice"):
        support.prepare_bundle(tmp_path.parent / "plan.json", tmp_path, tmp_path.parent / (tmp_path.name + "-bundle"))


def test_snapshots_of_other_releases_go_to_every_reader(study, tmp_path):
    """filelock run: snapshots/ held the code of eleven releases and no reader got it by default."""
    path = study / "snapshots/3.20.3/sources/a.py"
    path.parent.mkdir(parents=True)
    path.write_text("x", encoding="utf-8")
    for role, extra in (("challenger", {}), ("reviewer", {}), ("verifier", {"claims": "checks/claims-to-verify.json"})):
        assert "snapshots" in hand_over(study, role, tmp_path / f"s-{role}", **extra)["copied"]


@pytest.mark.parametrize("text, count", [
    ("Table 2 supports the step only in part. 3.29.5, which rechecks, ran.", 2),
    ("It failed in 2015. 24 issues followed.", 2),
    ("See Fig. 3 and No. 5, approx. 12 in Jan. 5 by Smith et al. 2020.", 1),
    ("See Figs. 2 and 3, cf. 4, p. 9, pp. 10.", 1),
    ("Table 2. 5 runs each.", 1),
])
def test_a_sentence_may_open_with_a_version_number(text, count):
    """filelock run: "in part. 3.29.5, which …" was one sentence, and the author reworded it to pass."""
    assert len(workspace.SENTENCE_END.split(text)) == count


@pytest.mark.parametrize("text, new", [
    ("He also compares one novel with the Linux kernel.", False),
    ("The corpus holds a novel and a manual.", False),
    ("We present a novel method.", True),
    ("The idea is novel.", True),
    ("It is a novel and simple method.", True),
    ("The novelty lies in the order.", True),
])
def test_a_book_is_no_claim_of_novelty(text, new):
    """diff-match-patch run: "one novel with the Linux kernel" asked for a novelty entry nobody could write."""
    assert bool(workspace.NOVELTY.search(text)) is new


def _ledger(root, source, quote, line):
    (root / "paper.md").write_text("# T\n\nThe tool writes 3 files.\n", encoding="utf-8")
    (root / "s.txt").write_bytes(source)
    (root / "claims.json").write_text(json.dumps({"manuscript": "paper.md", "claims": [{
        "id": "C1", "kind": "observed_static", "claim": "It writes 3 files.", "manuscript_quote": "The tool writes 3 files.",
        "sources": [{"path": "s.txt", "start_line": line, "end_line": line, "quote": quote}]}]}), encoding="utf-8")


def test_line_numbers_agree_with_an_editor_after_a_form_feed(tmp_path):
    """diff-match-patch run: text taken from a PDF has form feeds, and every later line was off."""
    _ledger(tmp_path, b"one\n\x0ctwo\r\nwrites 3 files\n", "writes 3 files", 3)
    report = workspace.evidence(tmp_path, tmp_path / "claims.json", tmp_path / "out")
    claim = json.loads((tmp_path / "out/evidence.json").read_text(encoding="utf-8"))["claims"][0]
    assert claim["issues"] == [] and report


def test_a_source_that_is_not_utf8_is_named(tmp_path):
    _ledger(tmp_path, b"Schulthei\xdf writes 3 files\n", "writes 3 files", 1)
    with pytest.raises(ValueError, match="s.txt is not UTF-8"):
        workspace.evidence(tmp_path, tmp_path / "claims.json", tmp_path / "out")


def test_the_reviewer_is_not_told_to_include_a_refused_file(study, tmp_path):
    assert "power" not in hand_over(study, "reviewer", tmp_path / "r")["note"]
    assert "power" in hand_over(study, "challenger", tmp_path / "c")["note"]


@pytest.mark.parametrize("authors, entry, printed", [
    ("{Google}", "[1] Google, diff-match-patch, 2019.", True),
    ("Fraser, Neil", "[4] N. Fraser, Fuzzy Patch, 2006.", True),
    ("Fraser, Neil", "[4] Neil Fraser, Fuzzy Patch, 2006.", True),
    ("Schultheiß, Alexander and Boll, Alexander", "[5] A. Schultheiß, A. Boll, Decades, 2026.", True),
    ("Schultheiß, Alexander and Boll, Alexander", "[5] A. Schultheiß, et al., Decades, 2026.", True),
    ("Fraser, Neil", "[4] J. Frazer, Fuzzy Patch, 2006.", False),
    ("Fraser, Neil", "[4] P. Fraser, Fuzzy Patch, 2006.", False),
    ("{Google}", "[1] Microsoft, diff-match-patch, 2019.", False),
])
def test_bibtex_names_are_compared_as_names(authors, entry, printed):
    """diff-match-patch run: all nine references were reported, because braces and name order were compared literally."""
    assert _names_printed([authors], entry) is printed

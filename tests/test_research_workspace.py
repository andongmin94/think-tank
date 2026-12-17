"""Observable portable-note preservation and exact binding behavior."""

import hashlib
import importlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
notes = importlib.import_module("research_workspace")


def json_file(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.fixture
def materials(tmp_path):
    root = tmp_path / "research"
    root.mkdir()
    (root / "article.md").write_text("# A decision\n\nThe unchanged claim survives. [1]\n", encoding="utf-8")
    (root / "source.txt").write_text("first\nclaim survives\nthird\n", encoding="utf-8")
    (root / "unused.txt").write_text("not selected", encoding="utf-8")
    return root


def state(root, tmp_path):
    return json_file(tmp_path / "state.json", {"project": "Example", "question": "What survives?",
                     "decisions": ["Use a static claim"], "next_steps": ["Read retained comparison"],
                     "constraints": ["Do not execute"], "historical_counts": {"calls": 19, "unknown": None},
                     "files": ["article.md", "source.txt"]})


def test_checkpoint_portable_and_verbatim_without_modifying_materials(materials, tmp_path):
    original = {p.name: p.read_bytes() for p in materials.iterdir()}
    output = tmp_path / "snapshot"
    assert notes.checkpoint(materials, state(materials, tmp_path), output)["material_count"] == 2
    assert not (output / "materials/unused.txt").exists()
    moved = tmp_path / "other-pc/snapshot"
    moved.parent.mkdir()
    shutil.move(str(output), moved)
    shutil.move(str(materials), tmp_path / "original-now-unavailable")
    result = notes.resume(moved)
    assert result["verified"]
    assert result["notes"]["historical_counts"] == {"calls": 19, "unknown": None}
    assert result["notes"]["next_steps"] == ["Read retained comparison"]
    before = {p.relative_to(moved): p.read_bytes() for p in moved.rglob("*") if p.is_file()}
    notes.resume(moved)
    assert before == {p.relative_to(moved): p.read_bytes() for p in moved.rglob("*") if p.is_file()}
    assert original == {p.name: p.read_bytes() for p in (tmp_path / "original-now-unavailable").iterdir()}


def test_checkpoint_refuses_existing_or_nested_output(materials, tmp_path):
    payload = state(materials, tmp_path)
    with pytest.raises(ValueError, match="separate trees"):
        notes.checkpoint(materials, payload, materials / "snapshot")
    output = tmp_path / "snapshot"
    output.mkdir()
    (output / "keep.txt").write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        notes.checkpoint(materials, payload, output)
    assert (output / "keep.txt").read_bytes() == b"keep"


@pytest.mark.parametrize("name", ["../outside", "/absolute", "C:/outside", "a\\b", "a/../b", "./source.txt", "a//b"])
def test_unsafe_material_paths_rejected(materials, tmp_path, name):
    payload = state(materials, tmp_path)
    data = json.loads(payload.read_text(encoding="utf-8"))
    data["files"] = [name]
    json_file(payload, data)
    with pytest.raises(ValueError):
        notes.checkpoint(materials, payload, tmp_path / "snapshot")


def test_resume_detects_material_corruption(materials, tmp_path):
    output = tmp_path / "snapshot"
    notes.checkpoint(materials, state(materials, tmp_path), output)
    (output / "materials/source.txt").write_text("changed", encoding="utf-8")
    result = notes.resume(output)
    assert not result["verified"]
    assert result["issues"] == [{"path": "materials/source.txt", "status": "changed"}]


@pytest.mark.parametrize("extra_name", ["unlisted.txt", "Source.txt"])
def test_resume_reports_unlisted_files_without_rewriting(materials, tmp_path, extra_name):
    output = tmp_path / "snapshot"
    notes.checkpoint(materials, state(materials, tmp_path), output)
    extra = output / "materials" / extra_name
    if extra_name == "Source.txt" and extra.exists():
        pytest.skip("Filesystem does not distinguish source.txt from Source.txt")
    before = {path: path.read_bytes() for root in (materials, output) for path in root.rglob("*") if path.is_file()}
    extra.write_bytes(b"not part of the supplied research")
    result = notes.resume(output)
    assert not result["verified"]
    assert result["issues"] == [{"path": "materials/" + extra_name, "status": "unlisted"}]
    assert all(path.read_bytes() == data for path, data in before.items())
    assert extra.read_bytes() == b"not part of the supplied research"


def ledger(materials, tmp_path):
    return json_file(tmp_path / "ledger.json", {"manuscript": "article.md", "claims": [
        {"id": "C1", "claim": "Recorded condition survives", "kind": "observed_static",
         "manuscript_quote": "The unchanged claim survives.", "sources": [
             {"path": "source.txt", "start_line": 2, "end_line": 2, "quote": "claim survives",
              "sha256": hashlib.sha256((materials / "source.txt").read_bytes()).hexdigest()}]}]})


def test_evidence_checks_exact_witness_without_claiming_truth(materials, tmp_path):
    before = {p.name: p.read_bytes() for p in materials.iterdir()}
    output = tmp_path / "evidence"
    assert notes.evidence(materials, ledger(materials, tmp_path), output)["bindings_match"]
    report = json.loads((output / "evidence.json").read_text(encoding="utf-8"))
    assert "do not establish claim truth" in report["scope"]
    assert before == {p.name: p.read_bytes() for p in materials.iterdir()}
    assert (output / "manifest.json").is_file()
    assert report["manuscript_sha256"] in (output / "evidence.md").read_text(encoding="utf-8")


def test_evidence_rejects_file_replaced_after_reading_its_anchor(materials, tmp_path, monkeypatch):
    """A located old quote must never be bound to replacement manuscript bytes."""
    manuscript = materials / "article.md"
    payload = ledger(materials, tmp_path)
    original_bytes, original_text = Path.read_bytes, Path.read_text

    def swap_bytes(path):
        data = original_bytes(path)
        if path == manuscript:
            manuscript.write_bytes(b"# Replacement without the anchored claim\n")
        return data

    def swap_text(path, *args, **kwargs):
        data = original_text(path, *args, **kwargs)
        if path == manuscript:
            manuscript.write_bytes(b"# Replacement without the anchored claim\n")
        return data

    monkeypatch.setattr(Path, "read_bytes", swap_bytes)
    monkeypatch.setattr(Path, "read_text", swap_text)
    with pytest.raises(ValueError, match="Manuscript changed"):
        notes.evidence(materials, payload, tmp_path / "must-not-approve")
    assert not (tmp_path / "must-not-approve").exists()


@pytest.mark.parametrize("initially_missing", [False, True])
def test_evidence_rechecks_earlier_sources_after_later_witnesses(materials, tmp_path, monkeypatch, initially_missing):
    """A report must describe one source snapshot, including files initially absent."""
    payload = ledger(materials, tmp_path)
    value = json.loads(payload.read_text(encoding="utf-8"))
    first = materials / "source.txt"
    later = materials / "later.txt"
    later.write_bytes(b"later witness\n")
    value["claims"][0]["sources"].append({"path": later.name, "start_line": 1,
                                         "end_line": 1, "quote": "later witness"})
    json_file(payload, value)
    if initially_missing:
        first.unlink()
    original_read = Path.read_bytes

    def change_earlier_source(path):
        data = original_read(path)
        if path == later:
            first.write_bytes(b"replacement without the retained witness\n")
        return data

    monkeypatch.setattr(Path, "read_bytes", change_earlier_source)
    with pytest.raises(ValueError, match="Evidence source changed"):
        notes.evidence(materials, payload, tmp_path / "must-not-approve")
    assert not (tmp_path / "must-not-approve").exists()


def test_evidence_reuses_one_source_snapshot_for_multiple_witnesses(materials, tmp_path, monkeypatch):
    payload = ledger(materials, tmp_path)
    value = json.loads(payload.read_text(encoding="utf-8"))
    first_claim = value["claims"][0]
    second = {**first_claim, "id": "C2", "sources": [{**first_claim["sources"][0],
              "start_line": 3, "end_line": 3, "quote": "third"}]}
    value["claims"].append(second)
    json_file(payload, value)
    source = materials / "source.txt"
    original_read, reads = Path.read_bytes, []

    def observe_source_reads(path):
        if path == source:
            reads.append(path)
        return original_read(path)

    monkeypatch.setattr(Path, "read_bytes", observe_source_reads)
    output = tmp_path / "evidence"
    assert notes.evidence(materials, payload, output)["bindings_match"]
    report = json.loads((output / "evidence.json").read_text(encoding="utf-8"))
    assert reads == [source]
    assert len({claim["sources"][0]["observed_sha256"] for claim in report["claims"]}) == 1
    assert [claim["sources"][0]["quote"] for claim in report["claims"]] == ["claim survives", "third"]


@pytest.mark.parametrize("change,issue", [("quote", "source_quote_mismatch"), ("sha256", "source_hash_mismatch"), ("anchor", "manuscript_quote_not_found"), ("missing", "missing_source")])
def test_evidence_retains_mismatches_instead_of_approving(materials, tmp_path, change, issue):
    payload = ledger(materials, tmp_path)
    data = json.loads(payload.read_text(encoding="utf-8"))
    item = data["claims"][0]
    if change == "quote":
        item["sources"][0]["quote"] = "invented"
    elif change == "sha256":
        item["sources"][0]["sha256"] = "0" * 64
    elif change == "anchor":
        item["manuscript_quote"] = "never written"
    else:
        item["sources"][0]["path"] = "missing.txt"
    json_file(payload, data)
    output = tmp_path / "evidence"
    assert not notes.evidence(materials, payload, output)["bindings_match"]
    assert issue in json.loads((output / "evidence.json").read_text(encoding="utf-8"))["claims"][0]["issues"]


def test_evidence_rejects_unsafe_source_paths(materials, tmp_path):
    payload = ledger(materials, tmp_path)
    data = json.loads(payload.read_text(encoding="utf-8"))
    data["claims"][0]["sources"][0]["path"] = "../outside"
    json_file(payload, data)
    with pytest.raises(ValueError):
        notes.evidence(materials, payload, tmp_path / "output")


def test_empty_evidence_ledger_is_not_a_success(materials, tmp_path):
    payload = json_file(tmp_path / "ledger.json", {"manuscript": "article.md", "claims": []})
    with pytest.raises(ValueError, match="nonempty"):
        notes.evidence(materials, payload, tmp_path / "output")


def test_compare_reports_exact_text_and_structure(materials, tmp_path):
    before = materials / "article.md"
    after = tmp_path / "new.md"
    after.write_text("# New decision\n\nThe unchanged claim survives. [2]\n\n| A | B |\n| --- | --- |\n| x | y |\n", encoding="utf-8")
    original = before.read_bytes(), after.read_bytes()
    output = tmp_path / "comparison"
    assert not notes.compare(before, after, output)["identical_bytes"]
    report = json.loads((output / "comparison.json").read_text(encoding="utf-8"))
    assert report["before"]["citation_labels"] == ["1"]
    assert report["after"]["citation_labels"] == ["2"]
    assert report["after"]["markdown_table_count"] == 1
    assert "-# A decision" in (output / "changes.diff").read_text(encoding="utf-8")
    assert "+# New decision" in (output / "changes.diff").read_text(encoding="utf-8")
    assert original == (before.read_bytes(), after.read_bytes())


@pytest.mark.parametrize("old,new,hunk", [
    ("old text", "new text",
     "@@ -1 +1 @@\n-old text\n\\ No newline at end of file\n+new text\n\\ No newline at end of file\n"),
    ("same", "same\n", "@@ -1 +1 @@\n-same\n\\ No newline at end of file\n+same\n"),
    ("same\n", "same", "@@ -1 +1 @@\n-same\n+same\n\\ No newline at end of file\n"),
    ("old\nlast", "new\nlast", "@@ -1,2 +1,2 @@\n-old\n+new\n last\n\\ No newline at end of file\n"),
])
def test_compare_preserves_missing_final_newlines(tmp_path, old, new, hunk):
    before, after = tmp_path / "before.md", tmp_path / "after.md"
    before.write_bytes(old.encode("utf-8"))
    after.write_bytes(new.encode("utf-8"))
    original = before.read_bytes(), after.read_bytes()
    output = tmp_path / "comparison"
    assert not notes.compare(before, after, output)["identical_bytes"]
    assert (output / "changes.diff").read_text(encoding="utf-8") == "--- before.md\n+++ after.md\n" + hunk
    assert original == (before.read_bytes(), after.read_bytes())


def test_isolated_copy_cli_has_no_checkout_dependency(materials, tmp_path):
    isolated = tmp_path / "skill/scripts"
    isolated.mkdir(parents=True)
    root = Path(__file__).resolve().parents[1]
    for name in ["research_workspace.py", "_publication_files.py"]:
        shutil.copyfile(root / "scripts" / name, isolated / name)
    payload = state(materials, tmp_path)
    output = tmp_path / "snapshot"
    result = subprocess.run([sys.executable, str(isolated / "research_workspace.py"), "checkpoint",
                             "--root", str(materials), "--state", str(payload), "--output-dir", str(output)],
                            cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["material_count"] == 2


def test_linked_material_is_rejected(materials, tmp_path):
    linked = materials / "linked.txt"
    try:
        linked.symlink_to(materials / "source.txt")
    except OSError:
        pytest.skip("Symlink creation is not available to this Windows account")
    payload = state(materials, tmp_path)
    data = json.loads(payload.read_text(encoding="utf-8"))
    data["files"] = ["linked.txt"]
    json_file(payload, data)
    with pytest.raises(ValueError, match="symlinks"):
        notes.checkpoint(materials, payload, tmp_path / "snapshot")


def test_status_distinguishes_stale_review_missing_output_and_changed_bytes(materials, tmp_path):
    manuscript_hash = hashlib.sha256((materials / "article.md").read_bytes()).hexdigest()
    source_hash = hashlib.sha256((materials / "source.txt").read_bytes()).hexdigest()
    (materials / "review.json").write_text('{"score": 8.11}', encoding="utf-8")
    review_hash = hashlib.sha256((materials / "review.json").read_bytes()).hexdigest()
    payload = json_file(tmp_path / "status.json", {
        "project": "Preserved study", "question": "Which revision was reviewed?",
        "current_manuscript": "article.md", "historical_counts": {"calls": 19, "unknown": None},
        "remaining_tasks": ["Ask the author for the selected affiliation"], "artifacts": [
            {"id": "article", "role": "manuscript", "path": "article.md", "sha256": manuscript_hash},
            {"id": "review", "role": "scientific_review", "path": "review.json", "sha256": review_hash, "manuscript_sha256": "0" * 64},
            {"id": "changed", "role": "evidence", "path": "source.txt", "sha256": "0" * 64, "manuscript_sha256": manuscript_hash},
            {"id": "missing", "role": "pdf", "path": "not-created.pdf", "sha256": "0" * 64, "manuscript_sha256": manuscript_hash},
            {"id": "source", "role": "source", "path": "source.txt", "sha256": source_hash}]})
    original = {p.name: p.read_bytes() for p in materials.iterdir()}
    output = tmp_path / "status-output"
    result = notes.status(materials, payload, output)
    assert result["artifact_counts"] == {"current": 1, "stale": 1, "changed": 1, "missing": 1, "unbound": 1}
    report = json.loads((output / "status.json").read_text(encoding="utf-8"))
    assert report["historical_counts"] == {"calls": 19, "unknown": None}
    assert report["artifacts"][1]["status"] == "stale"
    assert manuscript_hash in (output / "status.md").read_text(encoding="utf-8")
    assert original == {p.name: p.read_bytes() for p in materials.iterdir()}


def test_status_requires_actual_revision_binding_for_a_current_review(materials, tmp_path):
    manuscript_hash = hashlib.sha256((materials / "article.md").read_bytes()).hexdigest()
    payload = {"project": "Study", "question": "Version?", "current_manuscript": "article.md",
               "historical_counts": {}, "remaining_tasks": [], "artifacts": [
                   {"id": "review", "role": "review", "path": "source.txt",
                    "sha256": hashlib.sha256((materials / "source.txt").read_bytes()).hexdigest(),
                    "manuscript_sha256": manuscript_hash}]}
    result = notes.status(materials, json_file(tmp_path / "status.json", payload), tmp_path / "status-output")
    assert result["artifact_counts"]["current"] == 1
    payload["artifacts"][0]["path"] = "../outside"
    with pytest.raises(ValueError, match="remain below"):
        notes.status(materials, json_file(tmp_path / "unsafe.json", payload), tmp_path / "unsafe-output")


def prior_evidence(materials, tmp_path, *, shared=False):
    payload = ledger(materials, tmp_path)
    if shared:
        value = json.loads(payload.read_text(encoding="utf-8"))
        value["claims"].append({**value["claims"][0], "id": "C2", "claim": "Second supported decision"})
        value["claims"].append({"id": "C3", "claim": "Independent source condition", "kind": "source_declared",
                                "manuscript_quote": "The unchanged claim survives.", "sources": [
                                    {"path": "unused.txt", "start_line": 1, "end_line": 1, "quote": "not selected"}]})
        json_file(payload, value)
    output = tmp_path / "prior-evidence"
    notes.evidence(materials, payload, output)
    return output / "evidence.json"


def impact_report(materials, tmp_path, prior, *, name="impact", focus=None, manuscript_name=None):
    output = tmp_path / name
    result = notes.impact(materials, prior, output, focus_path=focus, manuscript_name=manuscript_name)
    return result, json.loads((output / "impact.json").read_text(encoding="utf-8"))


def test_impact_reuses_unchanged_literal_bindings_without_rewriting_notes(materials, tmp_path):
    prior = prior_evidence(materials, tmp_path)
    original = {p: p.read_bytes() for p in [*materials.iterdir(), prior]}
    result, report = impact_report(materials, tmp_path, prior)
    assert result["reusable_binding_claim_count"] == 1
    assert report["review_needed_claim_ids"] == []
    assert report["reusable_binding_claim_ids"] == ["C1"]
    assert report["claims"][0]["sources"][0]["quote_matches"]
    assert report["scientific_review_reassigned"] is False
    assert original == {p: p.read_bytes() for p in original}


@pytest.mark.parametrize("field,value", [
    ("quote", "This sentence never occurred in the source."),
    ("quote", "first\nclaim"),  # runs into the line before the named one
    ("end_line", 999),
])
def test_impact_rechecks_inconsistent_prior_witnesses_with_unchanged_sources(materials, tmp_path, field, value):
    prior = prior_evidence(materials, tmp_path, shared=True)
    recorded = json.loads(prior.read_text(encoding="utf-8"))
    recorded["claims"][0]["sources"][0][field] = value
    json_file(prior, recorded)
    original = {p: p.read_bytes() for p in [*materials.iterdir(), prior]}

    result, report = impact_report(materials, tmp_path, prior)

    assert result["review_needed_claim_count"] == 1
    assert report["review_needed_claim_ids"] == ["C1"]
    assert report["reusable_binding_claim_ids"] == ["C2", "C3"]
    assert report["changed_source_paths"] == report["missing_source_paths"] == []
    assert report["claims"][0]["reasons"] == ["source_quote_mismatch"]
    assert report["claims"][0]["sources"][0]["quote_matches"] is False
    assert report["claims"][1]["sources"][0]["quote_matches"] is True
    assert original == {p: p.read_bytes() for p in original}


def test_impact_shared_source_change_flags_only_its_dependent_claims(materials, tmp_path):
    prior = prior_evidence(materials, tmp_path, shared=True)
    # Even a change outside the original witness can alter its relevant context.
    (materials / "source.txt").write_text("first\nclaim survives\nchanged context\n", encoding="utf-8")
    result, report = impact_report(materials, tmp_path, prior)
    assert result["review_needed_claim_count"] == 2
    assert report["review_needed_claim_ids"] == ["C1", "C2"]
    assert report["reusable_binding_claim_ids"] == ["C3"]
    assert report["changed_source_paths"] == ["source.txt"]
    assert report["claims"][0]["sources"][0]["quote_matches"]
    assert report["claims"][0]["reasons"] == ["source_changed"]


def test_impact_deleted_source_and_removed_article_claim_need_attention(materials, tmp_path):
    prior = prior_evidence(materials, tmp_path, shared=True)
    (materials / "source.txt").unlink()
    (materials / "article.md").write_text("# Revised manuscript without old claim\n", encoding="utf-8")
    _, report = impact_report(materials, tmp_path, prior)
    assert report["missing_source_paths"] == ["source.txt"]
    assert report["manuscript_bytes_changed"]
    assert set(report["review_needed_claim_ids"]) == {"C1", "C2", "C3"}
    assert {"missing_source", "manuscript_quote_not_found"} <= set(report["claims"][0]["reasons"])


def test_impact_retains_reusable_witness_after_unrelated_manuscript_change(materials, tmp_path):
    prior = prior_evidence(materials, tmp_path)
    revised = materials / "current.md"
    revised.write_text((materials / "article.md").read_text(encoding="utf-8") + "\nA revised author note.\n", encoding="utf-8")
    _, report = impact_report(materials, tmp_path, prior, manuscript_name="current.md")
    assert report["manuscript_bytes_changed"]
    assert report["reusable_binding_claim_ids"] == ["C1"]
    assert not report["scientific_review_reassigned"]


def test_impact_explicit_new_question_requires_selected_sources_to_be_reread(materials, tmp_path):
    prior = prior_evidence(materials, tmp_path, shared=True)
    focus = json_file(tmp_path / "focus.json", {"question": "What happens when another consumer remains?",
                      "claim_ids": [], "source_paths": ["source.txt"]})
    _, report = impact_report(materials, tmp_path, prior, focus=focus)
    assert report["changed_source_paths"] == []
    assert report["review_needed_claim_ids"] == ["C1", "C2"]
    assert report["claims"][0]["reasons"] == ["selected_for_new_question"]
    assert report["selected_sources"][0]["requires_reading_for_question"]
    assert report["reusable_binding_claim_ids"] == ["C3"]


def test_impact_source_focus_distinguishes_case_sensitive_paths(materials, tmp_path):
    other_source = materials / "Source.txt"
    if other_source.exists():
        pytest.skip("Filesystem does not distinguish source.txt from Source.txt")
    other_source.write_text("independent witness\n", encoding="utf-8")
    payload = ledger(materials, tmp_path)
    value = json.loads(payload.read_text(encoding="utf-8"))
    value["claims"].append({"id": "C2", "claim": "Independent source condition", "kind": "source_declared",
                            "manuscript_quote": "The unchanged claim survives.", "sources": [
                                {"path": "Source.txt", "start_line": 1, "end_line": 1, "quote": "independent witness"}]})
    json_file(payload, value)
    output = tmp_path / "prior-evidence"
    assert notes.evidence(materials, payload, output)["bindings_match"]
    focus = json_file(tmp_path / "focus.json", {"question": "Revisit the selected source only",
                      "claim_ids": [], "source_paths": ["source.txt"]})
    _, report = impact_report(materials, tmp_path, output / "evidence.json", focus=focus)
    assert report["review_needed_claim_ids"] == ["C1"]
    assert report["claims"][0]["reasons"] == ["selected_for_new_question"]
    assert report["reusable_binding_claim_ids"] == ["C2"]
    assert report["claims"][1]["reasons"] == []


def test_impact_direct_claim_focus_does_not_guess_relevance_for_other_claims(materials, tmp_path):
    prior = prior_evidence(materials, tmp_path, shared=True)
    focus = json_file(tmp_path / "focus.json", {"question": "Can this decision transfer?", "claim_ids": ["C1"], "source_paths": ["new-not-retained.txt"]})
    _, report = impact_report(materials, tmp_path, prior, focus=focus)
    assert report["review_needed_claim_ids"] == ["C1"]
    assert report["selected_sources"] == [{"path": "new-not-retained.txt", "observed_sha256": None, "status": "missing", "requires_reading_for_question": True}]
    assert report["reusable_binding_claim_ids"] == ["C2", "C3"]


def test_impact_prior_unverified_binding_is_not_upgraded_to_reuse(materials, tmp_path):
    payload = ledger(materials, tmp_path)
    value = json.loads(payload.read_text(encoding="utf-8"))
    value["claims"][0]["sources"][0]["sha256"] = "0" * 64
    json_file(payload, value)
    notes.evidence(materials, payload, tmp_path / "prior-evidence")
    _, report = impact_report(materials, tmp_path, tmp_path / "prior-evidence/evidence.json")
    assert not report["reusable_binding_claim_ids"]
    assert "prior_claim_binding_unverified" in report["claims"][0]["reasons"]
    assert "prior_source_binding_unverified" in report["claims"][0]["reasons"]


@pytest.mark.parametrize("focus", [
    {"question": "New", "claim_ids": ["unknown"], "source_paths": []},
    {"question": "New", "claim_ids": [], "source_paths": ["../outside"]},
    {"question": "New", "claim_ids": [], "source_paths": []},
])
def test_impact_rejects_unresolved_or_unsafe_question_focus(materials, tmp_path, focus):
    prior = prior_evidence(materials, tmp_path)
    with pytest.raises(ValueError):
        notes.impact(materials, prior, tmp_path / "invalid", focus_path=json_file(tmp_path / "focus.json", focus))
    assert not (tmp_path / "invalid").exists()


def test_impact_isolated_cli_handles_a_moved_prior_evidence_report(materials, tmp_path):
    prior = prior_evidence(materials, tmp_path)
    isolated = tmp_path / "skill/scripts"
    isolated.mkdir(parents=True)
    root = Path(__file__).resolve().parents[1]
    for name in ["research_workspace.py", "_publication_files.py"]:
        shutil.copy2(root / "scripts" / name, isolated / name)
    moved = tmp_path / "moved-evidence.json"
    shutil.copy2(prior, moved)
    result = subprocess.run([sys.executable, str(isolated / "research_workspace.py"), "impact", "--root", str(materials),
                             "--evidence", str(moved), "--output-dir", str(tmp_path / "cli-impact")],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["reusable_binding_claim_count"] == 1


def test_impact_rejects_source_replaced_during_snapshot(materials, tmp_path, monkeypatch):
    prior = prior_evidence(materials, tmp_path)
    selected = materials / "source.txt"
    original_read = Path.read_bytes
    def replace_after_read(path):
        data = original_read(path)
        if path == selected:
            selected.write_bytes(b"replacement without retained witness\n")
        return data
    monkeypatch.setattr(Path, "read_bytes", replace_after_read)
    with pytest.raises(ValueError, match="Impact source changed"):
        notes.impact(materials, prior, tmp_path / "raced")
    assert not (tmp_path / "raced").exists()


def test_author_interview_statements_have_their_own_evidence_kind(materials, tmp_path):
    (materials / "author-interview.md").write_text(
        "Q: Why reduce the journal?\nA: To reduce complexity; the features were too much.\n", encoding="utf-8")
    (materials / "article.md").write_text("# A decision\n\nWe simplified it to reduce complexity.\n", encoding="utf-8")
    path = json_file(tmp_path / "author-ledger.json", {"manuscript": "article.md", "claims": [
        {"id": "A1", "claim": "The author simplified the journal to reduce complexity", "kind": "author_stated",
         "manuscript_quote": "We simplified it to reduce complexity.", "sources": [
             {"path": "author-interview.md", "start_line": 2, "end_line": 2,
              "quote": "A: To reduce complexity; the features were too much."}]}]})
    assert notes.evidence(materials, path, tmp_path / "author-evidence")["bindings_match"]
    report = json.loads((tmp_path / "author-evidence" / "evidence.json").read_text(encoding="utf-8"))
    assert report["claims"][0]["kind"] == "author_stated"

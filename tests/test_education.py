"""Local education-venue checks, exports, author handoff and receipt integrity."""
import io
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _education
from _education_export import export
from _education_portal import handoff
from _prepared_checks import validate_prepared
from submission_support import prepare_bundle
from think_tank import main

DRAFT = """# Output alignment in practice

## Abstract

This fixture exercises a comparison of feedback systems.

Keywords: practice, feedback, alignment, tasks, testing

## Design

The order is intentional [1–2].

| Type | Value |
|------|------:|
| Line | 1 |

Table: Layout example.

## References

[1] First example.

[2] Second example.
"""


@pytest.mark.parametrize("venue", ["kace", "ieee-tlt"])
def test_skeleton_and_preflight(venue, tmp_path):
    paper = tmp_path / "draft.md"
    args = ["new", str(paper), "--venue", venue]
    assert main(args) == 0 and main(args) == 2
    assert not validate_prepared(paper.read_text(encoding="utf-8"), venue)["prefilter_passed"]
    assert validate_prepared(DRAFT, venue)["prefilter_passed"]
    for bad in ("[2,1]", "[1,3]", "[1]"):
        report = validate_prepared(DRAFT.replace("[1–2]", bad), venue)
        assert not report["prefilter_passed"] and report["fixes"][0]["id"] == "citations"


def test_jams_refuses_unverified_form(monkeypatch, tmp_path):
    target = tmp_path / "review.hwp"
    monkeypatch.setattr(_education, "urlopen", lambda *a, **k: io.BytesIO(b"landing page"))
    with pytest.raises(ValueError, match="differs"):
        _education.download_form(target)
    assert not target.exists()


def test_kace_anonymity_and_english(tmp_path):
    paper = tmp_path / "paper.md"
    for identity in ("Author Name", "소속", "author@example.org"):
        paper.write_text(DRAFT.replace("## Abstract", identity + "\n\n## Abstract"), encoding="utf-8")
        with pytest.raises(ValueError, match="author"):
            export(paper, "kace", tmp_path / "review", docx_only=True)
    assert not validate_prepared(DRAFT.replace("fixture", "국문"), "kace")["prefilter_passed"]


def test_tlt_source(tmp_path):
    paper = tmp_path / "paper.md"
    paper.write_text(DRAFT.replace("## Design", "## 1. Design"), encoding="utf-8")
    result = export(paper, "ieee-tlt", tmp_path / "review", tex_only=True)
    tex = Path(result["tex"])
    source = tex.read_text(encoding="utf-8")
    assert r"\begin{IEEEkeywords}" in source and r"\begin{longtable}" not in source
    assert source.count("Type & Value") == 1 and r"\caption{Layout example.}" in source
    assert r"\section{Design}" in source and r"\begin{table}" in source
    assert r"\section*{References}" in source and not result["submission_ready"]
    assert validate_prepared(DRAFT, "ieee-tlt", tex=tex)["prefilter_passed"]
    tex.write_text(r"\documentclass[conference]{IEEEtran}", encoding="utf-8")
    assert not validate_prepared(DRAFT, "ieee-tlt", tex=tex)["prefilter_passed"]


def test_docx_to_verified_portal_fields(tmp_path, monkeypatch):
    from docx import Document
    from docx.oxml.ns import qn

    root = tmp_path / "article"
    root.mkdir()
    paper = root / "paper.md"
    paper.write_text(DRAFT, encoding="utf-8")
    result = export(paper, "kace", root / "review", docx_only=True)
    doc = Document(result["docx"])
    assert len(doc.sections) == 2 and round(doc.sections[0].page_width.mm) == 190
    assert doc.sections[1]._sectPr.find(qn("w:cols")).get(qn("w:num")) == "2"
    assert not doc.core_properties.author
    plan = root / "bundle-plan.json"
    plan.write_text(json.dumps(dict(venue_id="kace", title="Output alignment in practice", files=[
        dict(role="manuscript", path="paper.md"),
        dict(role="editable_docx", path="review/review.docx"),
        dict(role="conversion_record", path=result["conversion_records"][0])])), encoding="utf-8")
    bundle = tmp_path / "bundle"
    prepare_bundle(plan, root, bundle)
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)
    snapshot = handoff(bundle, source=paper)
    assert not opened and not snapshot["actual_submission_performed"]
    assert snapshot["keywords"].startswith("practice") and "fixture" in snapshot["abstract"]
    with pytest.raises(ValueError, match="matching"):
        handoff(bundle, launch=True, venue="ieee-tlt")
    paper.write_text("later edits", encoding="utf-8")
    with pytest.raises(ValueError, match="active manuscript"):
        handoff(bundle, source=paper, launch=True)
    assert not opened
    handoff(bundle, launch=True)
    assert opened == [_education.PORTALS["kace"]]
    path = Path(handoff(bundle, receipt="TEST-ONLY")["receipt"])
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["upload_sha256"] == snapshot["sha256"] and not record["verified_by_portal"]
    with pytest.raises(FileExistsError):
        handoff(bundle, receipt="SECOND")
    Path(snapshot["upload_file"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="Bundle changed"):
        handoff(bundle, launch=True)
    assert len(opened) == 1

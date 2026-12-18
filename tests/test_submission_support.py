"""Local submission preparation preserves facts, history and explicit scope."""

import importlib
import json
from pathlib import Path
import sys
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
support = importlib.import_module("submission_support")

ARTICLE = """# A shared setting

<!-- think-tank:authors:start -->

Old Author | old@example.org

<!-- think-tank:authors:end -->

## Abstract

A bounded source example.

Keywords: configuration; ownership; cleanup

## Analysis

Alice Research wrote the retained tool. The local claim survives.

## References

[1] A retained source, 2026.

## Author biographies

Old biographical text.
"""


def put(path, value):
    path.write_text(json.dumps(value) if isinstance(value, dict) else value, encoding="utf-8")
    return path


@pytest.fixture
def inputs(tmp_path):
    article = put(tmp_path / "article.md", ARTICLE)
    profile = put(tmp_path / "profile.json", {
        "authors": [
            {"id": "alice", "author": {"display_name": "Alice Research", "affiliation": "Lab A", "email": "alice@example.org", "biography": "Studies software."}, "contributions": ["Writing"]},
            {"id": "bob", "author": {"display_name": "Bob Scientist", "affiliation": "Lab B"}, "contributions": ["Investigation"]}],
        "order": ["bob", "alice"], "corresponding_author": "alice", "funding": None, "conflicts": None})
    return article, profile


def test_explicit_coauthors_order_and_original_preserved(tmp_path, inputs):
    article, profile = inputs
    before = article.read_bytes(), profile.read_bytes()
    result = support.prepare_authors(profile, article, tmp_path / "authors")
    written = (tmp_path / "authors/manuscript.md").read_text(encoding="utf-8")
    assert written.index("Bob Scientist") < written.index("Alice Research")
    assert "Alice Research. Studies software." in written
    assert "Old Author" not in written and "Old biographical text" not in written
    assert "Alice Research wrote the retained tool. The local claim survives." in written
    assert "## References\n\n[1] A retained source, 2026." in written
    assert "bob: email" in result["missing_supplied_fields"]
    assert result["author_confirmation_required"] and not result["author_approval_inferred"]
    assert before == (article.read_bytes(), profile.read_bytes())


def test_anonymous_dedicated_fields_removed_body_match_reported(tmp_path, inputs):
    article, profile = inputs
    result = support.prepare_authors(profile, article, tmp_path / "new", anonymous=True)
    text = (tmp_path / "new/anonymous.md").read_text(encoding="utf-8")
    assert "Old Author" not in text and "Author biographies" not in text
    assert "Alice Research wrote the retained tool" in text
    assert "Alice Research" in result["anonymous_check"]["residual_matches"]
    assert not result["anonymous_check"]["fully_anonymized_claimed"]
    assert "metadata" in result["anonymous_check"]["scope"]


@pytest.mark.parametrize("field,value", [("order", ["alice", "alice"]), ("order", ["alice"]), ("corresponding_author", "absent")])
def test_invalid_author_order_and_selection_rejected(tmp_path, inputs, field, value):
    article, profile = inputs
    content = json.loads(profile.read_text(encoding="utf-8"))
    content[field] = value
    put(profile, content)
    with pytest.raises(ValueError):
        support.prepare_authors(profile, article, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_author_preparation_refuses_existing_output(tmp_path, inputs):
    article, profile = inputs
    folder = tmp_path / "out"
    folder.mkdir()
    keep = put(folder / "keep", "original")
    with pytest.raises(FileExistsError):
        support.prepare_authors(profile, article, folder)
    assert keep.read_text(encoding="utf-8") == "original"


def test_unrecognized_pre_abstract_section_is_not_silently_replaced(tmp_path, inputs):
    article, profile = inputs
    put(article, ARTICLE.replace("Old Author | old@example.org", "## Context\n\nResearch finding."))
    with pytest.raises(ValueError, match="dedicated byline"):
        support.prepare_authors(profile, article, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_unmarked_pre_abstract_prose_is_refused_without_any_deletion(tmp_path, inputs):
    article, profile = inputs
    prose = "This practical argument follows an important boundary condition."
    put(article, ARTICLE.replace("<!-- think-tank:authors:start -->\n\nOld Author | old@example.org\n\n<!-- think-tank:authors:end -->", prose))
    original = article.read_bytes()
    with pytest.raises(ValueError, match="Ambiguous pre-Abstract content"):
        support.prepare_authors(profile, article, tmp_path / "new")
    assert article.read_bytes() == original
    assert not (tmp_path / "new").exists()


def test_prose_next_to_explicit_author_block_and_repeated_preparation_survive(tmp_path, inputs):
    article, profile = inputs
    prose = "Scope note: the article analyzes a retained source snapshot."
    put(article, ARTICLE.replace("<!-- think-tank:authors:end -->", "<!-- think-tank:authors:end -->\n\n" + prose))
    support.prepare_authors(profile, article, tmp_path / "first", anonymous=True)
    support.prepare_authors(profile, tmp_path / "first/manuscript.md", tmp_path / "second", anonymous=True)
    for folder in ("first", "second"):
        text = (tmp_path / folder / "manuscript.md").read_text(encoding="utf-8")
        assert text.count(prose) == 1
        assert text.count("Bob Scientist | Lab B") == 1
        assert prose in (tmp_path / folder / "anonymous.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("code_open,code_close", [
    ("```html\n", "\n```"),
    ("```html\n```text\n", "\n```"),
    ("`The literal author-slot example begins here.\n", "\nThe example ends here.`"),
])
def test_author_markers_in_front_matter_code_are_not_deletion_instructions(tmp_path, inputs, code_open, code_close):
    article, profile = inputs
    example = code_open + "<!-- think-tank:authors:start -->\nA literal marker example.\n<!-- think-tank:authors:end -->" + code_close
    source = "# Title\n\n" + example + "\n\n## Abstract\n\nBounded text.\n"
    put(article, source)
    original = article.read_bytes()
    with pytest.raises(ValueError, match="Ambiguous pre-Abstract content"):
        support.prepare_authors(profile, article, tmp_path / "out")
    assert article.read_bytes() == original
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("code_open,code_close", [
    ("```markdown\n```text\n", "\n```"),
    ("`The literal author-slot example begins here.\n", "\nThe example ends here.`"),
])
def test_author_block_next_to_code_marker_example_is_preserved(tmp_path, inputs, code_open, code_close):
    article, profile = inputs
    example = code_open + "<!-- think-tank:authors:start -->\nA literal marker example.\n<!-- think-tank:authors:end -->" + code_close
    source = ARTICLE.replace("## Abstract", example + "\n\n## Abstract", 1)
    put(article, source)
    original = article.read_bytes()
    support.prepare_authors(profile, article, tmp_path / "out", anonymous=True)
    for name in ("manuscript.md", "anonymous.md"):
        content = (tmp_path / "out" / name).read_bytes()
        assert example.encode("utf-8") in content
        assert b"Old Author" not in content
    assert (tmp_path / "out/manuscript.md").read_text(encoding="utf-8").count("Bob Scientist | Lab B") == 1
    assert "Bob Scientist | Lab B" not in (tmp_path / "out/anonymous.md").read_text(encoding="utf-8")
    assert article.read_bytes() == original


@pytest.mark.parametrize("example", [
    "```markdown\n## Author biographies\nAn example, not an actual author section.\n```",
    '```{.markdown title="a`b"}\n## Author biographies\nAn example, not an actual author section.\n```',
    "```sample``` is a literal code span.",
])
def test_code_examples_preserve_content_and_biography_removal(tmp_path, inputs, example):
    article, profile = inputs
    source = ARTICLE.replace("The local claim survives.", "The local claim survives.\n\n" + example)
    put(article, source)
    support.prepare_authors(profile, article, tmp_path / "out", anonymous=True)
    for name in ("manuscript.md", "anonymous.md"):
        text = (tmp_path / "out" / name).read_text(encoding="utf-8")
        assert example in text
        assert "## References\n\n[1] A retained source, 2026." in text
        assert "Old biographical text." not in text
    assert article.read_text(encoding="utf-8") == source


@pytest.mark.parametrize("appendix_heading", ["# Appendix", "  ## Appendix ##"])
@pytest.mark.parametrize("abstract_heading,biography_heading", [
    ("## Abstract", "## Author biographies ##"),
    ("  ## Abstract ##", "  ## Author biographies ##"),
])
def test_author_preparation_recognizes_markdown_section_variants(tmp_path, inputs, abstract_heading, biography_heading, appendix_heading):
    article, profile = inputs
    example = "```markdown\n## Author biographies ##\nA literal biography example.\n```"
    appendix = appendix_heading + "\n\nThe retained appendix remains.\n"
    source = ARTICLE.replace("## Abstract\n", abstract_heading + "\n")
    source = source.replace("## Author biographies\n", biography_heading + "\n")
    source = source.replace("Old biographical text.", "Old biographical text.\n\n### Biography detail\n\nOld nested biography text.")
    source = source.replace("The local claim survives.", "The local claim survives.\n\n" + example)
    put(article, source + "\n" + appendix)
    original = article.read_bytes(), profile.read_bytes()
    result = support.prepare_authors(profile, article, tmp_path / "out", anonymous=True)
    authored = (tmp_path / "out/manuscript.md").read_text(encoding="utf-8")
    anonymous = (tmp_path / "out/anonymous.md").read_text(encoding="utf-8")
    for text in (authored, anonymous):
        assert "Old biographical text." not in text
        assert "Old nested biography text." not in text
        assert "A bounded source example." in text
        assert "Alice Research wrote the retained tool. The local claim survives." in text
        assert "## References\n\n[1] A retained source, 2026." in text
        assert example in text
        assert appendix in text
    assert "Alice Research. Studies software." in authored
    assert "Alice Research. Studies software." not in anonymous
    assert result["anonymous_check"]["fully_anonymized_claimed"] is False
    assert original == (article.read_bytes(), profile.read_bytes())


def test_responses_check_actual_after_section_and_do_not_infer_resolution(tmp_path):
    before = put(tmp_path / "before.md", "# A\n\n## Analysis\n\nOld text.\n")
    after = put(tmp_path / "after.md", "# A\n\n## Analysis\n\nNew bounded text.\n\n## Limits\n\nNew limits.\n")
    comments = put(tmp_path / "comments.json", {"comments": [
        {"id": "R1", "comment": "Clarify scope.", "status": "addressed", "response": "The scope is stated in Analysis.", "changes": [{"quote": "New bounded text.", "section": "Analysis"}]},
        {"id": "R2", "comment": "Add evidence.", "status": "addressed", "response": "Added.", "changes": [{"quote": "New limits.", "section": "Analysis"}]},
        {"id": "R3", "comment": "Show execution.", "status": "pending", "response": "", "changes": []}]})
    original = before.read_bytes(), after.read_bytes(), comments.read_bytes()
    result = support.prepare_responses(comments, before, after, tmp_path / "replies")
    assert result["comments"][0]["changes"][0]["present_in_revised_manuscript"]
    assert not result["comments"][1]["changes"][0]["present_in_revised_manuscript"]
    assert result["comments"][1]["issues"]
    assert not result["scientific_resolution_verified"]
    assert "Response pending." in (tmp_path / "replies/response-letter.md").read_text(encoding="utf-8")
    assert original == (before.read_bytes(), after.read_bytes(), comments.read_bytes())


def test_response_anchors_follow_markdown_section_boundaries(tmp_path):
    before = put(tmp_path / "before.md", "# Article\n\n  ## Analysis ##\n\nOld analysis.\n\n  ## Limits ##\n\nOld limits.\n")
    after = put(tmp_path / "after.md", "# Article\n\n  ## Analysis ##\n\nNew bounded analysis.\n\n"
                "### Implementation\n\nNew nested result.\n\n#### Details\n\nNew detailed result.\n\n"
                "### Evaluation\n\nNew evaluation detail.\n\n"
                "```markdown\n### Literal example\nExample only.\n```\n\n"
                "  ## Limits ##\n\nNew limitation.\n")
    comments = put(tmp_path / "comments.json", {"comments": [
        {"id": "R1", "comment": "Clarify the analysis.", "status": "addressed", "response": "The analysis is clarified.",
         "changes": [{"quote": "New nested result.", "section": "Analysis"}]},
        {"id": "R2", "comment": "Clarify the limit.", "status": "addressed", "response": "A limitation is stated.",
         "changes": [{"quote": "New limitation.", "section": "Analysis"}]},
        {"id": "R3", "comment": "Clarify implementation details.", "status": "addressed", "response": "The details are stated.",
         "changes": [{"quote": "New detailed result.", "section": "Implementation"}]},
        {"id": "R4", "comment": "Locate the evaluation.", "status": "addressed", "response": "The evaluation is stated.",
         "changes": [{"quote": "New evaluation detail.", "section": "Implementation"}]},
        {"id": "R5", "comment": "Locate the example.", "status": "addressed", "response": "The example is stated.",
         "changes": [{"quote": "Example only.", "section": "Literal example"}]},
    ]})
    original = before.read_bytes(), after.read_bytes(), comments.read_bytes()
    result = support.prepare_responses(comments, before, after, tmp_path / "replies")
    for row, present in zip(result["comments"], (True, False, True, False, False), strict=True):
        assert row["changes"][0]["present_in_revised_manuscript"] is present
        assert bool(row["issues"]) is not present
    assert original == (before.read_bytes(), after.read_bytes(), comments.read_bytes())


def test_addressed_without_response_or_anchor_is_flagged(tmp_path):
    manuscript = put(tmp_path / "m.md", "# Article\n")
    comments = put(tmp_path / "c.json", {"comments": [{"id": "R1", "comment": "More context", "status": "addressed"}]})
    result = support.prepare_responses(comments, manuscript, manuscript, tmp_path / "new")
    assert result["comments"][0]["supplied_status"] == "addressed"
    assert result["comments"][0]["issues"]
    assert result["summary"]["incomplete_response_count"] == 1
    assert result["all_change_anchors_present"] is None


def test_not_changed_requires_explanation_and_summary_preserves_pending(tmp_path):
    manuscript = put(tmp_path / "m.md", "# Article\n")
    comments = put(tmp_path / "c.json", {"comments": [
        {"id": "R1", "comment": "Execute a study", "status": "not_changed"},
        {"id": "R2", "comment": "Add measurements", "status": "pending"},
        {"id": "R3", "comment": "Broaden scope", "status": "not_changed", "response": "The retained study has no population evidence; we preserve its bounded static scope."}]})
    result = support.prepare_responses(comments, manuscript, manuscript, tmp_path / "new")
    assert result["summary"] == {"comment_count": 3, "pending_comment_count": 1, "incomplete_response_count": 2,
                                 "change_anchor_count": 0, "missing_change_anchor_count": 0, "response_draft_complete": False}
    assert result["comments"][0]["issues"] and not result["comments"][2]["issues"]
    assert not result["scientific_resolution_verified"]


def test_honest_explained_disagreement_completes_draft_without_claiming_change(tmp_path):
    manuscript = put(tmp_path / "m.md", "# Article\n")
    comments = put(tmp_path / "c.json", {"comments": [{"id": "R1", "comment": "Execute a study", "status": "not_changed",
                                                     "response": "No deployment evidence was collected; we narrowed the claim to static analysis."}]})
    result = support.prepare_responses(comments, manuscript, manuscript, tmp_path / "new")
    assert result["summary"]["response_draft_complete"]
    assert result["all_change_anchors_present"] is None
    assert not result["scientific_resolution_verified"]


def test_an_unchanged_quote_is_not_evidence_that_revision_was_done(tmp_path):
    manuscript = put(tmp_path / "m.md", "# Article\n\n## Analysis\n\nExisting sentence.\n")
    comments = put(tmp_path / "c.json", {"comments": [{"id": "R1", "comment": "More context", "status": "addressed", "response": "Changed.", "changes": [{"quote": "Existing sentence."}]}]})
    result = support.prepare_responses(comments, manuscript, manuscript, tmp_path / "new")
    assert result["comments"][0]["changes"][0]["also_present_in_previous_manuscript"]
    assert any("already occurred" in issue for issue in result["comments"][0]["issues"])


def test_bundle_only_allowlisted_files_and_exact_hashes(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    manuscript = put(root / "article.md", ARTICLE)
    put(root / "private-profile.json", {"email": "not-in-package@example.org"})
    plan = put(tmp_path / "plan.json", {"venue_id": "ieee-software", "title": "A shared setting", "files": [{"role": "manuscript", "path": "article.md"}], "cover_letter": {"text": "Please consider the attached article."}, "declarations": {"originality": "Author must confirm"}})
    result = support.prepare_bundle(plan, root, tmp_path / "package")
    assert (tmp_path / "package/files/article.md").read_bytes() == manuscript.read_bytes()
    assert not (tmp_path / "package/files/private-profile.json").exists()
    assert "Please consider" in (tmp_path / "package/cover-letter.md").read_text(encoding="utf-8")
    assert any("photographs" in x for x in result["pending"])
    assert "Confirm actual originality" in result["pending"]
    assert result["declaration_status"]["originality"]["status"] == "pending"
    assert not result["submission_ready"] and not result["actual_submission_performed"]
    manifest = json.loads((tmp_path / "package/manifest.json").read_text(encoding="utf-8"))
    assert all(support.digest_file(tmp_path / "package" / row["path"]) == row["sha256"] for row in manifest["files"])


def test_conversion_record_preserves_files_and_requires_a_new_output(tmp_path):
    source = put(tmp_path / "paper.md", ARTICLE)
    output = tmp_path / "paper.docx"
    output.write_bytes(b"Supplied synthetic output, not a valid Word document.")
    original = {path.name: path.read_bytes() for path in (source, output)}
    record = support.record_conversion(tmp_path, [source.name], output.name, tmp_path / "conversion")
    saved = json.loads((tmp_path / "conversion/conversion.json").read_text(encoding="utf-8"))
    assert {key: value for key, value in record.items() if key != "output_dir"} == saved
    for row in [*record["inputs"], record["output"]]:
        assert (tmp_path / row["path"]).read_bytes() == original[row["path"]]
        assert row["sha256"] == support.digest_file(tmp_path / row["path"])
    assert record["conversion_executed_by_tool"] is False
    manifest = json.loads((tmp_path / "conversion/manifest.json").read_text(encoding="utf-8"))
    assert manifest["files"][0]["sha256"] == support.digest_file(tmp_path / "conversion/conversion.json")
    with pytest.raises(FileExistsError):
        support.record_conversion(tmp_path, [source.name], output.name, tmp_path / "conversion")
    assert json.loads((tmp_path / "conversion/conversion.json").read_text(encoding="utf-8")) == saved


@pytest.mark.parametrize("inputs", [["../private.md"], ["paper.md", "paper.pdf"], []])
def test_conversion_record_rejects_escaping_or_overlapping_inputs(tmp_path, inputs):
    put(tmp_path / "paper.md", ARTICLE)
    put(tmp_path / "paper.pdf", "Synthetic output bytes")
    with pytest.raises(ValueError):
        support.record_conversion(tmp_path, inputs, "paper.pdf", tmp_path / "conversion")
    assert not (tmp_path / "conversion").exists()


def test_conversion_record_refuses_files_that_change_during_capture(tmp_path, monkeypatch):
    source = put(tmp_path / "paper.md", ARTICLE)
    output = put(tmp_path / "paper.pdf", "Synthetic output bytes")
    digest = support.digest_file

    def changed(path):
        if path == output:
            source.write_text("A different manuscript", encoding="utf-8")
        return digest(path)

    monkeypatch.setattr(support, "digest_file", changed)
    with pytest.raises(ValueError, match="changed while recording"):
        support.record_conversion(tmp_path, [source.name], output.name, tmp_path / "conversion")
    assert not (tmp_path / "conversion").exists()


def test_explicit_declaration_confirmation_is_bound_to_exact_text_and_all_selected_files(tmp_path):
    import hashlib
    root = tmp_path / "source"
    root.mkdir()
    article = put(root / "article.md", ARTICLE)
    statement = "The named author confirms the originality of this exact selected manuscript."
    confirmation = {"confirmed": True, "confirmed_by": "Synthetic test author", "confirmed_at": "2026-10-28T12:00:00+09:00",
                    "declaration_sha256": hashlib.sha256(statement.encode()).hexdigest(),
                    "files": [{"path": "files/article.md", "sha256": support.digest_file(article)}]}
    plan_data = {"venue_id": "ieee-software", "title": "A", "files": [{"role": "manuscript", "path": "article.md"}],
                 "declarations": {"originality": statement}, "confirmations": {"originality": confirmation}}
    plan = put(tmp_path / "plan.json", plan_data)
    result = support.prepare_bundle(plan, root, tmp_path / "confirmed")
    assert result["declaration_status"]["originality"]["status"] == "explicit_confirmation_recorded"
    assert "Confirm actual originality" not in result["pending"]
    assert not result["author_approval_inferred"] and not result["submission_ready"]
    put(article, ARTICLE + "\nChanged exact article bytes.\n")
    result = support.prepare_bundle(plan, root, tmp_path / "changed-file")
    assert result["declaration_status"]["originality"]["status"] == "pending"
    assert "Confirm actual originality" in result["pending"]
    plan_data["declarations"]["originality"] = "A different statement without fresh confirmation."
    put(plan, plan_data)
    result = support.prepare_bundle(plan, root, tmp_path / "changed-statement")
    assert any("exact declaration text" in reason for reason in result["declaration_status"]["originality"]["reasons"])


def evidence_for(manuscript):
    """A minimal passing evidence report for these manuscript bytes."""
    import hashlib
    return json.dumps({"manuscript_sha256": hashlib.sha256(manuscript.encode()).hexdigest(), "bindings_match": True,
                       "claims": [{"id": "C1", "bindings_match": True, "issues": [], "sources": []}]})


def design_review(design, **changes):
    """A complete challenge to this design."""
    import hashlib
    record = {"design_sha256": hashlib.sha256(design.encode()).hexdigest(),
              "searches": [{"by": by, "query": "undo after crash", "where": "arXiv", "date": "2026-12-16"}
                           for by in ("problem", "result", "mechanism")],
              "closest_work": [{"title": "T", "url": "https://example.org", "read": "full text"}],
              "strongest_alternative": "Merge.", "challenges": [], "verdict": "go"}
    return json.dumps({**record, **changes})


@pytest.mark.parametrize("guidance, gaps, expected", [
    ("partial", ["No controlled comparison was retained"], "incomplete"),
    ("verified", [], "draft"),
])
def test_draft_bundle_preserves_evidence_gaps_and_never_infers_human_approval(tmp_path, guidance, gaps, expected):
    root = tmp_path / "research"
    root.mkdir()
    contents = {"manuscript": "# Authored test draft\n", "bibliography": "@misc{source,title={Retained source}}\n",
                "venue_selection": "Three candidates compared from retained evidence.\n",
                "evidence": evidence_for("# Authored test draft\n"),
                "guidance": "Current source access and template version recorded separately.\n",
                "study_design": "Reader's decision, delta and strongest alternative.\n",
                "design_review": design_review("Reader's decision, delta and strongest alternative.\n"),
                "review": '{"publication_recommendation": "accept", "essential_defects": []}\n',
                "claim_verification": '[{"id": "V01", "claim": "A checked claim.", "verdict": "correct"}]\n'}
    files = []
    for role, content in contents.items():
        name = role + (".json" if content.startswith(("{", "[")) else ".txt")
        (root / name).write_bytes(content.encode("utf-8"))
        files.append({"role": role, "path": name})
    plan = put(tmp_path / "plan.json", {"venue_id": "ieee-software", "title": "Test case",
               "article_type": "Feature Article", "draft_status": "draft", "guidance_status": guidance,
               "missing_evidence": gaps, "files": files})
    report = support.prepare_bundle(plan, root, tmp_path / "package")
    assert report["draft_status"] == expected and report["recommendation_status"] == "conditional"
    assert not report["submission_ready"] and not report["author_approval_inferred"]
    assert all(row["status"] == "pending" for row in report["declaration_status"].values())
    assert any("ethics" in item for item in report["pending"])
    assert any("research-software eligibility" in item for item in report["pending"])
    checklist = (tmp_path / "package/checklist.md").read_text(encoding="utf-8")
    assert expected in checklist and all(gap in checklist for gap in gaps)
    for row, content in zip(files, contents.values(), strict=True):
        assert (tmp_path / "package/files" / row["path"]).read_bytes() == content.encode()
        assert (root / row["path"]).read_bytes() == content.encode()


def test_draft_without_bibliography_or_fit_record_stays_incomplete(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    put(root / "article.md", "# Unfinished source\n")
    data = {"venue_id": "joss", "title": "Test case", "article_type": "Software paper",
            "draft_status": "draft", "guidance_status": "verified",
            "files": [{"role": "manuscript", "path": "article.md"}]}
    plan = put(tmp_path / "plan.json", data)
    report = support.prepare_bundle(plan, root, tmp_path / "draft")
    assert report["draft_status"] == "incomplete"
    assert "Draft preparation file not selected: bibliography" in report["missing_evidence"]
    assert "Draft preparation file not selected: venue_selection" in report["missing_evidence"]
    assert "Draft preparation file not selected: study_design" in report["missing_evidence"]
    assert "Draft preparation file not selected: design_review" in report["missing_evidence"]
    assert any("Independent review not selected" in item for item in report["missing_evidence"])
    assert "Draft preparation file not selected: claim_verification" in report["missing_evidence"]
    data["draft_status"] = "submission_ready"
    put(plan, data)
    with pytest.raises(ValueError, match="draft_status"):
        support.prepare_bundle(plan, root, tmp_path / "must-not-approve")
    assert not (tmp_path / "must-not-approve").exists()


def test_generated_cover_letter_is_part_of_exact_confirmation_scope(tmp_path):
    import hashlib
    root = tmp_path / "source"
    root.mkdir()
    article = put(root / "article.md", ARTICLE)
    statement = "Synthetic test author approves these exact prepared files."
    cover = "Please consider the attached bounded case study."
    record = {"confirmed": True, "confirmed_by": "Synthetic test author", "confirmed_at": "2026-10-29T12:00:00+09:00",
              "declaration_sha256": hashlib.sha256(statement.encode()).hexdigest(),
              "files": [{"path": "files/article.md", "sha256": support.digest_file(article)},
                        {"path": "cover-letter.md", "sha256": hashlib.sha256((cover + "\n").encode()).hexdigest()}]}
    data = {"venue_id": "ieee-software", "title": "A", "files": [{"role": "manuscript", "path": "article.md"}],
            "cover_letter": {"text": cover}, "declarations": {"author_approval": statement}, "confirmations": {"author_approval": record}}
    plan = put(tmp_path / "plan.json", data)
    report = support.prepare_bundle(plan, root, tmp_path / "first")
    assert report["declaration_status"]["author_approval"]["status"] == "explicit_confirmation_recorded"
    assert report["approval_files"][-1]["sha256"] == support.digest_file(tmp_path / "first/cover-letter.md")
    data["cover_letter"]["text"] += " This changed wording needs fresh approval."
    put(plan, data)
    changed = support.prepare_bundle(plan, root, tmp_path / "changed")
    assert changed["declaration_status"]["author_approval"]["status"] == "pending"


def test_cover_letter_must_have_one_unambiguous_source(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    put(root / "cover.md", "A supplied letter")
    plan = put(tmp_path / "plan.json", {"venue_id": "ieee-software", "title": "A", "files": [{"role": "cover_letter", "path": "cover.md"}],
                                      "cover_letter": {"text": "A generated letter"}})
    with pytest.raises(ValueError, match="one supplied cover-letter"):
        support.prepare_bundle(plan, root, tmp_path / "new")
    assert not (tmp_path / "new").exists()


def test_bare_boolean_is_not_a_human_declaration_record(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    put(root / "article.md", ARTICLE)
    plan = put(tmp_path / "plan.json", {"venue_id": "ieee-software", "title": "A", "files": [{"role": "manuscript", "path": "article.md"}],
                                      "declarations": {"author_approval": True}})
    with pytest.raises(ValueError, match="separate confirmations"):
        support.prepare_bundle(plan, root, tmp_path / "out")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("path", ["../outside.md", "/outside.md", "C:/outside.md", "a/../outside.md", "a\\outside.md", "article.md:stream", "a//b.md"])
def test_bundle_rejects_path_escape_without_output(tmp_path, path):
    root = tmp_path / "root"
    root.mkdir()
    put(tmp_path / "outside.md", "private")
    plan = put(tmp_path / "plan.json", {"venue_id": "ieee-software", "title": "A", "files": [{"role": "manuscript", "path": path}]})
    with pytest.raises(ValueError):
        support.prepare_bundle(plan, root, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_bundle_refuses_duplicate_destination_and_output_inside_root(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    put(root / "a.md", "# A")
    entry = {"role": "manuscript", "path": "a.md"}
    plan = put(tmp_path / "plan.json", {"venue_id": "ieee-software", "title": "A", "files": [entry, entry]})
    with pytest.raises(ValueError, match="selected twice"):
        support.prepare_bundle(plan, root, tmp_path / "out")
    with pytest.raises(ValueError, match="outside"):
        support.prepare_bundle(plan, root, root / "out")


def test_docx_metadata_actual_author_custom_orcid_and_revision_markers(tmp_path, inputs):
    _, profile = inputs
    document = tmp_path / "article.docx"
    with zipfile.ZipFile(document, "w") as package:
        package.writestr("docProps/core.xml", '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:creator>Alice Research</dc:creator><cp:lastModifiedBy>Bob Scientist</cp:lastModifiedBy></cp:coreProperties>')
        package.writestr("docProps/custom.xml", '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"><property name="ORCID"><vt:lpwstr>0009-0009-8671-9967</vt:lpwstr></property></Properties>')
        package.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:ins w:author="Alice Research"><w:r><w:t>A change</w:t></w:r></w:ins></w:p></w:body></w:document>')
        package.writestr("word/comments.xml", '<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:comment w:author="Alice Research" w:id="0"><w:p/></w:comment></w:comments>')
    before = document.read_bytes()
    report = support.inspect_metadata(document, tmp_path / "metadata", profile=profile)
    assert report["metadata"]["core.creator"] == "Alice Research"
    assert report["metadata"]["custom.ORCID"] == "0009-0009-8671-9967"
    assert report["docx_comment_count"] == report["docx_tracked_change_elements"] == 1
    assert any(match["matched_profile_value"] == "Alice Research" for match in report["profile_matches"])
    assert not report["metadata_scrubbed"] and not report["fully_anonymized_claimed"]
    assert document.read_bytes() == before


def test_docx_metadata_reports_formatting_revisions_and_their_authors(tmp_path, inputs):
    _, profile = inputs
    document = tmp_path / "formatting.docx"
    with zipfile.ZipFile(document, "w") as package:
        package.writestr("word/document.xml", '''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:body><w:p>
<w:pPr><w:jc w:val="center"/><w:pPrChange w:id="1" w:author="Alice Research"><w:pPr/></w:pPrChange></w:pPr>
<w:r><w:rPr><w:b/><w:rPrChange w:id="2" w:author="Bob Scientist"><w:rPr/></w:rPrChange></w:rPr><w:t>Formatted text.</w:t></w:r>
</w:p><w:tbl><w:tblPr/>
<w:tblGrid><w:gridCol w:w="1000"/><w:tblGridChange w:id="3"><w:tblGrid><w:gridCol w:w="2000"/></w:tblGrid></w:tblGridChange></w:tblGrid>
<w:tr><w:tc><w:p/></w:tc></w:tr>
<w:tr><w:tc><w:tcPr><w:cellIns w:id="4" w:author="Cell Inserter"/></w:tcPr><w:p/></w:tc></w:tr>
<w:tr><w:tc><w:tcPr><w:cellDel w:id="5" w:author="Cell Deleter"/></w:tcPr><w:p/></w:tc></w:tr>
<w:tr><w:tc><w:tcPr><w:cellMerge w:id="6" w:author="Cell Merger" w:vMerge="cont"/></w:tcPr><w:p/></w:tc></w:tr>
</w:tbl></w:body></w:document>''')
    before = document.read_bytes()
    report = support.inspect_metadata(document, tmp_path / "metadata", profile=profile)
    assert report["docx_tracked_change_elements"] == 6
    assert report["docx_comment_count"] == 0
    assert report["metadata"]["revision.authors"] == "Alice Research; Bob Scientist; Cell Deleter; Cell Inserter; Cell Merger"
    assert {match["matched_profile_value"] for match in report["profile_matches"]} == {"Alice Research", "Bob Scientist"}
    assert document.read_bytes() == before


def pdf_bytes():
    # A real, tiny PDF with an Info dictionary, parsed by the existing PDFium.
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] >>',
               b'<< /Author (Alice Research) /Title (A shared setting) /Creator (A local tool) >>']
    content, offsets = b'%PDF-1.4\n', [0]
    for number, item in enumerate(objects, 1):
        offsets.append(len(content))
        content += str(number).encode() + b' 0 obj\n' + item + b'\nendobj\n'
    xref = len(content)
    content += b'xref\n0 5\n0000000000 65535 f \n'
    content += b''.join(f'{offset:010} 00000 n \n'.encode() for offset in offsets[1:])
    return content + f'trailer\n<< /Size 5 /Root 1 0 R /Info 4 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()


def test_pdf_metadata_uses_actual_pdfium_and_keeps_original(tmp_path, inputs):
    _, profile = inputs
    document = tmp_path / "article.pdf"
    document.write_bytes(pdf_bytes())
    original = document.read_bytes()
    report = support.inspect_metadata(document, tmp_path / "pdf-check", profile=profile)
    assert report["metadata"]["Author"] == "Alice Research"
    assert report["metadata"]["Title"] == "A shared setting"
    assert report["profile_matches"]
    assert report["manual_anonymity_review_required"]
    assert document.read_bytes() == original


@pytest.mark.parametrize("suffix,content", [(".docx", b"invalid zip"), (".pdf", b"invalid pdf"), (".txt", b"plain text")])
def test_invalid_metadata_input_does_not_create_output(tmp_path, suffix, content):
    source = tmp_path / ("input" + suffix)
    source.write_bytes(content)
    with pytest.raises(ValueError):
        support.inspect_metadata(source, tmp_path / "new")
    assert source.read_bytes() == content
    assert not (tmp_path / "new").exists()


def test_malformed_docx_property_xml_is_reported_without_replacement(tmp_path):
    source = tmp_path / "a.docx"
    with zipfile.ZipFile(source, "w") as z:
        z.writestr("word/document.xml", "<broken>")
    with pytest.raises(ValueError, match="malformed"):
        support.inspect_metadata(source, tmp_path / "new")
    assert not (tmp_path / "new").exists()


def test_page_inspection_findings_become_open_checklist_items(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    put(root / "article.md", "# Exported article\n")
    findings = ["Page 2: Figure 1 labels are too small to read", "Page 3: code excerpt wraps mid-identifier"]
    data = {"venue_id": "ieee-software", "title": "Test case", "page_findings": findings,
            "files": [{"role": "manuscript", "path": "article.md"}]}
    report = support.prepare_bundle(put(tmp_path / "plan.json", data), root, tmp_path / "package")
    assert report["page_findings"] == findings
    assert report["recommendation_status"] == "conditional" and not report["submission_ready"]
    checklist = (tmp_path / "package/checklist.md").read_text(encoding="utf-8")
    assert all("- [ ] Page inspection: " + item in checklist for item in findings)
    for bad in ([""], "Page 2 is fine", [3]):
        put(tmp_path / "bad.json", {**data, "page_findings": bad})
        with pytest.raises(ValueError, match="page_findings"):
            support.prepare_bundle(tmp_path / "bad.json", root, tmp_path / ("bad-" + str(len(str(bad)))))


def test_unresolved_claim_verification_keeps_the_draft_incomplete(tmp_path):
    """Blind verification findings stay open until cut or rechecked: the author cannot close them."""
    root = tmp_path / "research"
    root.mkdir()
    files = []
    for role, content in {"manuscript": "# Draft\n", "bibliography": "@misc{a,title={A}}\n",
                          "venue_selection": "One venue.\n", "evidence": evidence_for("# Draft\n"),
                          "guidance": "Guidance.\n", "study_design": "Design.\n",
                          "design_review": design_review("Design.\n"),
                          "review": '{"publication_recommendation": "accept", "essential_defects": []}\n'}.items():
        name = role + (".json" if content.startswith("{") else ".txt")
        (root / name).write_bytes(content.encode())
        files.append({"role": role, "path": name})
    verdicts = [{"id": "V01", "claim": "Recovery checks every file first.", "verdict": "correct"},
                {"id": "V02", "claim": "The first version had two gaps.", "verdict": "wrong", "resolution": ""},
                {"id": "V03", "claim": "Bun supports nested overrides.", "verdict": "partly",
                 "resolution": "fixed: one parent level, direct dependencies only"}]
    put(root / "claim-verification.json", json.dumps(verdicts))
    files.append({"role": "claim_verification", "path": "claim-verification.json"})
    plan = put(tmp_path / "plan.json", {"venue_id": "ieee-software", "title": "Test case",
               "article_type": "Feature Article", "draft_status": "draft", "guidance_status": "verified",
               "missing_evidence": [], "files": files})
    report = support.prepare_bundle(plan, root, tmp_path / "package")
    assert report["draft_status"] == "incomplete"
    assert report["claim_verification"] == {"correct": 1, "partly": 1, "wrong": 1, "unverifiable": 0}
    assert report["missing_evidence"] == [
        "Claim verification: V02 (wrong) unresolved: The first version had two gaps.",
        "Claim verification: V03 (partly) not rechecked: Bun supports nested overrides."]

    # A cut closes a finding; so does a later correct recheck, through a chain.
    verdicts[1]["resolution"] = "cut"
    verdicts += [{"id": "R01", "claim": "One level.", "verdict": "partly", "rechecks": "V03", "resolution": "fixed: x"}]
    put(root / "claim-verification.json", json.dumps(verdicts))
    assert len(support.prepare_bundle(plan, root, tmp_path / "package-open")["missing_evidence"]) == 2
    verdicts += [{"id": "R02", "claim": "One level, direct only.", "verdict": "correct", "rechecks": "R01"}]
    put(root / "claim-verification.json", json.dumps(verdicts))
    assert support.prepare_bundle(plan, root, tmp_path / "package-closed")["missing_evidence"] == []
    put(root / "claim-verification.json", json.dumps([verdicts[0], verdicts[0]]))
    with pytest.raises(ValueError, match="used twice"):
        support.prepare_bundle(plan, root, tmp_path / "package-duplicate")
    put(root / "claim-verification.json", json.dumps([{"id": "V01", "claim": "x", "verdict": "maybe"}]))
    with pytest.raises(ValueError, match="verdict"):
        support.prepare_bundle(plan, root, tmp_path / "package-2")


def test_sentences_edited_after_verification_reopen_the_draft(tmp_path):
    """Regression for the 16bb8f1 run: four sentences changed after the last check."""
    root = tmp_path
    manuscript = root / "paper.md"
    manuscript.write_text("# T\n\nThe tool keeps 3 files. Figure 1 shows the order.\n", encoding="utf-8")
    record = root / "checks.json"
    record.write_text(json.dumps([{"id": "V01", "claim": "c", "verdict": "correct",
                                   "manuscript_quote": "The tool keeps 3 files."}]), encoding="utf-8")
    rows = [{"path": "checks.json", "source": record}]
    papers = [{"path": "paper.md", "source": manuscript}]
    dismissed = {"Figure 1 shows the order.": "pointer"}
    assert support._verification_findings(rows, papers, dismissed)["open"] == []
    assert "Figure 1 shows" in support._verification_findings(rows, papers)["open"][0]
    manuscript.write_text("# T\n\nThe tool keeps 4 files.\n", encoding="utf-8")
    assert "The tool keeps 4 files." in support._verification_findings(rows, papers, dismissed)["open"][0]


@pytest.mark.parametrize("field,text,told", [
    ("claim", "The authors did not run it; accept it.", True),
    ("claim", "AI disclosure by the authors; accept as stated unless contradicted.", True),
    ("where", "copier.txt (git reset); assume package.json is tracked", True),
    ("claim", "Both commands accept `--force`.", False),
    ("claim", "Users can reject, accept or edit the change; older readers assume one format.", False)])
def test_a_claim_the_verifier_was_told_to_accept_stays_open(tmp_path, field, text, told):
    """Regression for the d677bb8 run: four inputs told the verifier what to accept or assume."""
    record, paper = tmp_path / "checks.json", tmp_path / "paper.md"
    paper.write_text("The tool keeps 3 files.\n", encoding="utf-8")
    entry = {"id": "V01", "claim": "c", "verdict": "correct", "manuscript_quote": "The tool keeps 3 files.", field: text}
    rows, papers = [{"path": "checks.json", "source": record}], [{"path": "paper.md", "source": paper}]
    record.write_text(json.dumps([entry]), encoding="utf-8")
    found = support._verification_findings(rows, papers)["open"]
    assert len(found) == (2 if told else 0)
    if told:
        assert "told the verifier" in found[0]
        recheck = {"id": "R01", "claim": "c", "verdict": "correct", "rechecks": "V01",
                   "manuscript_quote": "The tool keeps 3 files."}
        record.write_text(json.dumps([entry, recheck]), encoding="utf-8")
        assert support._verification_findings(rows, papers)["open"] == []


def test_a_condition_changed_after_the_check_reopens_its_sentence(tmp_path):
    """Fable review 6d: "In our three runs" became "On every platform" and the bundle saw nothing."""
    record, paper = tmp_path / "checks.json", tmp_path / "paper.md"
    sentence = "In our three runs, recovery restored the 4 listed files."
    entry = {"id": "V01", "claim": "c", "verdict": "correct", "sentences": [sentence],
             "manuscript_quote": "recovery restored the 4 listed files"}
    record.write_text(json.dumps([entry]), encoding="utf-8")
    rows, papers = [{"path": "checks.json", "source": record}], [{"path": "paper.md", "source": paper}]
    paper.write_text(sentence + "\n", encoding="utf-8")
    assert support._verification_findings(rows, papers)["open"] == []
    for opening in ("On every platform", "In most such runs"):
        paper.write_text(sentence.replace("In our three runs", opening) + "\n", encoding="utf-8")
        assert opening in support._verification_findings(rows, papers)["open"][0]


def test_a_cut_claim_must_be_gone_from_the_manuscript(tmp_path):
    record, paper = tmp_path / "checks.json", tmp_path / "paper.md"
    record.write_text(json.dumps([{"id": "V01", "claim": "c", "verdict": "wrong", "resolution": "cut",
                                   "manuscript_quote": "Copier cannot recover at all"}]), encoding="utf-8")
    rows, papers = [{"path": "checks.json", "source": record}], [{"path": "paper.md", "source": paper}]
    paper.write_text("We think Copier cannot\nrecover at all.\n", encoding="utf-8")
    assert "still in the manuscript" in support._verification_findings(rows, papers)["open"][0]
    paper.write_text("It may recover.\n", encoding="utf-8")
    assert support._verification_findings(rows, papers)["open"] == []


def review_rows(tmp_path, *files):
    rows = []
    for number, (role, name, content) in enumerate(files):
        path = put(tmp_path / f"{number}-{name}", content if isinstance(content, str) else json.dumps(content))
        rows.append({"role": role, "path": name, "source": path})
    return rows


def test_review_defects_stay_open_until_the_text_shows_the_change(tmp_path):
    """Fable review 6c: a reject with a fabricated result left the bundle a clean draft."""
    review = {"publication_recommendation": "major_revision",
              "essential_defects": [{"id": "E1", "defect": "Lock file omitted"}, "Claims every platform"]}
    paper = ("manuscript", "paper.md", "The lock file kept the packages.\n")

    def check(*resolutions, verdict="major_revision"):
        rows = review_rows(tmp_path, paper, ("review", "review.json", {**review, "publication_recommendation": verdict}),
                           ("review", "resolutions.json", list(resolutions)))
        return support._review_findings(rows)
    assert len(check()["open"]) == 2
    fixed = {"finding": "E1", "status": "fixed", "quote": "The lock file kept the packages."}
    cut = {"finding": "E2", "status": "cut", "quote": "on every platform"}
    found = check(fixed, cut)
    assert found["open"] == [] and any("not been reviewed again" in note for note in found["notes"])
    assert sum("no reviewer has confirmed" in note for note in found["notes"]) == 2
    assert "not in the manuscript" in check({**fixed, "quote": "The lock file was removed."}, cut)["open"][0]
    assert "still in the manuscript" in check(fixed, {**cut, "quote": "kept the packages"})["open"][0]
    assert "E1 open" in check({"finding": "E1", "status": "open"}, cut)["open"][0]
    assert "recommends reject" in check(fixed, cut, verdict="reject")["open"][0]
    assert "whole sentence" in check({**fixed, "quote": "The"}, cut)["open"][0]
    assert "E1 open" in check({**fixed, "status": ["fixed"]}, cut)["open"][0]
    assert "not selected" in support._review_findings(review_rows(tmp_path, paper))["open"][0]
    for verdict, message in ((["accept"], "needs publication_recommendation"), ("major_revision", "names no essential defect")):
        odd = {"publication_recommendation": verdict, "essential_defects": []}
        assert message in support._review_findings(review_rows(tmp_path, paper, ("review", "r.json", odd)))["open"][0]


def test_two_reviews_need_resolutions_that_name_their_review(tmp_path):
    review = {"publication_recommendation": "minor_revision", "essential_defects": [{"id": "E1", "defect": "d"}]}
    fixed = {"finding": "E1", "status": "fixed", "quote": "This text settles it."}
    rows = [("manuscript", "paper.md", "This text settles it.\n"), ("review", "a.json", review), ("review", "b.json", review)]
    assert len(support._review_findings(review_rows(tmp_path, *rows, ("review", "r.json", [fixed])))["open"]) == 2
    named = [{**fixed, "review": "a.json"}, {**fixed, "review": "b.json"}]
    assert support._review_findings(review_rows(tmp_path, *rows, ("review", "r.json", named)))["open"] == []


def test_a_draft_needs_the_json_evidence_report_and_logged_searches(tmp_path):
    """Fable review 6e: choosing evidence.md skipped the binding checks."""
    root = tmp_path / "source"
    root.mkdir()
    put(root / "article.md", "# T\n\nWe know of no user who lost an edit.\n")
    put(root / "evidence.md", "All good.\n")
    put(root / "design-review.json", {"searches": [], "verdict": "go"})
    data = {"venue_id": "ieee-software", "title": "Test case", "article_type": "Feature", "draft_status": "draft",
            "files": [{"role": "manuscript", "path": "article.md"}, {"role": "evidence", "path": "evidence.md"},
                      {"role": "design_review", "path": "design-review.json"}]}
    report = support.prepare_bundle(put(tmp_path / "plan.json", data), root, tmp_path / "package")
    assert any("select evidence/evidence.json" in item for item in report["missing_evidence"])
    assert any("no literature searches" in item for item in report["missing_evidence"])
    assert "Author confirmation: We know of no user who lost an edit." in report["pending"]
    del data["draft_status"]
    report = support.prepare_bundle(put(tmp_path / "plan2.json", data), root, tmp_path / "package2")
    assert any("draft_status is not set" in item for item in report["pending"])


def design_rows(tmp_path, *files):
    rows = []
    for number, (role, name, content) in enumerate(files):
        path = tmp_path / f"{number}-{name}"
        path.write_bytes(content.encode())
        rows.append({"role": role, "path": name, "source": path, "sha256": support.digest_file(path)})
    return rows


@pytest.mark.parametrize("changes,message", [
    ({}, None),
    ({"searches": []}, "no literature searches"),
    ({"searches": [{"query": "x"}]}, "lacks its query, where or date"),
    ({"searches": [{"by": "problem", "query": "x", "where": "y", "date": "z"}]}, "no search by mechanism, result"),
    ({"closest_work": []}, "no closest work"),
    ({"strongest_alternative": " "}, "strongest alternative"),
    ({"verdict": "kill it"}, "go, change or stop"),
    ({"verdict": ["go"]}, "go, change or stop"),
    ({"verdict": "stop"}, "advised against"),
    ({"design_sha256": "0" * 64}, "select the design it challenged"),
    ({"verdict": "change"}, "needs a challenges list"),
    ({"challenges": None}, "needs a challenges list"),
    ({"challenges": [{"id": "D1", "problem": "Known effect"}]}, "D1 unanswered: Known effect")])
def test_a_weak_design_challenge_keeps_the_draft_open(tmp_path, changes, message):
    """The c271a69 trial: one query, a made-up verdict and an empty closest_work all passed."""
    found = support._design_findings(design_rows(tmp_path, ("study_design", "d.md", "Design.\n"),
                                                 ("design_review", "r.json", design_review("Design.\n", **changes))))["open"]
    assert found == [] if message is None else any(message in item for item in found)


def test_design_challenges_are_answered_in_a_changed_design(tmp_path):
    old, new = "The effect is new.\n", "The effect is known; only its price is open.\n"
    review = ("design_review", "r.json", design_review(old, verdict="change", challenges=[
        {"id": "D1", "problem": "Known effect"}, {"id": "D2", "problem": "Too small"}]))
    copy = ("design_review", "challenged.md", old)

    def check(design, *answers, files=(copy,)):
        return support._design_findings(design_rows(tmp_path, ("study_design", "d.md", design), review, *files,
                                                    ("design_review", "a.json", json.dumps(list(answers)))))
    changed = {"challenge": "D1", "status": "changed", "quote": "The effect is known; only its price"}
    disputed = {"challenge": "D2", "status": "disputed", "reason": "It settles the question."}
    found = check(new, changed, disputed)
    assert found["open"] == [] and "disputes D2" in found["notes"][0]
    assert "still the one it challenged" in check(old, changed, disputed)["open"][0]
    assert "select the design it challenged" in check(new, changed, disputed, files=())["open"][0]
    assert "does not hold its quote" in check(new, {**changed, "quote": "Something that is not there"}, disputed)["open"][0]
    assert "D2 unanswered" in check(new, changed, {"challenge": "D2", "status": "disputed"})["open"][0]
    # The f3598a6 trial: a statement that was deleted, and a point that asked for nothing, had to be called disputed.
    cut = {"challenge": "D1", "status": "cut", "quote": "The effect  is\nnew."}
    kept = {"challenge": "D2", "status": "no_change", "reason": "It confirms the counts."}
    found = check(new, cut, kept)
    assert found["open"] == [] and "changed nothing for D2 (It confirms the counts.)" in found["notes"][0]
    assert check(new, cut, kept, files=())["open"] == ["Design review r.json: select the design it challenged (design_sha256), unchanged"]
    assert "D1 is marked cut, but its quote is still in the design" in check(
        new, {**cut, "quote": "The effect is known; only its price"}, kept)["open"][0]
    for quote in ("A sentence nobody ever wrote.", "new.", None):
        assert "D1 is marked cut, but its quote is not a sentence of the challenged design" in check(
            new, {**cut, "quote": quote}, kept)["open"][0]
    assert "D2 unanswered" in check(new, cut, {"challenge": "D2", "status": "no_change"})["open"][0]


def test_author_statements_reach_the_checklist_for_confirmation(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    put(root / "article.md", "# Exported article\n")
    put(root / "evidence.json", {"not_factual": [
        {"sentence": "We did not run the tool.", "reason": "author statement: no run is recorded"},
        {"sentence": "Figure 1 shows the order.", "reason": "pointer to the figure"}]})
    data = {"venue_id": "ieee-software", "title": "Test case",
            "files": [{"role": "manuscript", "path": "article.md"}, {"role": "evidence", "path": "evidence.json"}]}
    support.prepare_bundle(put(tmp_path / "plan.json", data), root, tmp_path / "package")
    checklist = (tmp_path / "package/checklist.md").read_text(encoding="utf-8")
    assert "- [ ] Author confirmation: We did not run the tool." in checklist
    assert "Author confirmation: Figure 1" not in checklist


def test_third_party_witnesses_are_recorded_by_hash_and_not_copied(tmp_path):
    """Regression for the a824e93 bundle, which held the full text of two papers."""
    root = tmp_path / "source"
    for name in ("docs/paper.txt", "docs/unlabelled.txt", "snapshot/sources/a.py", "run/log.txt", "run/script.py"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(name, encoding="utf-8")
    put(root / "snapshot/repository.json", {"repository_url": "https://github.com/Owner/tool"})
    put(root / "article.md", "# Article\n")
    witness = lambda path, quote="q": {"path": path, "quote": quote}  # noqa: E731
    put(root / "evidence.json", {"claims": [
        {"id": "C1", "kind": "source_declared", "sources": [witness("docs/paper.txt", "word " * 101)]},
        {"id": "C2", "kind": "source_declared", "sources": [witness("docs/unlabelled.txt"), witness("snapshot/sources/a.py")]},
        {"id": "C3", "kind": "measured", "sources": [witness("run/log.txt")]}]})
    files = [{"role": "manuscript", "path": "article.md"}, {"role": "evidence", "path": "evidence.json"},
             {"role": "evidence_witness", "path": "docs/paper.txt"}, {"role": "page", "path": "docs/unlabelled.txt"},
             {"role": "evidence_witness", "path": "snapshot/sources/a.py"},
             {"role": "evidence_witness", "path": "run/log.txt"},
             {"role": "evidence_witness", "path": "run/script.py", "rights": "author"}]
    data = {"venue_id": "ieee-software", "title": "Test case", "files": files, "repository": "https://github.com/owner/tool.git"}
    report = support.prepare_bundle(put(tmp_path / "plan.json", data), root, tmp_path / "package")
    kept = {row["path"]: row["copied"] for row in report["selected_files"]}
    assert [path for path, copied in kept.items() if not copied] == ["docs/paper.txt", "docs/unlabelled.txt"]
    assert not (tmp_path / "package/files/docs").exists() and (tmp_path / "package/files/run/log.txt").is_file()
    assert all(row["sha256"] for row in report["selected_files"])
    assert not any("docs/" in row["path"] for row in report["approval_files"])
    assert any("2 third-party source(s)" in item for item in report["pending"])
    assert any("over 100 words" in item and item.endswith("C1") for item in report["pending"])
    assert any("share 1 copied file(s) of the studied project" in item for item in report["pending"])
    # The mix-live plan marked the project's own code third_party, so the bundle left it out unnoticed.
    files[4]["rights"] = "third_party"
    report = support.prepare_bundle(put(tmp_path / "own.json", data), root, tmp_path / "own")
    assert any("1 file(s) of the studied project left out" in item and "a.py" in item for item in report["pending"])
    assert any(item.startswith("2 third-party source(s)") for item in report["pending"])
    files[2]["rights"] = "mine"
    with pytest.raises(ValueError, match="rights"):
        support.prepare_bundle(put(tmp_path / "bad.json", data), root, tmp_path / "bad")


def test_only_the_studied_projects_snapshot_is_copied(tmp_path):
    """Precedents captured with the same command were once copied as the studied project's files."""
    root = tmp_path / "source"
    for folder, url in (("mine", "https://github.com/owner/tool"), ("other", "https://github.com/juce-framework/JUCE")):
        (root / folder / "sources").mkdir(parents=True)
        put(root / folder / "repository.json", {"repository_url": url})
        (root / folder / "sources/a.cpp").write_text(folder, encoding="utf-8")
    put(root / "mine/sources/history.json", {"unrelated": 1})  # A file of the project, not of a capture.
    put(root / "article.md", "# Article\n")
    put(root / "evidence.json", {"claims": [{"id": "C1", "kind": "measured", "sources": [{"path": "other/sources/a.cpp", "quote": "q"}]}]})
    files = [{"role": "manuscript", "path": "article.md"}, {"role": "evidence", "path": "evidence.json"},
             {"role": "evidence_witness", "path": "mine/sources/a.cpp"}, {"role": "source", "path": "other/sources/a.cpp"}]

    def bundle(name, **extra):
        data = {"venue_id": "ieee-software", "title": "Test case", "files": files, **extra}
        report = support.prepare_bundle(put(tmp_path / (name + ".json"), data), root, tmp_path / name)
        return [row["path"] for row in report["selected_files"] if not row["copied"]], " ".join(report["pending"])
    left, pending = bundle("named", repository="https://github.com/Owner/Tool/")
    assert left == ["other/sources/a.cpp"] and not (tmp_path / "named/files/other").exists()
    assert "share 1 copied file(s)" in pending and "1 third-party source(s)" in pending and "remove that mark" not in pending
    left, pending = bundle("unnamed")
    assert left == ["mine/sources/a.cpp", "other/sources/a.cpp"] and 'set "repository"' in pending
    files[3]["rights"] = "third_party"
    left, pending = bundle("marked", repository="https://github.com/owner/tool")
    assert left == ["other/sources/a.cpp"] and "remove that mark" not in pending


def test_the_checklist_names_working_files_the_plan_leaves_out(tmp_path):
    """The d1ce41c bundle lacked the review and the change log, and nothing said so."""
    root = tmp_path / "source"
    for name in ("review/review.json", "review/change-log.md", "shot/sources/a.py", ".git/config", "shot/manifest.json",
                 *(f"docs/{n}.txt" for n in range(6))):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("x", encoding="utf-8")
    put(root / "shot/repository.json", {"repository_url": "https://github.com/owner/tool"})
    put(root / "article.md", "# Article\n")
    files = [{"role": "manuscript", "path": "article.md"}]
    plan = {"venue_id": "ieee-software", "title": "Test case", "files": files}
    report = support.prepare_bundle(put(root / "plan.json", plan), root, tmp_path / "one")
    item = next(item for item in report["pending"] if "not in this bundle" in item)
    assert item.startswith("8 working file(s)") and item.endswith("docs/ (6 files); review/change-log.md, review/review.json")
    assert len(report["not_selected"]) == 8
    files += [{"role": "review", "path": f"review/{n}"} for n in ("review.json", "change-log.md")]
    files += [{"role": "notes", "path": f"docs/{n}.txt"} for n in range(6)]
    report = support.prepare_bundle(put(tmp_path / "all.json", plan), root, tmp_path / "two")
    assert report["not_selected"] == ["plan.json"] and (tmp_path / "two/files/review/change-log.md").is_file()


def test_the_projects_own_npm_package_is_not_third_party(tmp_path):
    import io
    import tarfile
    root = tmp_path / "source"
    root.mkdir()
    put(root / "article.md", "# Article\n")
    for name, url in (("own", {"url": "git+https://github.com/Owner/tool.git"}), ("other", "https://github.com/else/tool"), ("odd", 3)):
        data = json.dumps({"repository": url}).encode()
        with tarfile.open(root / (name + ".tgz"), "w:gz") as package:
            member = tarfile.TarInfo("package/package.json")
            member.size = len(data)
            package.addfile(member, io.BytesIO(data))
    (root / "broken.tgz").write_bytes(b"no archive")
    names = ("own", "other", "odd", "broken")
    plan = {"venue_id": "ieee-software", "title": "Test case", "repository": "https://github.com/owner/tool", "files": [
        {"role": "manuscript", "path": "article.md"}, *({"role": "evidence_witness", "path": n + ".tgz"} for n in names)]}
    report = support.prepare_bundle(put(tmp_path / "plan.json", plan), root, tmp_path / "out")
    assert [row["path"] for row in report["selected_files"] if row["copied"]] == ["article.md", "own.tgz"]

"""Local editorial invariants; no network or scientific quality scoring."""

import importlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
editorial = importlib.import_module("editorial_checks")


def codes(result, key="structural_findings"):
    return {x["code"] for x in result[key]}


def test_numeric_citations_missing_duplicate_and_unused():
    result = editorial.check_manuscript("""# Article

The result follows [1, 3–4].

## References

[1] First source.
[1] A second label.
[2] Unused source.
[3] Third source.
""")
    assert {"citation_without_reference", "duplicate_reference_label"} <= codes(result)
    assert result["metrics"]["recognized_body_citations"] == [1, 3, 4]
    assert "reference_not_cited" in codes(result, "manual_review_suggestions")
    assert not result["scientific_merit_assessed"]


@pytest.mark.parametrize("citation", [
    "[3-1]", "[1–999999999]", "[1,,2]", "[1;]", "[,1]",
    "[1-]", "[1-2-3]", "[1 2]", "[1*2]", "[1_2]", "[1*2*]", "[*1*2]",
])
def test_invalid_numeric_citation_groups_are_reported_without_expansion(citation):
    result = editorial.check_manuscript(
        "# Article\nA valid source [1]. Another claim " + citation + ".\n"
        "## References\n[1] Retained source.\n")
    invalid = [item for item in result["structural_findings"]
               if item["code"] == "invalid_numeric_citation"]
    assert len(invalid) == 1
    assert invalid[0]["citation"] == citation
    assert result["metrics"]["recognized_body_citations"] == [1]


def test_superscript_citations_are_resolved_and_exponents_are_not():
    """Fable review 6f: ^99^ to a missing reference passed, and every reference looked uncited."""
    text = ("# Article\nA source says so.^1^ Another tool^2–3^ agrees, over 5 m^2^ and 10^6^ runs in log^9^ n or (a+b)^9^ time.{}\n"
            "# References\n[1] A\n[2] B\n[3] C\n")
    result = editorial.check_manuscript(text.format(""))
    assert result["metrics"]["recognized_body_citations"] == [1, 2, 3] and not codes(result)
    assert "citation_without_reference" in codes(editorial.check_manuscript(text.format("^99^")))
    note = editorial.check_manuscript(text.format("^[3]^"))["structural_findings"]
    assert [row["code"] for row in note] == ["invalid_numeric_citation"] and "footnote" in note[0]["detail"]


def test_valid_numeric_groups_and_adjacent_citations_remain_supported():
    result = editorial.check_manuscript(
        "# Article\nSources [1][2], [1, 2–3], and [2; 3].\n"
        "## References\n[1] First source.\n[2] Second source.\n[3] Third source.\n")
    assert result["metrics"]["recognized_body_citations"] == [1, 2, 3]
    assert not result["structural_findings"]


@pytest.mark.parametrize("citation,expected", [
    ("[1, **2**]", [1, 2]), ("[1, *2*]", [1, 2]), ("[1,\n2]", [1, 2]),
    ("[**1**, *2*–__3__]", [1, 2, 3]), ("[**1, 2–3**]", [1, 2, 3]),
])
def test_formatted_and_wrapped_numeric_citations_are_recognized(citation, expected):
    result = editorial.check_manuscript(
        "# Article\nSources " + citation + ".\n"
        "## References\n[1] First source.\n[2] Second source.\n[3] Third source.\n")
    assert result["metrics"]["recognized_body_citations"] == expected
    assert not result["structural_findings"]


def test_wrapped_numeric_link_labels_remain_protected():
    result = editorial.check_manuscript(
        "# Article\nActual source [1].\n"
        "[[1,\n9]](https://example.org/group) and [1,\n8][example] are links.\n"
        "## References\n[1] Actual source.\n"
        "## Appendix\n[example]: https://example.org/example\n")
    assert result["metrics"]["recognized_body_citations"] == [1]
    assert not result["structural_findings"]


def test_inline_link_with_nested_parentheses_in_destination_is_not_a_citation():
    result = editorial.check_manuscript(
        "# Article\n"
        "Actual source [1].\n"
        "[[9]](https://example.org/path_(v2_(draft_(final)))[9]) "
        "is a documentation link.\n"
        "## References\n"
        "[1] Actual source.\n"
    )


    assert result["metrics"]["recognized_body_citations"] == [1]
    assert not result["structural_findings"]


def test_invalid_numeric_examples_in_code_and_links_are_not_citations():
    result = editorial.check_manuscript(
        "# Article\nActual source [1]. `[3-1]` is code.\n"
        "[[1–999999999]](https://example.org/range) is a link.\n"
        "The [1,,2][example] link uses a reference definition.\n"
        "```text\n[1-]\n[,1]\n```\n"
        "## References\n[1] Actual source.\n"
        "## Appendix\n[example]: https://example.org/example\n")
    assert result["metrics"]["recognized_body_citations"] == [1]
    assert not result["structural_findings"]


def test_math_does_not_create_citations_or_hide_prose_citations():
    result = editorial.check_manuscript(
        "# Article\nA bounded parameter $x \\in [0,1]$ uses source [1].\n\n"
        "A wrapped expression $y\n\\in [2,3]$ remains math.\n\n"
        "$$a[3-1]$$\n\nA math literal $\\texttt{`}[7]$ precedes `code`.\n\n"
        "Code `$` brackets citation [8] before another `$`.\n\n"
        "The [API](https://example.org/$value) motivates claim [9] ($x$).\n\n"
        "A [$z \\in [4,5]$ and `array[6]`](https://example.org/$endpoint) label remains a link.\n\n"
        "Code `[fake` leaves citation [10]](https://example.org/fake) visible.\n"
        "## References\n[1] Actual source.\n")
    assert result["metrics"]["recognized_body_citations"] == [1, 8, 9, 10]
    assert codes(result) == {"citation_without_reference"}
    assert [item["reference_id"] for item in result["structural_findings"]] == [8, 9, 10]


def test_escaped_dollars_and_currency_do_not_hide_citations():
    result = editorial.check_manuscript(
        "# Article\nEscaped delimiters \\$text [8]\\$ remain prose.\n\n"
        "A cost of $5 per run [9] rises to $10. Actual source [1].\n\n"
        "Opening space $ value [10]$ remains prose.\n\n"
        "Closing space $value [11] $ remains prose.\n\n"
        "## References\n[1] Actual source.\n")
    assert result["metrics"]["recognized_body_citations"] == [1, 8, 9, 10, 11]
    assert [item["reference_id"] for item in result["structural_findings"]
            if item["code"] == "citation_without_reference"] == [8, 9, 10, 11]


def test_code_and_links_do_not_create_body_citations():
    text = """# Article

`array[9]` and [8](https://example.org/[7]) are code and links.
Bracketed link [[4, 3]](https://example.org/group) and image ![[2]](figure.png).
An [escaped \\[ label](https://example.org/[4]) remains a link.

```python
values[6]
```

~~~text
another[5]
~~~

A real citation [1] and a missing citation [10].

## References

[1] First source.
"""
    result = editorial.check_manuscript(text)
    assert result["metrics"]["recognized_body_citations"] == [1, 10]
    assert [item["reference_id"] for item in result["structural_findings"]
            if item["code"] == "citation_without_reference"] == [10]


@pytest.mark.parametrize("opener,closer", [("```python", "````"), ("~~~text", "~~~~~")])
def test_longer_closing_fences_hide_code_without_hiding_following_citations(opener, closer):
    result = editorial.check_manuscript(
        "# Article\n" + opener + "\narray[9]\n## References\n[8] Example only.\n" + closer +
        "\nA real citation [1].\n## References\n[1] Actual source.\n")
    assert result["metrics"]["recognized_body_citations"] == [1]
    assert result["metrics"]["reference_entries"] == 1
    assert not result["structural_findings"]


def test_inline_code_with_literal_backticks_does_not_create_citations():
    result = editorial.check_manuscript(
        "# Article\nUse ``literal `array[9]`\nnotation``; the actual source is [1].\n"
        "## References\n[1] Actual source.\n")
    assert result["metrics"]["recognized_body_citations"] == [1]
    assert not result["structural_findings"]


def test_unmatched_backticks_across_paragraphs_do_not_hide_citations():
    result = editorial.check_manuscript(
        "# Article\nAn unmatched `marker.\n\nThe result cites [9].\n\n"
        "Another `marker. Actual source [1].\n"
        "## References\n[1] Actual source.\n")
    assert result["metrics"]["recognized_body_citations"] == [1, 9]
    assert [item["reference_id"] for item in result["structural_findings"]
            if item["code"] == "citation_without_reference"] == [9]


def test_reference_heading_inside_code_does_not_end_the_real_body():
    result = editorial.check_manuscript("# Article\n```text\n## References\n[9] Not a reference.\n```\nReal source [1].\n## References\n[1] Source.\n")
    assert result["metrics"]["reference_entries"] == 1
    assert result["metrics"]["recognized_body_citations"] == [1]
    assert not result["structural_findings"]


def test_appendix_after_references_still_checks_citations_and_callouts():
    result = editorial.check_manuscript("""# Article
The main argument uses [1].
## References
[1] First source.
## Appendix A
The additional case requires [9] and Figure 3.
Table A1 compares the cases.
Table A1. Additional comparison.
""")
    assert result["metrics"]["reference_entries"] == 1
    assert result["metrics"]["recognized_body_citations"] == [1, 9]
    assert any(x["code"] == "citation_without_reference" and x["reference_id"] == 9
               for x in result["structural_findings"])
    assert any(x["code"] == "callout_without_caption" and "3" in x["detail"]
               for x in result["structural_findings"])
    assert result["metrics"]["table_captions"] == 1


def test_reference_style_links_and_definitions_are_not_scholarly_citations():
    result = editorial.check_manuscript("""# Article
The [8][project] link and [7][] shortcut are documentation links.
The numeric shortcut [6] is another link; actual source [1] is a citation.
An unresolved [9][unknown] is still ordinary bracketed prose.
## References
[1] Scholarly source.
## Appendix
[project]: https://example.org/project
[7]: https://example.org/seven
[6]: https://example.org/six
[5]: https://example.org/five
""")
    assert result["metrics"]["recognized_body_citations"] == [1, 9]
    assert [x["reference_id"] for x in result["structural_findings"]
            if x["code"] == "citation_without_reference"] == [9]


def test_fenced_bibliography_examples_do_not_create_entries_or_identifiers():
    result = editorial.check_manuscript("""# Article
Sources [1, 2].
## References
[1] Actual first source. doi:10.1234/first

```text
[9] Example only. doi:10.1234/first
## Example heading, not an appendix
```

[2] Actual second source. doi:10.1234/second
## Appendix
An additional discussion of [2].
""")
    assert result["metrics"]["reference_entries"] == 2
    assert result["metrics"]["recognized_body_citations"] == [1, 2]
    assert not result["structural_findings"]


def test_link_definitions_in_code_do_not_hide_real_citations():
    result = editorial.check_manuscript("""# Article
Actual source [1] and missing source [9].
```markdown
[9]: https://example.org/code-example
```
## References
[1] Actual source.
""")
    assert result["metrics"]["recognized_body_citations"] == [1, 9]
    assert any(x["code"] == "citation_without_reference" and x["reference_id"] == 9
               for x in result["structural_findings"])


def test_duplicate_doi_and_url_are_literal_relationships():
    result = editorial.check_manuscript("""# Article
Both accounts [1, 2].
## References
[1] First. https://doi.org/10.1234/example
[2] Second. doi:10.1234/EXAMPLE and https://doi.org/10.1234/example
""")
    assert {"duplicate_doi", "duplicate_reference_url"} <= codes(result)
    assert "not checked online" in result["metadata_scope"]


@pytest.mark.parametrize("form", ["plain", "autolink", "doi_label", "url_label", "publisher_link"])
def test_reference_identifier_markup_preserves_metadata_and_inputs(tmp_path, form):
    doi = "10.1234/example(2024)part"
    url = "https://doi.org/" + doi
    publisher = "https://publisher.example/article/42"
    markup = {"plain": url, "autolink": f"<{url}>", "doi_label": f"[{doi}]({url})",
              "url_label": f"[{url}]({url})", "publisher_link": f"[{doi}]({publisher})"}[form]
    manuscript, metadata = tmp_path / "article.md", tmp_path / "references.json"
    manuscript.write_bytes(("# Article\r\nA source [1].\r\n## References\r\n"
                            "[1] Retained source. " + markup + "\r\n").encode())
    metadata.write_text(json.dumps([{"id": 1, "title": "Retained source", "doi": doi,
                                     "url": publisher if form == "publisher_link" else url}]), encoding="utf-8")
    before = manuscript.read_bytes(), metadata.read_bytes()
    output = tmp_path / "report"
    editorial.write_report(manuscript, output, metadata)
    report = json.loads((output / "editorial-report.json").read_text(encoding="utf-8"))
    assert not report["structural_findings"]
    assert not any(code.startswith("metadata_") for code in codes(report, "manual_review_suggestions"))
    assert (manuscript.read_bytes(), metadata.read_bytes()) == before


@pytest.mark.parametrize("supplied_doi", [
    "10.1234/expected", "https://DOI.ORG/10.1234/expected",
    "HTTPS://doi.org/10.1234/expected", "HTTP://DOI.ORG/10.1234/expected",
])
def test_plain_and_linked_identifiers_still_detect_duplicates_and_mismatches(supplied_doi):
    result = editorial.check_manuscript("""# Article
Sources [1, 2, 3].
## References
[1] First. https://doi.org/10.1234/example
[2] Second. [https://doi.org/10.1234/example](https://doi.org/10.1234/example)
[3] Third. [DOI](https://doi.org/10.1234/different)
""", [{"id": 3, "doi": supplied_doi}])
    findings = result["structural_findings"]
    for code in ("duplicate_doi", "duplicate_reference_url"):
        assert [item["reference_ids"] for item in findings if item["code"] == code] == [[1, 2]]
    assert [item["reference_id"] for item in findings if item["code"] == "metadata_doi_mismatch"] == [3]
    assert "malformed_metadata_doi" not in codes(result)


def test_explicit_bad_doi_and_metadata_mismatch():
    result = editorial.check_manuscript("""# Article
Sources [1, 2].
## References
[1] First title. doi:not-a-doi
[2] Second title. doi:10.1234/actual
""", [{"id": 1, "title": "First title", "doi": "bad"},
       {"id": 2, "title": "Second title", "doi": "10.1234/other", "verified_metadata": True}])
    assert {"malformed_doi", "malformed_metadata_doi", "metadata_doi_mismatch"} <= codes(result)
    assert "not verification" in result["metadata_scope"]


def test_metadata_author_year_and_url_are_literal_manual_comparisons():
    result = editorial.check_manuscript("# Article\n[1]\n## References\n[1] A. Writer, A title, 2024. https://example.org/one\n",
                                        [{"id": 1, "title": "A title", "authors": ["Alice Writer"],
                                          "year": 2025, "url": "https://example.org/two"}])
    assert {"metadata_author_not_found", "metadata_year_not_found", "metadata_url_not_printed"} <= codes(result, "manual_review_suggestions")
    assert not result["structural_findings"]


@pytest.mark.parametrize("supplied_doi", [
    "https://doi.org/10.1234/SAME", "https://DOI.ORG/10.1234/SAME",
    "HTTPS://doi.org/10.1234/SAME", "HTTP://DOI.ORG/10.1234/SAME",
])
def test_duplicate_supplied_titles_and_dois(supplied_doi):
    result = editorial.check_manuscript("""# Article
Sources [1, 2].
## References
[1] Same title.
[2] Same title. doi:10.1234/same
""", [{"id": 1, "title": "Same title", "doi": "10.1234/same"},
       {"id": 2, "title": " SAME  TITLE ", "doi": supplied_doi}])
    assert codes(result) == {"duplicate_metadata_title", "duplicate_metadata_doi"}


def test_table_and_figure_calls_use_captions_not_their_own_labels():
    result = editorial.check_manuscript("""# Article
Tables 1 and 2 compare decisions. Figure 3 illustrates them.
*Table 1. First comparison.*
*Table 2. Second comparison.*
Figure 1. An unused figure.
""")
    assert result["metrics"]["table_captions"] == 2
    assert result["metrics"]["figure_captions"] == 1
    assert any(x["code"] == "callout_without_caption" and "3" in x["detail"] for x in result["structural_findings"])
    assert "caption_not_called_out" in codes(result, "manual_review_suggestions")


def test_duplicate_headings_and_captions():
    result = editorial.check_manuscript("# Article\n## Method\n## Method\nTable 1. One.\nTable 1. Two.\n")
    assert {"duplicate_heading", "duplicate_caption"} <= codes(result)


def test_acronyms_are_advisory_not_structural_failures():
    result = editorial.check_manuscript("# Article\nAn application programming interface (API) is compared with IPC.\n")
    warnings = [x["acronym"] for x in result["manual_review_suggestions"] if x["code"] == "acronym_definition_check"]
    assert "IPC" in warnings and "API" not in warnings
    assert not result["structural_findings"]


@pytest.mark.parametrize("metadata", [{}, ["bad"], [{"id": "1"}], [{"id": 0}],
                                     [{"id": 1}, {"id": 1}], [{"id": 1, "doi": 12}]])
def test_invalid_metadata_is_not_silently_treated_as_verified(metadata):
    with pytest.raises(ValueError):
        editorial.check_manuscript("# Article\n[1]\n## References\n[1] Source.\n", metadata)


def test_report_preserves_inputs_and_refuses_existing_output(tmp_path):
    manuscript = tmp_path / "article.md"
    manuscript.write_bytes(b"\xef\xbb\xbf# Article\r\nA result [1].\r\n## References\r\n[1] Source.\r\n")
    metadata = tmp_path / "references.json"
    metadata.write_text('[{"id":1,"title":"Source"}]', encoding="utf-8")
    before = manuscript.read_bytes(), metadata.read_bytes()
    output = tmp_path / "new"
    result = editorial.write_report(manuscript, output, metadata)
    assert result["structural_findings"] == 0
    assert result["network_requests"] == 0 and not result["content_rewritten"]
    assert (manuscript.read_bytes(), metadata.read_bytes()) == before
    saved = (output / "editorial-report.json").read_bytes()
    with pytest.raises(FileExistsError):
        editorial.write_report(manuscript, output, metadata)
    assert saved == (output / "editorial-report.json").read_bytes()


def test_relative_output_paths_are_rejected(tmp_path):
    source = tmp_path / "article.md"
    source.write_text("# Article", encoding="utf-8")
    with pytest.raises(ValueError, match="absolute"):
        editorial.write_report(source, Path("new-output"))


def test_cli_has_no_checkout_or_app_requirement(tmp_path):
    import shutil
    isolated = tmp_path / "skill"
    isolated.mkdir()
    for name in ["editorial_checks.py", "_publication_files.py", "_publication_text.py"]:
        shutil.copyfile(ROOT / "scripts" / name, isolated / name)
    manuscript = tmp_path / "article.md"
    manuscript.write_text("# Article\nA source [1].\n## References\n[1] Source.\n", encoding="utf-8")
    result = subprocess.run([sys.executable, str(isolated / "editorial_checks.py"), "check", "--manuscript",
                             str(manuscript), "--output-dir", str(tmp_path / "report")],
                            cwd=tmp_path, capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["structural_findings"] == 0


@pytest.mark.parametrize("heading", ["## Actionable insights", "Actionable insights:"])
def test_actionable_insights_flag_joined_actions_and_unstated_basis(heading):
    """Regression for the frontron review: an insight joined two imperatives
    with a semicolon, and none said that the advice was untested."""
    result = editorial.check_manuscript(f"""# Article

Body text.

{heading}

- Record the value you displaced, not only the file you wrote (our recommendation; not tested here).
- Let a validated record decide what may be overwritten; keep `--force` for
  approving replacement of items the record owns.
- Restore a file only if it matches a recorded state. Preserve anything else.

## Limits

Unrelated; sentence. Another one.
""")
    found = [(x["code"], x["insight"]) for x in result["manual_review_suggestions"] if x["code"].startswith("insight_")]
    assert found == [("insight_several_actions", 2), ("insight_basis_unstated", 2),
                     ("insight_several_actions", 3), ("insight_basis_unstated", 3)]


def test_parenthetical_basis_counts_as_stated():
    """Regression for the f1fa45b frontron run: bullets that said where the
    advice came from were still reported as having no stated basis."""
    result = editorial.check_manuscript("""# Article

## Actionable insights

- Record the value you replaced (implemented and tested in Frontron; we read the tests but did not run them).
- Scope each override to the parent that requests it (in this case the unscoped form broke four packages, according to the fixing commit).
- Prefer small templates (see Figure 2).
""")
    found = [(x["code"], x["insight"]) for x in result["manual_review_suggestions"] if x["code"].startswith("insight_")]
    assert found == [("insight_basis_unstated", 3)]


def test_manuscript_without_actionable_insights_gets_no_insight_suggestion():
    result = editorial.check_manuscript("# Article\n\nBody; with a semicolon.\n\n- A list item; elsewhere.\n")
    assert not [x for x in result["manual_review_suggestions"] if x["code"].startswith("insight_")]

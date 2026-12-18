"""Plain reading copy for venues without a retained template: actual Pandoc, stubbed Word.

Regression for the Frontron run of 2026-12-17 (venue scico-osp): there was no
supported command, and a hand-made Pandoc call printed the figure caption twice,
wrapped code lines and left a table caption on the page before its table.
"""

import json
import os
from pathlib import Path
import sys

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Pt
from PIL import Image
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _publication_convert as converter
import export_manuscript as exporter

ARTICLE = """# A tool

## Abstract

The tool keeps a record.

## Description

![The parts of the tool](figures/parts.png)

Figure 1. The parts of the tool and the record they share.

```ts
const restored = current.exists && valuesEqual(current.value, claim.value)
```

The call `clean()` uses the record.

Table 1. Outcome of one run.

| Event | Outcome |
| --- | --- |
| None | exit 0 |
| Edit | exit 1 |
"""


@pytest.fixture(scope="module")
def pandoc():
    try:
        binary = converter.pandoc_binary()
        converter.pandoc_version(binary)
    except ValueError as exc:
        if os.environ.get("CI", "").casefold() == "true":
            pytest.fail("CI requires actual Pandoc: " + str(exc))
        pytest.skip("An installed Pandoc is required: " + str(exc))
    return str(binary)


@pytest.fixture
def manuscript(tmp_path):
    folder = tmp_path / "article"
    (folder / "figures").mkdir(parents=True)
    Image.new("RGB", (300, 120), "navy").save(folder / "figures/parts.png")
    paper = folder / "paper.md"
    paper.write_text(ARTICLE, encoding="utf-8", newline="\n")
    return paper


def test_docx_only_copy_says_what_it_is_and_calls_no_word(manuscript, tmp_path, pandoc, monkeypatch):
    monkeypatch.setattr(exporter, "word_pdf", lambda *a, **k: pytest.fail("--docx-only must not call Word"))
    before = manuscript.read_bytes()
    result = exporter.reading_copy(manuscript, tmp_path / "copy", pandoc=pandoc, docx_only=True)
    assert "not in the venue's official template" in result["notice"]
    assert result["pdf"] is None and result["official_template_applied"] is False and result["submission_ready"] is False
    assert manuscript.read_bytes() == before
    receipt = json.loads((tmp_path / "copy/reading-copy.json").read_text(encoding="utf-8"))
    assert receipt["notice"] == converter.READING_NOTICE and "pdf" not in receipt

    document = Document(result["docx"])
    texts = [p.text for p in document.paragraphs]
    assert all(converter.READING_NOTICE in s.header.paragraphs[0].text for s in document.sections)
    # One caption: the author's numbered paragraph, not the alt text as well.
    assert sum("The parts of the tool" in text for text in texts) == 1
    assert len(document.inline_shapes) == 1
    caption = next(p for p in document.paragraphs if p.text.startswith("Table 1."))
    assert caption.paragraph_format.keep_with_next is True
    image = next(p for p in document.paragraphs if p._p.xpath(".//w:drawing"))
    assert image.paragraph_format.keep_with_next is True  # A page break used to part a figure from its caption.
    table = document.tables[0]
    assert all(row._tr.trPr is not None and row._tr.trPr.find(qn("w:cantSplit")) is not None for row in table.rows)
    assert all(p.paragraph_format.keep_with_next for cell in table.rows[0].cells for p in cell.paragraphs)
    code = [p for p in document.paragraphs if p.style.name == "Source Code"]
    assert code and all(run.font.size == Pt(8) for p in code for run in p.runs)
    inline = next(run for p in document.paragraphs if p.text.startswith("The call") for run in p.runs if run.text == "clean()")
    assert inline.font.size is None  # Inline code keeps the size of its sentence.


def test_pdf_route_renders_the_saved_docx_and_every_page(manuscript, tmp_path, pandoc, monkeypatch):
    calls = []

    def fake_word(docx, pdf, **kwargs):
        calls.append((Path(docx).name, Path(pdf).name))
        Path(pdf).write_bytes(b"%PDF-stub")
        return {"engine": "stub"}

    monkeypatch.setattr(exporter, "word_pdf", fake_word)
    monkeypatch.setattr(exporter, "render_pdf_pages", lambda pdf, root: {"page_count": 2, "issues": ["Page 2: raster is blank."]})
    result = exporter.reading_copy(manuscript, tmp_path / "copy", pandoc=pandoc)
    assert calls == [("reading-copy.docx", "reading-copy.pdf")]
    assert result["pages"] == 2 and result["page_issues"] == ["Page 2: raster is blank."]
    assert Path(result["pdf"]).is_file()


def test_command_refuses_an_existing_folder_and_reports_page_issues(manuscript, tmp_path, pandoc, monkeypatch, capsys):
    target = tmp_path / "copy"
    assert exporter.main(["reading-copy", "--manuscript", str(manuscript), "--output-dir", str(target), "--docx-only", "--pandoc", pandoc]) == 0
    assert "Plain copy for reading" in capsys.readouterr().out
    assert exporter.main(["reading-copy", "--manuscript", str(manuscript), "--output-dir", str(target), "--docx-only"]) == 2
    assert "must be new" in capsys.readouterr().err
    monkeypatch.setattr(exporter, "word_pdf", lambda docx, pdf, **k: Path(pdf).write_bytes(b"%PDF-stub") and {})
    monkeypatch.setattr(exporter, "render_pdf_pages", lambda pdf, root: {"page_count": 1, "issues": ["Page 1: raster is blank."]})
    assert exporter.main(["reading-copy", "--manuscript", str(manuscript), "--output-dir", str(tmp_path / "copy-2"), "--pandoc", pandoc]) == 1


def test_missing_figure_fails_instead_of_printing_its_description(manuscript, tmp_path, pandoc):
    (manuscript.parent / "figures/parts.png").unlink()
    with pytest.raises(ValueError, match="Pandoc failed"):
        converter.convert_reading_docx(manuscript, tmp_path / "copy.docx", pandoc=pandoc)


def test_people_facing_export_makes_the_copy_for_a_docx_venue_and_not_for_a_latex_one(manuscript, pandoc):
    import subprocess
    cli = [sys.executable, str(ROOT / "scripts/think_tank.py"), "--lang", "en", "export", "paper.md"]
    made = subprocess.run([*cli, "--venue", "scico-osp", "--docx-only", "--out", "copy"], cwd=manuscript.parent,
                          capture_output=True, encoding="utf-8", errors="replace", timeout=180, check=False)
    assert made.returncode == 0, made.stderr
    assert "not the venue's official template" in made.stdout and (manuscript.parent / "copy/reading-copy.docx").is_file()
    refused = subprocess.run([*cli, "--venue", "jmlr-mloss", "--docx-only", "--out", "copy-2"], cwd=manuscript.parent,
                             capture_output=True, encoding="utf-8", errors="replace", timeout=180, check=False)
    assert refused.returncode == 2 and "LaTeX" in refused.stderr and not (manuscript.parent / "copy-2").exists()


def test_the_copy_writes_the_conversion_records_the_bundle_asks_for(manuscript, pandoc):
    """neumorphism-ui run, 2026-12-17: the guide promised a conversion.json, and the agent had to run
    record-conversion by hand for each output and remember the figure's SVG source."""
    folder = manuscript.parent
    (folder / "figures/parts.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    (folder / "paper.bib").write_text("@misc{a, title={A}}\n", encoding="utf-8")
    (folder / "notes.txt").write_text("extra\n", encoding="utf-8")
    result = exporter.reading_copy(manuscript, folder / "reading-copy", pandoc=pandoc, docx_only=True, inputs=["notes.txt"])
    assert result["conversion_records"] == ["reading-copy/conversion-docx/conversion.json"]
    record = json.loads((folder / result["conversion_records"][0]).read_text(encoding="utf-8"))
    assert record["mode"] == "host_prepared_conversion" and record["output"]["path"] == "reading-copy/reading-copy.docx"
    assert {row["path"] for row in record["inputs"]} == {"paper.md", "figures/parts.png", "figures/parts.svg", "paper.bib", "notes.txt"}
    import submission_support as support
    selected = [{"role": role, "path": path, "sha256": exporter.digest_file(folder / path), "source": folder / path} for role, path in [
        ("manuscript", "paper.md"), ("bibliography", "paper.bib"), ("figure", "figures/parts.png"), ("figure", "figures/parts.svg"),
        ("conversion_input", "notes.txt"), ("editable_docx", "reading-copy/reading-copy.docx"),
        ("conversion_record", result["conversion_records"][0])]]
    assert support._conversion_gaps(selected, [selected[5]]) == []
    # Outside the manuscript's folder a bundle could not name the files; the result says what to do.
    outside = exporter.reading_copy(manuscript, folder.parent / "elsewhere", pandoc=pandoc, docx_only=True)
    assert outside["conversion_records"] == [] and "record-conversion" in outside["conversion_note"]


def test_naming_the_manuscript_folder_as_resource_dir_keeps_the_record(manuscript, pandoc):
    """tomlkit run, 2026-12-18: --resource-dir set to the manuscript's own folder dropped the conversion record."""
    folder = manuscript.parent
    result = exporter.reading_copy(manuscript, folder / "reading-copy", pandoc=pandoc, docx_only=True, resource_dir=folder)
    assert result["conversion_records"] == ["reading-copy/conversion-docx/conversion.json"]

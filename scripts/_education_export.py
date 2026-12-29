"""Editable review drafts. Keep the official-form comparison and author checks open."""
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from _education import fields
from _prepared_checks import validate_prepared
from _publication_checks import render_pdf_pages
from _publication_convert import WORD_MARKDOWN_READER, convert_reading_docx, image_sources, pandoc_binary
from _publication_files import digest_file, ensure_unlinked
from _publication_templates import word_pdf
from export_manuscript import _conversion_records


def kace_layout(path):
    """Use measurements and type hierarchy of the JAMS review HWP for an English Word draft."""
    from docx import Document
    from docx.enum.section import WD_SECTION_START
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    doc = Document(path)
    doc.core_properties.author = doc.core_properties.last_modified_by = ""
    page = doc.sections[0]
    page.page_width, page.page_height = Mm(190), Mm(260)
    page.left_margin = page.right_margin = Mm(19)
    page.top_margin, page.bottom_margin = Mm(26), Mm(23)
    page.header_distance, page.footer_distance = Mm(17), Mm(12)
    front = True
    keyword = None
    references = False
    for p in doc.paragraphs:
        heading = p.style.name
        title = heading == "Heading 1"
        if heading == "Heading 2":
            references = p.text.strip().lower() == "references"
        size = {"Heading 1": 14, "Heading 2": 11, "Heading 3": 9.5, "Heading 4": 9}.get(
            heading, 8 if front else 8.5 if references else 9)
        if title:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6 if heading.startswith("Heading") else 0)
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.line_spacing = 1.05
        if references and not heading.startswith("Heading"):
            p.paragraph_format.left_indent = Pt(17.2)
            p.paragraph_format.first_line_indent = Pt(-17.2)
        for run in p.runs:
            run.font.name = "HYMyeongJo"
            run.font.size = Pt(size)
            run.font.color.rgb = RGBColor(0, 0, 0)
        if front and p.text.startswith("Keywords:"):
            keyword = p
            front = False
    if keyword is None:
        raise ValueError("Place Keywords: in a separate paragraph below the abstract.")
    body = doc.add_section(WD_SECTION_START.CONTINUOUS)
    keyword._p.addnext(doc.paragraphs[-1]._p)
    cols = body._sectPr.find(qn("w:cols"))
    if cols is None:
        cols = OxmlElement("w:cols")
        body._sectPr.append(cols)
    cols.set(qn("w:num"), "2")
    cols.set(qn("w:space"), str(Mm(6).twips))
    for shape in doc.inline_shapes:
        if shape.width > Mm(73):
            shape.height = round(shape.height * Mm(73) / shape.width)
            shape.width = Mm(73)
    for table in doc.tables:
        if not table.columns:
            continue
        widths = [73 / len(table.columns)] * len(table.columns)
        if len(widths) == 2 and all(len(row.cells[1].text) <= 8 for row in table.rows):
            widths = [55, 18]
        table.autofit = False
        for column, width in zip(table.columns, widths, strict=True):
            size = Mm(width)
            column.width = size
            for cell in column.cells:
                cell.width = size
                for paragraph in cell.paragraphs:
                    if len(table.rows) <= 6 and cell._tc is not table.rows[-1].cells[-1]._tc:
                        paragraph.paragraph_format.keep_with_next = True
                    for run in paragraph.runs:
                        run.font.size = Pt(8)
    doc.save(path)


IEEE = r"""\documentclass[journal]{IEEEtran}
\usepackage{amsmath,amssymb,graphicx,booktabs,longtable,array,calc}
\usepackage[unicode,hidelinks]{hyperref}
\providecommand{\tightlist}{\setlength{\itemsep}{0pt}\setlength{\parskip}{0pt}}
\providecommand{\pandocbounded}[1]{\resizebox{\linewidth}{!}{#1}}
\begin{document}
\title{$title$}
$if(author)$\author{$author$}$endif$
\maketitle
\begin{abstract}
$abstract$
\end{abstract}
\begin{IEEEkeywords}
$terms$
\end{IEEEkeywords}
$body$
\end{document}
"""


def journal_tables(latex):
    """Pandoc longtable cannot run in a two-column IEEEtran document."""
    def convert(match):
        columns, head, foot, rows = match.groups()
        caption = ""
        if r"\endfirsthead" in head:
            first, head = head.split(r"\endfirsthead", 1)
            caption = first.split(r"\tabularnewline", 1)[0].strip()
        floating = "table" if re.fullmatch(r"\{@\{\}[lcr]{1,2}@\{\}\}", columns) else "table*"
        return (rf"\begin{{{floating}}}[!ht]\centering\footnotesize" + "\n" + caption + "\n" +
                r"\begin{tabular}" + columns + head + rows + foot + rf"\end{{tabular}}\end{{{floating}}}")
    return re.sub(r"\\begin\{longtable\}\[[^]]*\](.*?)\n(.*?)\\endhead(.*?)\\endlastfoot(.*?)\\end\{longtable\}",
                  convert, latex, flags=re.S)


def tlt_tex(front, path, binary, images):
    for name, (_, data) in images.items():
        dest = path.parent / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as stream:
            stream.write(data)
    metadata = dict(title=front["title"], author=front["byline"], abstract=front["abstract"],
                    terms=", ".join(front["keywords"]))
    with TemporaryDirectory() as folder:
        template, meta = Path(folder) / "journal.latex", Path(folder) / "metadata.json"
        template.write_text(IEEE, encoding="utf-8")
        meta.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
        cmd = [str(binary), "-f", WORD_MARKDOWN_READER, "-t", "latex", "--shift-heading-level-by=-1",
               "--no-highlight", "--template", str(template), "--metadata-file", str(meta)]
        result = subprocess.run(cmd, input=front["body"], capture_output=True, encoding="utf-8", cwd=path.parent)
        if result.returncode:
            raise ValueError(result.stderr[:1200])
        latex = journal_tables(result.stdout)
        # IEEEtran numbers sections itself, including when the source is a numbered JKACE outline.
        latex = re.sub(r"(?m)^(\\(?:sub)*section\{)\d+(?:\.\d+)*\.?\s+", r"\1", latex)
        for name in ("References", "Acknowledgments"):
            latex = latex.replace(r"\section{" + name + "}", r"\section*{" + name + "}")
        path.write_text(latex, encoding="utf-8")


def export(source, venue, output, *, docx_only=False, tex_only=False):
    ensure_unlinked(source)
    ensure_unlinked(output)
    if (docx_only and venue != "kace") or (tex_only and venue != "ieee-tlt"):
        raise ValueError("Use --docx-only for kace or --tex-only for ieee-tlt.")
    original = digest_file(source)
    text = source.read_text(encoding="utf-8-sig")
    front = fields(text)
    report = validate_prepared(text, venue)
    if not front["keywords"] or not front["abstract"] or not front["body"].strip():
        raise ValueError("Supply the abstract, a separate Keywords: paragraph and the body.")
    if venue == "kace" and any(x["status"] == "failed" and x["id"] in {"anonymous_review", "english_review"}
                               for x in report["items"]):
        raise ValueError("Remove author details and Korean text from the English KACE review manuscript.")
    binary = pandoc_binary()
    images = image_sources(source, text, binary=binary, resource_dir=None,
                           reserved={"review.tex", "review.pdf", "review.docx", "export.json", "pages"})
    output.mkdir(parents=True)
    pdf = output / "review.pdf"
    files = []
    if venue == "kace":
        editable = output / "review.docx"
        convert_reading_docx(source, editable, layout=kace_layout, resource_dir=source.parent)
        files.append(editable)
        if not docx_only:
            word_pdf(editable, pdf)
        notice = "JKACE English Word draft based on JAMS review HWP measurements. Verify the society's current form."
    else:
        editable = output / "review.tex"
        tlt_tex(front, editable, binary, images)
        notice = "IEEEtran journal draft. Compare with the current IEEE TLT template and instructions before use."
        if not tex_only:
            engine = shutil.which("tectonic")
            if not engine:
                raise ValueError("Use --tex-only or install Tectonic to build the TLT review PDF.")
            try:
                result = subprocess.run([engine, "--untrusted", editable.name], cwd=output, capture_output=True, timeout=240)
            except subprocess.TimeoutExpired as exc:
                raise ValueError("Tectonic timed out. Review the saved LaTeX source.") from exc
            if result.returncode or not pdf.is_file():
                raise ValueError("Tectonic: " + result.stderr.decode("utf-8", "replace")[-1600:])
    details = {"venue_id": venue, "output_dir": str(output), "notice": notice, "submission_ready": False,
               "official_template_applied": False, editable.suffix[1:]: str(editable), "conversion_records": [],
               "prefilter_passed": report["prefilter_passed"], "blockers": report["blockers"]}
    if pdf.exists():
        files.append(pdf)
        pages = render_pdf_pages(pdf, output / "pages")
        details.update(pdf=str(pdf), pages=pages["page_count"], page_issues=pages["issues"])
    if digest_file(source) != original or any(file.read_bytes() != data for file, data in images.values()):
        raise ValueError("Source or figure changed during export.")
    if output.is_relative_to(source.parent) and files:
        details["conversion_records"] = _conversion_records(source, output, files, [], str(binary))
    (output / "export.json").write_text(json.dumps(details, indent=2, ensure_ascii=False), encoding="utf-8")
    return details

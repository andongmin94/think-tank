"""Verified publisher Word templates and their native Word PDF rendering (Windows or macOS)."""

from copy import deepcopy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp

from _publication_files import digest_file, ensure_unlinked


ROOT = Path(__file__).resolve().parents[1] / "assets" / "templates"


def _citation_matches(paragraph, pattern, text):
    """Keep native math between callout ranges, using the existing text offsets."""
    from docx.oxml.ns import qn
    from docx.text.run import Run

    start, end, follows_math = 0, 0, False
    for element in paragraph._p.xpath(".//w:r | .//m:oMath"):
        if element.tag == qn("m:oMath"):
            for match in pattern.finditer(text, start, end):
                yield match, follows_math
            start, follows_math = end, True
        else:
            end += len(Run(element, paragraph).text)
    for match in pattern.finditer(text, start, end):
        yield match, follows_math


def _replace_native_text(paragraph, start, end, pieces):
    """Replace a visible text span without flattening links or inline styles."""
    from docx.oxml import OxmlElement
    from docx.text.run import Run
    runs, position = [], 0
    for element in paragraph._p.xpath(".//w:r"):
        run = Run(element, paragraph)
        text = run.text
        runs.append((position, position + len(text), run))
        position += len(text)
    # Non-text runs, such as footnote anchors, must survive text replacement.
    affected = [(a, b, run) for a, b, run in runs if a < b and a < end and b > start]
    if not affected:
        return
    a, _, first = affected[0]
    last_start, _, last = affected[-1]
    prefix, suffix = first.text[:start - a], last.text[end - last_start:]
    first_properties = deepcopy(first._r.rPr)
    last_properties = deepcopy(last._r.rPr)
    first.text = prefix
    for _, _, run in affected[1:]:
        run.text = ""
    anchor = first._r
    for text, superscript in pieces:
        if not text:
            continue
        element = OxmlElement("w:r")
        if first_properties is not None:
            element.append(deepcopy(first_properties))
        run = Run(element, paragraph)
        run.text = text
        if superscript is not None:
            run.font.superscript = superscript
        anchor.addnext(element)
        anchor = element
    if suffix:
        element = OxmlElement("w:r")
        if last_properties is not None:
            element.append(last_properties)
        Run(element, paragraph).text = suffix
        anchor.addnext(element)


def _citation_typography(document, reference, *, software):
    """Apply the different citation instructions in the two acquired templates."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.text.run import Run

    bibliography = [p for p in document.paragraphs if p.style.name == "Bib_entry"]
    known = set()
    labels = 0
    reference_sample = next((p for p in reference.paragraphs if p.style.name == "Bib_entry"), None)
    for paragraph in bibliography:
        match = re.match(r"^\[(\d+)\]\s*", paragraph.text)
        if match:
            known.add(match[1])
            _replace_native_text(paragraph, 0, match.end(), [(match[1] + ". ", False)])
            labels += 1
        else:
            numbered = re.match(r"^(\d+)\.\s", paragraph.text)
            if numbered:
                known.add(numbered[1])
        paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
        if reference_sample is not None and reference_sample._p.pPr is not None:
            # The S&P template's hanging indent is a direct paragraph setting;
            # Software supplies it through Bib_entry. Preserve each authority.
            for name in ("ind", "tabs"):
                source = reference_sample._p.pPr.find(qn("w:" + name))
                if source is not None:
                    properties = paragraph._p.get_or_add_pPr()
                    old = properties.find(qn("w:" + name))
                    if old is not None:
                        properties.remove(old)
                    properties.append(deepcopy(source))
    known_numbers = sorted(int(number) for number in known)
    item = r"\d+(?:[ \t]*[-–][ \t]*\d+)?"
    citation = rf"\[{item}(?:[ \t]*[,;][ \t]*{item})*[ \t]*\]"
    callout = re.compile(rf'''(?:(?P<before>[.,;:!?])(?P<close>["'”’)]*)[ \t]*)?[ \t]*(?P<cites>{citation}(?:[ \t]*(?:[,;][ \t]*)?{citation})*)(?P<after>[.,;:!?])?(?P<afterclose>["'”’)]*)''')
    changed, unknown = 0, set()
    paragraphs = list(document.paragraphs)
    for table in document.tables:
        paragraphs.extend(p for row in table.rows for cell in row.cells for p in cell.paragraphs)
    for paragraph in paragraphs:
        if paragraph.style.name in {"Title_document", "Authors", "Bib_entry", "ReferenceHead", "AuthorBio", "AuthorBioHead"}:
            continue
        text, protected = "", []
        for element in paragraph._p.xpath(".//w:r"):
            run = Run(element, paragraph)
            content = run.text
            style = " ".join(element.xpath("./w:rPr/w:rStyle/@w:val")).casefold()
            if run.style is not None:
                style += " " + run.style.name.casefold()
            guarded = any(term in style for term in ("verbatim", "code")) or bool(element.xpath("ancestor::w:hyperlink"))
            text += content
            protected.extend([guarded] * len(content))
        if paragraph.style.name.casefold() in {"source code", "code"}:
            continue
        for match, follows_math in reversed(list(_citation_matches(paragraph, callout, text))):
            if any(protected[match.start():match.end()]):
                continue
            numbers, items, missing = [], [], set()
            valid = True
            for token in re.findall(item, match["cites"]):
                bounds = re.findall(r"\d+", token)
                if len(bounds) == 1:
                    members = bounds
                else:
                    first, last = map(int, bounds)
                    if last < first:
                        valid = False
                        continue
                    # Validate against the finite bibliography before expanding a range.
                    members = [str(number) for number in known_numbers if first <= number <= last]
                    if len(members) != last - first + 1:
                        valid = False
                        missing.update(set(bounds) - known)
                        missing.update(str(number) for number in [first, *(int(n) + 1 for n in members if int(n) < last)]
                                       if str(number) not in known)
                numbers.extend(members)
                items.append("–".join(bounds))
            missing.update(set(numbers) - known)
            if not valid or missing:
                unknown.update(missing)
                continue
            punctuation = (match["before"] or "") + (match["after"] or "")
            closing = (match["close"] or "") + (match["afterclose"] or "")
            if software:
                pieces = [(punctuation + closing, False), (",".join(items), True)]
            else:
                space = " " if (closing or follows_math and match.start() == match.pos
                                or match.start() and not text[match.start() - 1].isspace()) else ""
                pieces = [(closing + space + ", ".join("[" + n + "]" for n in numbers), False), (punctuation, False)]
            _replace_native_text(paragraph, match.start(), match.end(), pieces)
            changed += 1
    return {"callout_groups_formatted": changed, "reference_labels_formatted": labels,
            "unknown_reference_numbers_preserved": sorted(unknown),
            "callout_style": "Superscript numbers outside punctuation" if software else "Bracketed numbers inside punctuation",
            "bibliography_metadata": "Supplied names, descriptions, titles, URLs and dates preserved; unavailable bibliographic metadata is not invented and still requires editorial verification."}


def template_record(venue_id: str) -> dict:
    manifest = json.loads((ROOT / "provenance.json").read_bytes())
    try:
        record = manifest["templates"][venue_id]
    except KeyError as exc:
        raise ValueError(f"No verified official template is configured for {venue_id}") from exc
    return {**record, "venue_id": venue_id, "provenance_sha256": digest_file(ROOT / "provenance.json")}


def official_template(venue_id: str, template_path: Path | None = None) -> tuple[Path, dict]:
    record = template_record(venue_id)
    if template_path is not None:
        ensure_unlinked(template_path)
        if not template_path.is_absolute():
            raise ValueError("The official --template must be an absolute local path")
        path = template_path
    elif record["bundled"]:
        path = ROOT / record["filename"]
    else:
        raise ValueError(f"{record['publication']} requires --template with the official file downloaded from {record['download_url']}; redistribution permission was not established")
    if not path.is_file() or digest_file(path) != record["sha256"]:
        raise ValueError("The official publisher template is missing or differs from its provenance SHA")
    return path, record


def apply_official_styles(output: Path, template: Path, *, citation_style: str,
                          float_fill: dict[int, int] | None = None) -> dict:
    """Map parsed content to the publisher's actual named styles and sections.

    Pandoc imports the reference package, including its styles. Its final section
    alone cannot represent the template's one-column front and two-column body;
    copy those section masters explicitly, removing sample headers and artwork.
    """
    from docx import Document
    from docx.oxml import OxmlElement, parse_xml
    from docx.oxml.ns import nsdecls, qn
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shape import InlineShape
    from docx.shared import Pt, Twips
    from docx.text.paragraph import Paragraph

    document, reference = Document(output), Document(template)
    paragraphs = document.paragraphs
    if not paragraphs or paragraphs[0].style.name != "Heading 1":
        raise ValueError("The official magazine export requires one leading Markdown title")
    title = paragraphs[0]
    title.style = document.styles["Title_document"]
    abstract_heading = next((p for p in paragraphs[1:] if p.style.name == "Heading 2" and p.text.strip().casefold() == "abstract"), None)
    if abstract_heading is None:
        raise ValueError("The official magazine export requires a distinct Abstract section")
    abstract_index = paragraphs.index(abstract_heading)
    body_heading = next((p for p in paragraphs[abstract_index + 1:] if p.style.name.startswith("Heading ")), None)
    if body_heading is None:
        raise ValueError("The official magazine export requires body sections after its abstract")
    body_index = paragraphs.index(body_heading)
    for paragraph in paragraphs[1:abstract_index]:
        paragraph.style = document.styles["Authors"]
    for paragraph in paragraphs[abstract_index + 1:body_index]:
        paragraph.style = document.styles["Para" if paragraph.text.lstrip().casefold().startswith("keywords:") else "Abstract"]
        paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    # The template prints the abstract label inline, rather than as a section.
    abstract_text = paragraphs[abstract_index + 1]
    if not abstract_text.text.strip():
        raise ValueError("The official magazine abstract is empty")
    label = OxmlElement("w:r")
    label_text = OxmlElement("w:t")
    label_text.text = "Abstract—"
    label.append(label_text)
    abstract_text._p.insert(1 if abstract_text._p.pPr is not None else 0, label)
    abstract_heading._p.getparent().remove(abstract_heading._p)
    section_style = "Para"
    for paragraph in paragraphs[body_index:]:
        name = paragraph.style.name
        if name.startswith("Heading "):
            level = int(name.split()[-1])
            paragraph.style = document.styles[f"Heading {max(1, level - 1)}"]
            heading = paragraph.text.strip().casefold()
            section_style = "Para"
            if heading == "references":
                paragraph.style = document.styles["ReferenceHead"]
                section_style = "Bib_entry"
            elif heading in {"author biography", "author biographies", "about the author", "about the authors"}:
                paragraph.style = document.styles["AuthorBioHead"]
                section_style = "AuthorBio"
            elif heading in {"acknowledgments", "acknowledgements", "acknowledgment", "acknowledgement"}:
                paragraph.style = document.styles["AckHead"]
                section_style = "AckPara"
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            paragraph.paragraph_format.keep_with_next = True
        elif name in {"Normal", "Body Text", "First Paragraph", "Compact"}:
            paragraph.style = document.styles[section_style]
            if re.fullmatch(r"(?:three\s+)?actionable\s+insights(?:\s+follow)?\s*:", paragraph.text.strip(), re.I):
                # A plain label paragraph reads as body text in print; set it
                # as a bold run-in label that stays with its bullets.
                paragraph.paragraph_format.first_line_indent = 0
                paragraph.paragraph_format.keep_with_next = True
                for run in paragraph.runs:
                    run.bold = True
        elif name in {"Table Caption", "Image Caption", "Figure Caption"}:
            paragraph.style = document.styles["TableCaption" if "Table" in name else "FigureCaption"]

    def master(section):
        element = deepcopy(section._sectPr)
        # Sample running heads, placeholder first-page labels, and page restart
        # are publisher instructions, not author content.
        for name in ("headerReference", "footerReference", "pgNumType", "titlePg"):
            for child in element.findall(qn("w:" + name)):
                element.remove(child)
        kind = element.find(qn("w:type"))
        if kind is None:
            kind = OxmlElement("w:type")
            element.insert(0, kind)
        kind.set(qn("w:val"), "continuous")
        return element

    front = master(reference.sections[0])
    body_section = next(s for s in reversed(list(reference.sections))
                        if s._sectPr.find(qn("w:cols")).get(qn("w:num")) == "2")
    body = master(body_section)
    body_element = document._element.body
    for old in list(body_element.iter(qn("w:sectPr"))):
        old.getparent().remove(old)
    preceding = body_heading._p.xpath("preceding-sibling::w:p[1]")
    if not preceding:
        raise ValueError("The native manuscript has no abstract paragraph before its body")
    before_body = preceding[0]
    before_body.get_or_add_pPr().append(front)
    body_element.append(body)

    # Pandoc sizes images before the publisher's two-column body is restored.
    # Fit body images to one column and page without changing their media.
    columns = body.find(qn("w:cols"))
    column_count = int(columns.get(qn("w:num")))
    column_gap = Twips(int(columns.get(qn("w:space"), "0")))
    column_width = int((body_section.page_width - body_section.left_margin - body_section.right_margin
                        - column_gap * (column_count - 1)) // column_count)
    page_height = int(body_section.page_height - body_section.top_margin - body_section.bottom_margin)
    full_width = int(reference.sections[0].page_width - reference.sections[0].left_margin
                     - reference.sections[0].right_margin)

    def span_full_width(first, last, gap=0):
        """Give first..last the template's one-column width, then resume two columns.

        A sectPr ends the section containing its paragraph, so a hairline
        paragraph before ``first`` closes the two-column text and one after
        ``last`` closes the full-width section, keeping breaks off prose. ``gap`` (points)
        keeps the text that follows off the last line of a table.
        """
        boundary = OxmlElement("w:p")
        properties = boundary.get_or_add_pPr()
        spacing = OxmlElement("w:spacing")
        for name, value in (("before", "0"), ("after", "0"), ("line", "1"), ("lineRule", "exact")):
            spacing.set(qn("w:" + name), value)
        properties.append(spacing)
        properties.append(deepcopy(body))
        first.addprevious(boundary)
        after = OxmlElement("w:p")
        after_properties = after.get_or_add_pPr()
        if gap:
            # Word gives the break paragraph no height right after a table, so the space needs its own paragraph.
            spacer = OxmlElement("w:p")
            for target, line in ((spacer.get_or_add_pPr(), str(gap * 20)), (after_properties, "1")):
                spacing = OxmlElement("w:spacing")
                for name, value in (("before", "0"), ("after", "0"), ("line", line), ("lineRule", "exact")):
                    spacing.set(qn("w:" + name), value)
                target.append(spacing)
        after_properties.append(deepcopy(front))
        last.addnext(after)
        if gap:
            last.addnext(spacer)

    def numbered_figure_caption(paragraph):
        return re.match(r"^(?:Figure|Fig\.)\s*\d+[.:]", paragraph.text.strip()) is not None

    def float_full_width(paragraph, caption, inlines, number):
        image_height = max(int(inline.find(qn("wp:extent")).get("cy")) for inline in inlines)
        # Caption at 9 pt, about 120 characters a line at full width, 11 pt leading.
        lines = 0 if caption is None else max(1, -(-len(caption.text.strip()) // 120))
        height = image_height + Pt(6) + Pt(11) * lines + Pt(4)
        identifier = 9000 + number
        anchor = parse_xml(
            '<w:r %s><w:drawing>'
            '<wp:anchor distT="0" distB="%d" distL="0" distR="0" simplePos="0" relativeHeight="%d" behindDoc="0"'
            ' locked="0" layoutInCell="1" allowOverlap="0">'
            '<wp:simplePos x="0" y="0"/>'
            '<wp:positionH relativeFrom="margin"><wp:align>center</wp:align></wp:positionH>'
            '<wp:positionV relativeFrom="margin"><wp:align>top</wp:align></wp:positionV>'
            '<wp:extent cx="%d" cy="%d"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapTopAndBottom/>'
            '<wp:docPr id="%d" name="Full-width figure %d"/><wp:cNvGraphicFramePr/>'
            '<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">'
            '<wps:wsp><wps:cNvSpPr txBox="1"/>'
            '<wps:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/><a:ln><a:noFill/></a:ln></wps:spPr>'
            '<wps:txbx><w:txbxContent/></wps:txbx>'
            '<wps:bodyPr rot="0" vert="horz" wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="t" anchorCtr="0">'
            '<a:noAutofit/></wps:bodyPr></wps:wsp></a:graphicData></a:graphic></wp:anchor></w:drawing></w:r>'
            % (nsdecls("w", "wp", "a") + ' xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"',
               Pt(8), 251658240 + number, full_width, height, identifier, number, full_width, height))
        content = anchor.find(".//" + qn("w:txbxContent"))

        def own_text(element):
            return "".join(element.xpath("./w:r/w:t/text() | ./w:hyperlink/w:r/w:t/text()"))

        def anchorable(element):
            return (element.tag == qn("w:p") and own_text(element).strip()
                    and not element.xpath(".//w:sectPr | .//w:drawing"))

        host = paragraph._p.getprevious()
        while host is not None and not anchorable(host):
            host = host.getprevious()
        # A rendered page showed this figure leaving the page before it part
        # empty: anchor it after about this many characters of following text,
        # so that text fills the page and the figure opens the next one.
        fill = (float_fill or {}).get(number, 0)
        if fill > 0:
            following, gathered = (caption or paragraph)._p.getnext(), 0
            while following is not None and gathered < fill:
                if following.tag == qn("w:p"):
                    gathered += len(own_text(following))
                following = following.getnext()
            while following is not None and not anchorable(following):
                following = following.getnext()
            if following is not None and following.getnext() is not None:
                host = following
        content.append(paragraph._p)
        if caption is not None:
            content.append(caption._p)
        if host is None:
            raise ValueError("A full-width figure needs a preceding paragraph to anchor it")
        properties = host.find(qn("w:pPr"))
        if properties is not None:
            properties.addnext(anchor)
        else:
            host.insert(0, anchor)

    wide_figures, column_figures, wide_jobs = [], [], []
    for index, paragraph in enumerate(paragraphs[body_index:], start=body_index):
        inlines = paragraph._p.xpath(".//wp:inline")
        if not inlines:
            continue
        if not paragraph.text.strip():
            paragraph.paragraph_format.first_line_indent = 0
        caption = next((p for p in paragraphs[index + 1:] if p.text.strip()), None)
        if caption is not None and not numbered_figure_caption(caption):
            caption = None
        wide = False
        for inline in inlines:
            shape = InlineShape(inline)
            properties = inline.find(qn("wp:docPr"))
            title = properties.get("title", "") if properties is not None else ""
            requested = title.startswith("think-tank:wide")
            if requested:
                rest = title[len("think-tank:wide"):].strip()
                if rest:
                    properties.set("title", rest)
                else:
                    del properties.attrib["title"]
            # A landscape diagram that would lose over a third of its size in one
            # column is set across both columns, as magazine layouts do.
            automatic = shape.height and shape.width / shape.height >= 1.5 and shape.width > column_width * 1.5
            wide = wide or requested or bool(automatic)
        target = full_width if wide else column_width
        for inline in inlines:
            shape = InlineShape(inline)
            scale = min(target / shape.width if shape.width > target else 1,
                        page_height / shape.height if shape.height > page_height else 1)
            if scale < 1:
                width, height = round(shape.width * scale), round(shape.height * scale)
                shape.width, shape.height = width, height
        if caption is not None:
            caption.style = document.styles["FigureCaption"]
            caption.alignment = WD_ALIGN_PARAGRAPH.LEFT
            caption.paragraph_format.first_line_indent = 0
            caption.paragraph_format.keep_together = True
            paragraph.paragraph_format.keep_with_next = True
        label = caption.text.strip()[:40] if caption is not None else f"image paragraph {index}"
        if wide:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            wide_jobs.append((paragraph, caption, inlines))
            wide_figures.append(label)
        else:
            column_figures.append(label)

    # A full-width figure placed in the text flow needs a section break, and
    # when it does not fit under the text above it, Word moves it to the next
    # page and leaves the rest of the page empty. Magazines float such figures
    # to the top of a page instead: put the figure and its caption in a
    # borderless text box across both columns, anchored to the top margin of
    # the page where the preceding paragraph starts, with text above and below.
    for number, (paragraph, caption, inlines) in enumerate(wide_jobs, start=1):
        float_full_width(paragraph, caption, inlines, number)

    # Pandoc's "Source Code" paragraphs carry no font of their own in this
    # template. Base them on the publisher's programCode_display (Courier New),
    # and keep each line on one line: shrink to at most 8 pt in a column, else
    # set the block across the full width.
    code_blocks = []
    if "programCode_display" in [style.name for style in document.styles]:
        code_style = document.styles["Source Code"] if "Source Code" in [s.name for s in document.styles] else None
        if code_style is not None:
            code_style.base_style = document.styles["programCode_display"]
            code_style.paragraph_format.first_line_indent = 0
            code_style.paragraph_format.space_before = Pt(4)
            code_style.paragraph_format.space_after = Pt(6)
        # Pandoc marks inline code (and every code token) with the character
        # style Verbatim Char but leaves it undefined against this template, so
        # inline code printed in the body font. Define it with the publisher's
        # code font only; sizes stay with the paragraph and the fitting below.
        verbatim = next((style for style in document.styles if style.style_id == "VerbatimChar"), None)
        if verbatim is None:
            from docx.enum.style import WD_STYLE_TYPE
            verbatim = document.styles.add_style("Verbatim Char", WD_STYLE_TYPE.CHARACTER)
            verbatim.element.set(qn("w:styleId"), "VerbatimChar")
        code_fonts = document.styles["programCode_display"].element.xpath("./w:rPr/w:rFonts")
        if code_fonts:
            properties = verbatim.element.get_or_add_rPr()
            for old in properties.findall(qn("w:rFonts")):
                properties.remove(old)
            fonts = OxmlElement("w:rFonts")
            for name in ("ascii", "hAnsi"):
                fonts.set(qn("w:" + name), code_fonts[0].get(qn("w:" + name)) or "Courier New")
            properties.insert(0, fonts)
        # Print magazines run in greyscale: drop Pandoc's pale highlight
        # colours and shading from its token styles, keeping bold and italic.
        for style in document.styles:
            if style.name.endswith("Tok") and style.element.rPr is not None:
                for name in ("color", "shd", "highlight"):
                    for child in style.element.rPr.findall(qn("w:" + name)):
                        style.element.rPr.remove(child)
        base_points = 10.0
        for paragraph in paragraphs[body_index:]:
            if paragraph.style.name != "Source Code":
                continue
            longest = max((len(line) for line in paragraph.text.splitlines()), default=0)
            if not longest:
                continue
            # Courier New advances 0.6 em per character.
            fits = [(points, room) for room in (column_width, full_width) for points in (base_points, 9.0, 8.0)
                    if longest * 0.6 * points * 12700 <= room]
            points, room = fits[0] if fits else (8.0, full_width)
            if points != base_points:
                for run in paragraph.runs:
                    run.font.size = Pt(points)
            if room == full_width:
                span_full_width(paragraph._p, paragraph._p)
            code_blocks.append({"longest_line": longest, "points": points,
                                "width": "full" if room == full_width else "column",
                                "lines_wrap": not fits})

    # Tables need the full printable width. Retain exact content and surround
    # them with the template's own one-column section, then return to its body.
    def table_caption(paragraph):
        return (paragraph.style.name in {"TableCaption", "Table Caption"} or
                re.match(r"^Table\s+\d+[.:]\s*\S", paragraph.text.strip(), re.I))

    for table in document.tables:
        previous = table._tbl.getprevious()
        preceding = []
        candidate = previous
        while candidate is not None and candidate.tag == qn("w:p"):
            paragraph = Paragraph(candidate, document._body)
            preceding.append(paragraph)
            if paragraph.text.strip():
                break
            candidate = candidate.getprevious()
        if not preceding or not table_caption(preceding[-1]):
            following = table._tbl.getnext()
            while following is not None and following.tag == qn("w:p"):
                paragraph = Paragraph(following, document._body)
                if paragraph.text.strip():
                    if table_caption(paragraph):
                        # Markdown may place the caption after the table. The
                        # publisher's source places it before; move the exact
                        # XML so text, callouts and runs remain intact.
                        table._tbl.addprevious(following)
                        preceding = [paragraph]
                    break
                following = following.getnext()
        if preceding and table_caption(preceding[-1]):
            for paragraph in preceding:
                paragraph.paragraph_format.keep_with_next = True
            caption = preceding[-1]
            caption.style = document.styles["TableCaption"]
            caption.alignment = WD_ALIGN_PARAGRAPH.LEFT
            caption.paragraph_format.keep_together = True
            # A sectPr ends the section containing its paragraph. Put the
            # two-column ending BEFORE the caption, so caption and table share
            # the following one-column section instead of splitting widths.
            anchor = caption._p
        else:
            anchor = table._tbl
        # Keep the section break off scientific prose. Word can otherwise
        # distribute the last line of a justified paragraph before the table.
        span_full_width(anchor, table._tbl, gap=10)
        width = full_width
        for column in table.columns:
            column.width = width // len(table.columns)
        for index, row in enumerate(table.rows):
            properties = row._tr.get_or_add_trPr()
            if index == 0 and properties.find(qn("w:tblHeader")) is None:
                properties.append(OxmlElement("w:tblHeader"))
            if properties.find(qn("w:cantSplit")) is None:
                properties.append(OxmlElement("w:cantSplit"))
            for cell in row.cells:
                cell.width = width // len(row.cells)
                for paragraph in cell.paragraphs:
                    if paragraph.style.name.casefold() in {"source code", "code"}:
                        continue  # Keep highlighted program literals out of citation typography.
                    paragraph.style = document.styles["Para"]
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
                    paragraph.paragraph_format.first_line_indent = 0
                    if properties.find(qn("w:tblHeader")) is not None:
                        paragraph.paragraph_format.keep_with_next = True
                        for run in paragraph.runs:
                            run.bold = True
    # These reference headers include literal HEAD / editor / sample copyright.
    # Word balances the columns of a section that ends in a continuous break,
    # but not the document's last section, so the last page could fill its left
    # column and leave the right one empty. Close the body with such a break.
    closing = OxmlElement("w:p")
    closing_properties = closing.get_or_add_pPr()
    closing_spacing = OxmlElement("w:spacing")
    for name, value in (("before", "0"), ("after", "0"), ("line", "1"), ("lineRule", "exact")):
        closing_spacing.set(qn("w:" + name), value)
    closing_properties.append(closing_spacing)
    closing_properties.append(deepcopy(body))
    body_element[-1].addprevious(closing)
    # Populate the author's actual submission kind without importing samples.
    for section in document.sections:
        for header in (section.header, section.first_page_header, section.even_page_header):
            for child in list(header._element):
                header._element.remove(child)
            header.add_paragraph("Feature Article", style="Header")
    # A {.wide} request outside the body leaves no marker in the picture title.
    for properties in document._element.xpath(".//wp:docPr[starts-with(@title, 'think-tank:wide')]"):
        rest = properties.get("title")[len("think-tank:wide"):].strip()
        if rest:
            properties.set("title", rest)
        else:
            del properties.attrib["title"]
    citation_proof = _citation_typography(document, reference, software=citation_style == "superscript_outside_punctuation")
    document.save(output)
    checked = Document(output)
    if checked.paragraphs[0].style.name != "Title_document" or not any(
            s._sectPr.find(qn("w:cols")).get(qn("w:num")) == "2" for s in checked.sections):
        raise ValueError("Native magazine template structure was not retained")
    return {"style_mapping": "Publisher Title_document, Authors, Abstract, Para, numbered heading styles and Bib_entry",
            "layout": "Publisher one-column front matter and two-column body; tables span the printable width",
            "adaptations": ["Removed publisher sample artwork, editor placeholders and sample text",
                            "Feature Article running header; requested native page and line numbering",
                            "Left-aligned section headings stay with the following paragraph",
                            "Table captions share the table's full-width section; first header rows repeat with bold labels",
                            "Following table captions retain exact content above the table; section boundaries do not modify prose paragraphs",
                            "Abstract text aligned left to avoid distributed final-line spacing",
                            "Oversized body images shrink proportionally to the publisher column width and printable page height",
                            "Figures marked {.wide}, and landscape figures that would lose over a third of their size in one column, span both columns",
                            "A paragraph beginning 'Figure N.' after an image is its caption; the image's alt text stays as its description only",
                            "Code blocks use the publisher's Courier New code style in black (no highlight colours), shrink to at most 8 pt, and span both columns when a line is still too long",
                            "Publisher-specific native citation typography and numbered-period reference labels"],
            "citation_typography": citation_proof,
            "figures": {"full_width": wide_figures, "column": column_figures},
            "code_blocks": code_blocks,
            "font_policy": "Official font names retained; Microsoft Word substitutes locally unavailable fonts. Exact proprietary font fidelity is not attested."}


MAC_WORD_ID = "com.microsoft.Word"
MAC_SCRIPT = ROOT / "render-word-mac.applescript"
METRIC_KEYS = ("pages", "whole_words", "abstract_words", "reference_count", "reference_heading_found", "body_words",
               "body_table_words", "body_tables", "tables", "figures", "body_figures")


def word_backend() -> str | None:
    """The native Word automation route for this platform, or None."""
    if os.name == "nt":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return None


# Both IEEE magazine templates share these styles; render-word.ps1 uses the same defaults.
MAC_STYLE_ARGUMENTS = ("ReferenceHead", "Bib_entry", "Abstract\u2014", "Helvetica-Light,Cheltenham-Book")


def _mac_staging_root() -> Path:
    """Word for Mac is sandboxed: files outside its container trigger a manual
    file-access prompt that blocks automation. Stage exact copies inside it."""
    container = Path.home() / "Library" / "Containers" / MAC_WORD_ID / "Data"
    if not container.is_dir():
        raise ValueError("Microsoft Word for Mac was not found or has never been opened; open Word once, then retry")
    root = container / "Library" / "Caches" / "think-tank"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _run_mac_word(mode: str, staged_docx: Path, staged_pdf: Path | None, venue_id: str) -> tuple[list[str], dict, str]:
    heading, entry, label, fonts = MAC_STYLE_ARGUMENTS
    command = ["osascript", str(MAC_SCRIPT.resolve()), mode, str(staged_docx), str(staged_pdf or ""), heading, entry, label, fonts]
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240,
                                check=False)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Microsoft Word for Mac automation timed out after 240 seconds") from exc
    except FileNotFoundError as exc:
        raise ValueError("osascript is unavailable; native Word automation on macOS needs the system osascript") from exc
    if result.returncode:
        raise ValueError("Microsoft Word for Mac automation failed: " + result.stderr[:1500])
    try:
        details = json.loads(result.stdout.strip())
    except json.JSONDecodeError as exc:
        raise ValueError("Microsoft Word for Mac returned unreadable automation output") from exc
    return command, details, result.stderr


def _mac_word_pdf(docx: Path, output: Path, venue_id: str) -> dict:
    ensure_unlinked(docx)
    ensure_unlinked(output)
    if output.exists():
        raise ValueError("PDF export refuses an existing output file")
    source_sha = digest_file(docx)
    temporary = Path(mkdtemp(prefix="render-", dir=_mac_staging_root()))
    try:
        staged_docx, staged_pdf = temporary / "source.docx", temporary / "rendered.pdf"
        shutil.copyfile(docx, staged_docx)
        if digest_file(staged_docx) != source_sha:
            raise ValueError("The staged Word rendering source differs from the native export")
        command, details, diagnostics = _run_mac_word("render", staged_docx, staged_pdf, venue_id)
        if not staged_pdf.is_file():
            raise ValueError("Microsoft Word for Mac reported success but produced no PDF")
        if digest_file(staged_docx) != source_sha:
            raise ValueError("The staged Word document changed during its read-only rendering")
        shutil.copyfile(staged_pdf, output)
    finally:
        shutil.rmtree(temporary, ignore_errors=True)
    if digest_file(docx) != source_sha:
        output.unlink(missing_ok=True)
        raise ValueError("The official Word document changed during its read-only PDF rendering")
    return {"engine": "Microsoft Word for Mac AppleScript save as PDF", "command": command,
            "source_docx_sha256": source_sha, "renderer_script_sha256": digest_file(MAC_SCRIPT),
            "source_docx_path": str(docx.resolve()), "exact_staged_copy": True,
            "read_only": details.get("read_only") is True, "visible": None, "macros_disabled": None,
            "diagnostics": diagnostics, "word": details}


def _mac_measure_word(docx: Path, venue_id: str) -> dict:
    ensure_unlinked(docx)
    source_sha = digest_file(docx)
    temporary = Path(mkdtemp(prefix="metrics-", dir=_mac_staging_root()))
    try:
        staged = temporary / "source.docx"
        shutil.copyfile(docx, staged)
        _, metrics, _ = _run_mac_word("metrics", staged, None, venue_id)
        if digest_file(staged) != source_sha or digest_file(docx) != source_sha:
            raise ValueError("The official Word source or its staged copy changed during read-only statistics")
    finally:
        shutil.rmtree(temporary, ignore_errors=True)
    if metrics.get("read_only") is not True:
        raise ValueError("Microsoft Word for Mac did not confirm opening the exact manuscript read-only")
    missing = [key for key in METRIC_KEYS if key not in metrics]
    if missing:
        raise ValueError("Microsoft Word for Mac statistics are incomplete (" + ", ".join(missing) + "); native counts remain unverified")
    return {"engine": "Microsoft Word for Mac AppleScript compute statistics", "source_docx_sha256": source_sha,
            "source_unchanged": True, "visible": None, "macros_disabled": None,
            "renderer_script_sha256": digest_file(MAC_SCRIPT), "metrics": metrics}


def word_pdf(docx: Path, output: Path, *, venue_id: str = "ieee-software") -> dict:
    """Render the exact exported Word bytes, never a generic PDF substitute."""
    backend = word_backend()
    if backend == "macos":
        return _mac_word_pdf(docx, output, venue_id)
    if backend != "windows":
        raise ValueError("Official-template PDF export requires Windows or macOS with Microsoft Word installed; the official Word file remains available")
    ensure_unlinked(docx)
    script = ROOT / "render-word.ps1"
    shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    ensure_unlinked(output)
    if output.exists():
        raise ValueError("PDF export refuses an existing output file")
    source_sha = digest_file(docx)
    # Word's COM path handling is more restrictive than the workflow's native
    # artifact paths. Render an exact short-path copy, then retain those bytes.
    with TemporaryDirectory(prefix="paperfactory-word-") as temporary:
        staged_docx, staged_pdf = Path(temporary) / "source.docx", Path(temporary) / "rendered.pdf"
        shutil.copyfile(docx, staged_docx)
        if digest_file(staged_docx) != source_sha:
            raise ValueError("The short-path Word rendering source differs from the native export")
        command = [str(shell), "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script.resolve()),
                   "-SourceDocx", str(staged_docx), "-OutputPdf", str(staged_pdf)]
        try:
            result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired as exc:
            output.unlink(missing_ok=True)
            raise ValueError("Hidden Microsoft Word PDF export timed out after 180 seconds") from exc
        if result.returncode or not staged_pdf.is_file():
            output.unlink(missing_ok=True)
            raise ValueError("Official Word-template PDF rendering failed; Microsoft Word must be installed: " + result.stderr[:1500])
        if digest_file(staged_docx) != source_sha:
            raise ValueError("The short-path Word document changed during its read-only rendering")
        shutil.copyfile(staged_pdf, output)
    if digest_file(docx) != source_sha:
        output.unlink(missing_ok=True)
        raise ValueError("The official Word document changed during its read-only PDF rendering")
    return {"engine": "Microsoft Word COM ExportAsFixedFormat", "command": command,
            "source_docx_sha256": source_sha, "renderer_script_sha256": digest_file(script),
            "source_docx_path": str(docx.resolve()), "exact_short_path_copy": True,
            "read_only": True, "visible": False, "macros_disabled": True,
            "diagnostics": result.stderr, "word": json.loads(result.stdout.lstrip("\ufeff").strip())}


def measure_word(docx: Path, *, venue_id: str = "ieee-software") -> dict:
    """Measure a short exact copy with the same hidden, read-only Word process.

    This opens neither the original nor an interactive Word window and never
    saves a document. It uses the renderer's native-profile isolation fix.
    """
    backend = word_backend()
    if backend == "macos":
        return _mac_measure_word(docx, venue_id)
    if backend != "windows":
        raise ValueError("Definitive native Word counts require Windows or macOS with Microsoft Word installed")
    ensure_unlinked(docx)
    script = ROOT / "render-word.ps1"
    shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    source_sha = digest_file(docx)
    with TemporaryDirectory(prefix="paperfactory-wordmetrics-") as temporary:
        staged = Path(temporary) / "source.docx"
        shutil.copyfile(docx, staged)
        command = [str(shell), "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script.resolve()),
                   "-SourceDocx", str(staged), "-MetricsOnly"]
        try:
            result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Hidden read-only Microsoft Word statistics timed out after 180 seconds") from exc
        if result.returncode:
            raise ValueError("Native Word statistics failed: " + result.stderr[:1500])
        if digest_file(staged) != source_sha or digest_file(docx) != source_sha:
            raise ValueError("The official Word source or its exact copy changed during read-only statistics")
        metrics = json.loads(result.stdout.lstrip("\ufeff").strip())
        if metrics.get("read_only") is not True:
            raise ValueError("Native Word statistics did not open the exact manuscript read-only")
    return {"engine": "Microsoft Word COM ComputeStatistics", "source_docx_sha256": source_sha,
            "source_unchanged": True, "visible": False, "macros_disabled": True,
            "renderer_script_sha256": digest_file(script), "metrics": metrics}

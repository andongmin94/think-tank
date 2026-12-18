"""Deterministic official-template output for an agent-written manuscript.

The Markdown is the canonical authored source. This adapter copies it byte for
byte, applies the retained publisher template through existing converters, and
records native measurements and exact artifact bindings. It never drafts prose, starts a model, or infers author approval.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

from _publication_convert import READING_NOTICE, convert_docx, convert_reading_docx, image_sources, pandoc_binary
from _publication_checks import compliance_report, render_pdf_pages, validate_manuscript
from _publication_templates import official_template, word_pdf
from _publication_files import digest_file, ensure_unlinked
from _publication_text import mask_code
from _author_profile import normalize_profile
from _publication_venues import EXPORT_VENUES


def crowded_figures(text: str) -> list[str]:
    """Figures and captions that run into the neighbouring text in the source.

    Without a blank line the image, its caption and that text become one
    paragraph. It then moves into the figure's frame, where Word clips it, while
    the PDF still contains the words.
    """
    lines = mask_code(text).split("\n")
    original = text.split("\n")
    blank = [not line.strip() for line in original]
    found = []
    for index, line in enumerate(lines):
        after = index + 1 < len(lines) and not blank[index + 1]
        if re.fullmatch(r"!\[.*\]\(.*\)(?:\{[^}]*\})?\s*", line):
            if index and not blank[index - 1] or after:
                found.append(f"line {index + 1}: put a blank line before and after the image")
        elif re.match(r"[*_]*(?:Figure|Fig\.)\s+\d+[.:]", line) and after:
            # A caption wrapped in the source goes on in the next line; a long one-line caption does not.
            if len(line) > 100 or re.match(r"\s*(?:```|~~~|\||#|!\[)", original[index + 1]):
                found.append(f"line {index + 1}: put a blank line after the caption")
    return found


def _read_inputs(manuscript: Path, profile: Path | None):
    ensure_unlinked(manuscript)
    if manuscript.suffix.lower() != ".md":
        raise ValueError("The canonical manuscript must be a Markdown (.md) file")
    source = manuscript.read_bytes()
    text = source.decode("utf-8-sig")
    if not text.strip():
        raise ValueError("The canonical manuscript is empty")
    crowded = crowded_figures(text.replace("\r\n", "\n"))
    if crowded:
        raise ValueError("Figure or caption runs into the text next to it and would be clipped; " + "; ".join(crowded))
    author_source = None
    if profile is not None:
        ensure_unlinked(profile)
        author_source = profile.read_bytes()
    author = normalize_profile(json.loads(author_source.decode("utf-8-sig"))) if author_source is not None else {}
    return source, text, author_source, author


def preflight(manuscript: Path, venue_id: str, *, profile: Path | None = None,
              template_path: Path | None = None, bibliography: Path | None = None,
              pandoc: str | None = None, resource_dir: Path | None = None) -> dict:
    """Read-only Markdown estimates and retained-template verification; no Word."""
    if venue_id == "joss":
        if profile is not None or template_path is not None:
            raise ValueError("JOSS uses the authored YAML metadata and bundled syntax reference; --profile and --template do not apply")
        from _publication_joss import preflight as source_preflight
        return source_preflight(manuscript, bibliography=bibliography, pandoc=pandoc, resource_dir=resource_dir)
    if bibliography is not None:
        raise ValueError("--bibliography is for JOSS; Word venues retain numbered references in the manuscript")
    source, text, author_source, author = _read_inputs(manuscript, profile)
    template_path, template = official_template(venue_id, template_path)
    return {**validate_manuscript(text, venue_id, author),
            "mode": "skill_read_only_preflight",
            "manuscript_sha256": hashlib.sha256(source).hexdigest(),
            "author_input_sha256": hashlib.sha256(author_source).hexdigest() if author_source is not None else None,
            "author_metadata": author,
            "official_template": {**template, "path": str(template_path.resolve())},
            "native_word_measured": False, "model_calls_made_by_tool": 0}


# A page that ends this much short of the text area before a full-width figure
# counts as a placement gap (a share of the text height).
FLOAT_GAP = 0.1
FLOAT_ATTEMPTS = 4


def wide_figure_gaps(pdf: Path, labels: list[str]) -> dict[int, dict]:
    """Where each full-width figure printed, and how empty the page before it ends.

    labels are the receipt's full-width caption starts, in document order.
    Header and footer bands (top 6%, bottom 8%) are ignored; the text area is
    taken from the fullest pages. Returns {figure order: {page, gap, chars_per_page}}.
    """
    import pypdfium2
    document = pypdfium2.PdfDocument(str(pdf))
    try:
        pages = []
        for page in document:
            height = page.get_height()
            text = page.get_textpage()
            boxes = [text.get_charbox(i) for i in range(text.count_chars())]
            boxes = [b for b in boxes if 0.08 * height < b[1] and b[3] < 0.94 * height and b[3] > b[1]]
            pages.append({"text": " ".join(text.get_text_range().split()),
                          "bottom": min((b[1] for b in boxes), default=None),
                          "top": max((b[3] for b in boxes), default=None), "chars": len(boxes)})
            text.close()
            page.close()
    finally:
        document.close()
    filled = [p for p in pages[1:-1] if p["bottom"] is not None] or [p for p in pages if p["bottom"] is not None]
    floor = min(p["bottom"] for p in filled)
    ceiling = max(p["top"] for p in filled)
    per_page = max(p["chars"] for p in filled)
    found = {}
    for order, label in enumerate(labels, start=1):
        needle = " ".join(label.split())[:30]
        page = next((i for i, p in enumerate(pages) if needle and needle in p["text"]), None)
        if page is None:
            continue
        before = pages[page - 1] if page > 0 else None
        gap = 0.0
        if before is not None and before["bottom"] is not None and page - 1 > 0:
            gap = round(max(0.0, (before["bottom"] - floor) / (ceiling - floor)), 3)
        found[order] = {"label": label, "page": page + 1, "gap": gap, "chars_per_page": per_page}
    return found


def stranded_headings(pdf: Path, text: str) -> list[dict]:
    """Headings printed as the last line of a column, apart from their text.

    Word keeps a heading with the next paragraph, except when that paragraph
    holds a full-width figure's anchor and moves to the next page with it.
    """
    import pypdfium2

    def key(value):
        return "".join(character for character in value.casefold() if character.isalnum())

    headings = {}
    for match in re.finditer(r"(?m)^#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$", mask_code(text)):
        # Masking keeps offsets; take the title, inline code included, from the text.
        line = text[match.start():].split("\n", 1)[0]
        title = re.sub(r"\s*\{[^}]*\}$", "", line.strip().strip("#").strip())
        headings[key(title)] = title
    found = []
    document = pypdfium2.PdfDocument(str(pdf))
    try:
        for number, page in enumerate(document, start=1):
            width, height = page.get_size()
            content = page.get_textpage()
            rows = [(content.get_charbox(i), content.get_text_range(i, 1)) for i in range(content.count_chars())]
            rows = [(b, c) for b, c in rows if 0.08 * height < b[1] and b[3] < 0.94 * height and b[3] > b[1]]
            for column, side in (("left", [r for r in rows if (r[0][0] + r[0][2]) / 2 < width / 2]),
                                 ("right", [r for r in rows if (r[0][0] + r[0][2]) / 2 >= width / 2])):
                if not side:
                    continue
                floor = min(b[1] for b, _ in side)
                last = key("".join(c for b, c in side if (b[1] + b[3]) / 2 < floor + 8))
                # A heading wrapped over several lines ends with this line.
                title = headings.get(last) or next(
                    (t for k, t in headings.items() if len(last) >= 8 and k.endswith(last)), None)
                if title:
                    found.append({"heading": title, "page": number, "column": column})
            content.close()
            page.close()
    finally:
        document.close()
    return found


def short_columns(pdf: Path) -> list[dict]:
    """Text columns that end well above the foot of their page, except on the last page.

    A column counts when it stops more than FLOAT_GAP of the text height above
    the lowest line of the fullest pages. Returns {page, column, gap}.
    """
    import pypdfium2
    document = pypdfium2.PdfDocument(str(pdf))
    bottoms, tops = [], []
    try:
        for page in document:
            width, height = page.get_size()
            content = page.get_textpage()
            boxes = [content.get_charbox(i) for i in range(content.count_chars())]
            boxes = [b for b in boxes if 0.08 * height < b[1] and b[3] < 0.94 * height and b[3] > b[1]]
            sides = ([b for b in boxes if (b[0] + b[2]) / 2 < width / 2], [b for b in boxes if (b[0] + b[2]) / 2 >= width / 2])
            bottoms.append([min((b[1] for b in side), default=None) for side in sides])
            tops.extend(b[3] for b in boxes)
            content.close()
            page.close()
    finally:
        document.close()
    lines = [value for page in bottoms for value in page if value is not None]
    if len(bottoms) < 2 or not lines:
        return []
    floor, ceiling = min(lines), max(tops)
    found = []
    for number, page in enumerate(bottoms[:-1], start=1):
        for side, bottom in zip(("left", "right"), page, strict=True):
            gap = round(((ceiling if bottom is None else bottom) - floor) / (ceiling - floor), 3)
            if gap > FLOAT_GAP:
                found.append({"page": number, "column": side, "gap": gap})
    return found


def _write_json(path: Path, value: dict) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def export(manuscript: Path, venue_id: str, output_dir: Path, *,
           profile: Path | None = None, pandoc: str | None = None,
           resource_dir: Path | None = None, template_path: Path | None = None,
           bibliography: Path | None = None, docx_only: bool = False) -> dict:
    """Create a new direct-authoring delivery; an existing directory is refused.

    Failed conversions leave their new directory available for diagnosis. No
    prior artifact is removed, rewritten, adopted, or used as a fallback.
    """
    if venue_id == "joss":
        if docx_only:
            raise ValueError("--docx-only is for Word venues; JOSS exports authored source files")
        if profile is not None or template_path is not None:
            raise ValueError("JOSS uses the authored YAML metadata and bundled syntax reference; --profile and --template do not apply")
        from _publication_joss import export as source_export
        return source_export(manuscript, output_dir, bibliography=bibliography, pandoc=pandoc, resource_dir=resource_dir)
    if bibliography is not None:
        raise ValueError("--bibliography is for JOSS; Word venues retain numbered references in the manuscript")
    source, text, author_source, author = _read_inputs(manuscript, profile)
    source_sha = hashlib.sha256(source).hexdigest()
    template_path, template = official_template(venue_id, template_path)
    binary = pandoc_binary(pandoc)
    ensure_unlinked(output_dir)
    if output_dir.exists():
        raise FileExistsError("Output directory must be new: " + str(output_dir))
    stem = "manuscript-" + venue_id
    images = image_sources(manuscript, text, binary=binary, resource_dir=resource_dir,
                           reserved={"manuscript.md", "authors.json", stem + ".docx", stem + ".pdf",
                                     "conversion-receipts.json", "format-report.json", "provenance.json",
                                     "manifest.json", "pages"})
    output_dir.mkdir(parents=True, exist_ok=False)
    output_dir = output_dir.resolve()
    retained_source = output_dir / "manuscript.md"
    with retained_source.open("xb") as stream:
        stream.write(source)
    if author_source is not None:
        with (output_dir / "authors.json").open("xb") as stream:
            stream.write(author_source)
    for relative, (_, data) in images.items():
        target = output_dir / relative
        ensure_unlinked(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)

    docx, pdf = output_dir / (stem + ".docx"), output_dir / (stem + ".pdf")
    # Convert the retained source and images so this delivery can be moved and
    # regenerated without the original resource directory or changed links.
    # A full-width figure floats to the top of the page holding its anchor. When
    # the anchor sits low on a page, Word moves both to the next page and leaves
    # the rest empty. Measure the rendered PDF and, for such a figure, anchor it
    # after enough following text to fill that page, then render again.
    import pypdfium2
    fill, placements = {}, []
    for attempt in range(FLOAT_ATTEMPTS):
        if attempt:
            docx.unlink()
            pdf.unlink()
        docx_receipt = convert_docx(retained_source, docx, pandoc=str(binary), venue_id=venue_id,
                                    template_path=template_path, float_fill=dict(fill) or None)
        if docx_only:
            break
        rendered = word_pdf(docx, pdf, venue_id=venue_id)
        try:
            short = short_columns(pdf)
        except pypdfium2.PdfiumError:
            short = None  # Not measured; rendering the pages reports the unreadable file.
        labels = docx_receipt["official_template"].get("figures", {}).get("full_width", [])
        if not labels:
            break
        gaps = wide_figure_gaps(pdf, labels)
        stranded = stranded_headings(pdf, text)
        placements.append({"float_fill_chars": dict(fill), "figures": list(gaps.values()),
                           "stranded_headings": stranded, "short_columns": short})
        # A heading left alone at the foot of the page before the figure needs
        # the same remedy as a gap: text that follows it, before the anchor.
        # So does one short column there, and a figure on page 1, where a float
        # goes to the top of the page: above the title.
        pages = {row["page"] for row in stranded}
        empty = {}
        for row in short or []:
            empty[row["page"]] = empty.get(row["page"], 0) + row["gap"] / 2
        for row in gaps.values():
            row["gap"] = max(row["gap"], round(empty.get(row["page"] - 1, 0), 3))
            row["above_title"] = row["page"] == 1
        uneven = set(empty)
        open_gaps = {order: row for order, row in gaps.items()
                     if row["gap"] > FLOAT_GAP or row["above_title"] or row["page"] - 1 in pages | uneven}
        if not open_gaps or attempt == FLOAT_ATTEMPTS - 1:
            break
        for order, row in open_gaps.items():
            share = 0.5 if row["above_title"] else row["gap"] * 1.15
            fill[order] = fill.get(order, 0) + round(share * row["chars_per_page"]) + 150
    if placements:
        docx_receipt["full_width_figure_placement"] = {
            "attempts": placements, "gap_threshold": FLOAT_GAP,
            "unresolved": [row for row in placements[-1]["figures"] if row["gap"] > FLOAT_GAP or row["above_title"]],
            "stranded_headings": placements[-1]["stranded_headings"]}
    if not docx_only:
        docx_receipt["short_columns"] = short
    receipts = {"docx": docx_receipt}
    if not docx_only:
        receipts["pdf"] = {"engine": "Microsoft Word PDF of the exact saved official-template DOCX",
                           "input_sha256": source_sha, "output_sha256": digest_file(pdf),
                           "official_template": docx_receipt["official_template"],
                           "source_docx_sha256": digest_file(docx), "word_rendering": rendered}
    _write_json(output_dir / "conversion-receipts.json", receipts)
    if docx_only:
        report = preflight(retained_source, venue_id, profile=profile, template_path=template_path)
        pending = "Native Microsoft Word measurement, Word PDF rendering and all-page visual review were not performed."
        report["items"].append({"id": "native_word_pdf", "label": "native word pdf",
                                "status": "pending", "stage": "native", "reason": pending,
                                "source_url": template["download_url"]})
        report["pending"].append(pending)
        report.update(mode="skill_docx_export", content_format_passed=False, submission_ready=False,
                      word_measurement=None, page_qa=None,
                      binding={"markdown_sha256": source_sha, "docx_sha256": digest_file(docx),
                               "template_sha256": template["sha256"],
                               "template_provenance_sha256": template["provenance_sha256"]})
    else:
        report = compliance_report(retained_source, docx, venue_id, pdf=pdf,
                                   qa_root=output_dir / "pages", author_metadata=author,
                                   conversion_receipts=receipts, template_path=template_path)
    if manuscript.read_bytes() != source or retained_source.read_bytes() != source:
        raise ValueError("The canonical manuscript changed during direct export")
    if profile is not None and profile.read_bytes() != author_source:
        raise ValueError("The supplied author metadata changed during direct export")
    for relative, (path, data) in images.items():
        target = output_dir / relative
        ensure_unlinked(path)
        ensure_unlinked(target)
        if path.read_bytes() != data or target.read_bytes() != data:
            raise ValueError("A referenced image changed during direct export: " + relative)
    if digest_file(template_path) != template["sha256"]:
        raise ValueError("The official template changed during direct export")
    _write_json(output_dir / "format-report.json", report)
    provenance = {
        "mode": "direct_agent_authored_markdown_docx_export" if docx_only else "direct_agent_authored_markdown_native_export",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "input": {"path": str(manuscript.resolve()), "sha256": source_sha},
        "author_input": {"path": str(profile.resolve()), "sha256": hashlib.sha256(author_source).hexdigest()} if author_source is not None else None,
        "author_metadata": author,
        "official_template": {**template, "path": str(template_path.resolve())},
        "pandoc": {"path": str(binary), "sha256": digest_file(binary)},
        "python": sys.executable,
        "research_automation_invoked": False,
        "model_calls_made_by_tool": 0,
        "writing_performed_by_tool": False,
        "author_approval_inferred": False,
        "actual_submission_performed": False,
        "scope": ("DOCX conversion and read-only manuscript preflight only; no native Word measurement, PDF or page review. " if docx_only else "Deterministic formatting and native QA only. ") + "Direct-agent research and model use must be documented separately. Retained guidance/template dates do not establish current publisher availability. Visual page review and author declarations remain separate.",
    }
    _write_json(output_dir / "provenance.json", provenance)
    manifest = {"algorithm": "SHA-256", "scope": "Direct-authoring delivery; excludes this manifest.",
                "manuscript_sha256": source_sha,
                "files": [{"path": path.relative_to(output_dir).as_posix(), "bytes": path.stat().st_size,
                           "sha256": digest_file(path)}
                          for path in sorted(output_dir.rglob("*")) if path.is_file()]}
    _write_json(output_dir / "manifest.json", manifest)
    return {"output_dir": str(output_dir), "manuscript": str(retained_source),
            "docx": str(docx), "pdf": None if docx_only else str(pdf),
            "format_report": str(output_dir / "format-report.json"),
            **({"prefilter_passed": report["prefilter_passed"], "native_word_measured": False} if docx_only else {}),
            "content_format_passed": report["content_format_passed"],
            "submission_ready": report["submission_ready"],
            "visual_review_status": (report.get("page_qa") or {}).get("visual_review_status", "pending")}


def _conversion_records(manuscript: Path, output_dir: Path, outputs: list[Path], extra: list[str], pandoc: str | None) -> list[str]:
    """One record per output that the bundle accepts, binding the manuscript and what it is built from.

    Beside the manuscript and its figures these are a figure's SVG source and a
    bibliography of the manuscript's name, when they exist, and the files named in extra.
    """
    from submission_support import record_conversion
    root = manuscript.parent.resolve()
    images = image_sources(manuscript, manuscript.read_text(encoding="utf-8-sig"), binary=pandoc_binary(pandoc),
                           resource_dir=None, reserved=set())
    inputs = [manuscript.name, *images, *extra]
    inputs += [name for name in (manuscript.with_suffix(".bib").name, *(str(Path(image).with_suffix(".svg").as_posix()) for image in images))
               if (root / name).is_file()]
    inputs = list(dict.fromkeys(inputs))
    return [Path(record_conversion(root, inputs, output.relative_to(root).as_posix(),
                                   output_dir / ("conversion-" + output.suffix[1:]))["output_dir"]).relative_to(root).as_posix()
            + "/conversion.json" for output in outputs]


def reading_copy(manuscript: Path, output_dir: Path, *, pandoc: str | None = None,
                 resource_dir: Path | None = None, docx_only: bool = False, inputs: list[str] | None = None) -> dict:
    """Plain DOCX, Word PDF and page images for a venue without a retained template.

    For reading and page inspection only: the venue's own template is not applied.
    """
    ensure_unlinked(manuscript)
    ensure_unlinked(output_dir)
    if not manuscript.is_absolute() or not output_dir.is_absolute():
        raise ValueError("Use absolute input and output paths")
    if output_dir.exists():
        raise FileExistsError("Output directory must be new: " + str(output_dir))
    output_dir.mkdir(parents=True)
    output_dir = output_dir.resolve()
    docx, pdf = output_dir / "reading-copy.docx", output_dir / "reading-copy.pdf"
    receipt = {"notice": READING_NOTICE, "official_template_applied": False, "submission_ready": False,
               "docx": convert_reading_docx(manuscript, docx, pandoc=pandoc,
                                            resource_dir=resource_dir or manuscript.parent.resolve())}
    result = {"notice": READING_NOTICE, "output_dir": str(output_dir), "docx": str(docx), "pdf": None,
              "pages": None, "page_issues": None, "official_template_applied": False, "submission_ready": False}
    if not docx_only:
        receipt["pdf"] = word_pdf(docx, pdf)
        receipt["pages"] = render_pdf_pages(pdf, output_dir / "pages")
        result.update(pdf=str(pdf), pages=receipt["pages"]["page_count"], page_issues=receipt["pages"]["issues"],
                      page_images=str(output_dir / "pages"))
    _write_json(output_dir / "reading-copy.json", receipt)
    base = manuscript.resolve().parent
    if output_dir.resolve().is_relative_to(base) and (resource_dir is None or Path(resource_dir).resolve().is_relative_to(base)):
        result["conversion_records"] = _conversion_records(manuscript, output_dir, [docx, *([] if docx_only else [pdf])],
                                                           inputs or [], pandoc)
    else:  # A bundle names its files relative to one folder; outside it there is nothing to bind.
        result["conversion_records"] = []
        result["conversion_note"] = ("No conversion record: the output folder is outside the manuscript's folder or the figures "
                                     "come from another one. Run submission_support.py record-conversion before bundling.")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("preflight", "export"):
        command = commands.add_parser(name)
        command.add_argument("--manuscript", type=Path, required=True)
        command.add_argument("--venue", choices=EXPORT_VENUES, required=True)
        command.add_argument("--profile", type=Path)
        command.add_argument("--template", type=Path, help="Absolute path to a copy of the bundled official Word template; exact retained SHA required")
        command.add_argument("--bibliography", type=Path, help="JOSS original BibTeX file; defaults to paper.bib beside the manuscript")
        command.add_argument("--pandoc", help="Existing absolute Pandoc executable; otherwise uses an installed Pandoc")
        command.add_argument("--resource-dir", type=Path, help="Existing absolute directory for authored relative media")
        if name == "export":
            command.add_argument("--output-dir", type=Path, required=True)
            command.add_argument("--docx-only", action="store_true",
                                 help="Create official-template DOCX and reports without native Word/PDF; exit 0/1 reflects manuscript preflight, not native format approval")
    command = commands.add_parser("reading-copy", help="Plain DOCX and Word PDF for reading; not an official template")
    command.add_argument("--manuscript", type=Path, required=True)
    command.add_argument("--output-dir", type=Path, required=True)
    command.add_argument("--pandoc", help="Existing absolute Pandoc executable; otherwise uses an installed Pandoc")
    command.add_argument("--resource-dir", type=Path, help="Existing absolute directory for authored relative media")
    command.add_argument("--docx-only", action="store_true", help="Create the DOCX without Word: no PDF and no page images")
    command.add_argument("--inputs", nargs="*", default=[], help="Other authored files to bind in the conversion records, "
                         "relative to the manuscript's folder (figures, their SVG sources and NAME.bib are bound already)")
    args = parser.parse_args(argv)
    try:
        if args.command == "reading-copy":
            result = reading_copy(args.manuscript, args.output_dir, pandoc=args.pandoc,
                                  resource_dir=args.resource_dir, docx_only=args.docx_only, inputs=args.inputs)
            passed = not result["page_issues"]
        elif args.command == "preflight":
            result = preflight(args.manuscript, args.venue, profile=args.profile, template_path=args.template,
                               bibliography=args.bibliography, pandoc=args.pandoc, resource_dir=args.resource_dir)
            passed = result["prefilter_passed"]
        else:
            result = export(args.manuscript, args.venue, args.output_dir,
                            profile=args.profile, pandoc=args.pandoc, resource_dir=args.resource_dir,
                            template_path=args.template, bibliography=args.bibliography, docx_only=args.docx_only)
            passed = (result["prefilter_passed"] if args.docx_only else
                      result["source_package_passed"] if args.venue == "joss" else result["content_format_passed"])
    except (OSError, ValueError, ImportError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""English review manuscripts for JKACE and IEEE TLT. No submission or identity inference."""
import hashlib
from pathlib import Path
import re
from urllib.request import urlopen

from _publication_files import ensure_unlinked
from _publication_text import mask_code, section_headers

PORTALS = {"kace": "https://kace.jams.or.kr/co/main/jmMain.kci",
           "ieee-tlt": "https://ieee.atyponrex.com/dashboard?siteName=tlt"}
KACE_FORM = "https://kace.jams.or.kr/co/imgUp/downImg.kci?docuType=common&insiId=INS000001621&boarSequ=000000003213&bullScriSequ=000000134504&boarUploadSeq=000000045118"
FORM_SHA = "c63a5c254830c9cabe42086d19a3cfb1555e92f9e00de00d0416fc3a09d045b8"


def download_form(path: Path):
    ensure_unlinked(path)
    if path.suffix.lower() != ".hwp" or path.exists():
        raise ValueError("Choose a new .hwp file for the Korean journal review form")
    with urlopen(KACE_FORM, timeout=30) as response:
        content = response.read(2_000_000)
    if hashlib.sha256(content).hexdigest() != FORM_SHA:
        raise ValueError("JAMS file differs from the checked review form. Confirm the latest journal form in 자료실.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as file:
        file.write(content)
    return str(path)


def fields(text):
    sections = section_headers(text)
    title = re.match(r"\s*#\s+([^\n]+)", text)
    if not title or len(sections) < 2 or sections[0][1].casefold() != "abstract":
        raise ValueError("Start with # Title, ## Abstract, Keywords: and a level-two body section.")
    abstract = text[sections[0].end():sections[1].start()].strip()
    abstract, _, terms = abstract.partition("\nKeywords:")
    return dict(title=title[1].strip(), byline=text[title.end():sections[0].start()].strip(),
                abstract=abstract.strip(), keywords=[w.strip() for w in re.split("[;,]", terms) if w.strip()],
                body=text[sections[1].start():])


def checks(text, venue, pdf=None, tex=None):
    try:
        front = fields(text)
    except ValueError as exc:
        yield "front_matter", "failed", str(exc)
        return
    terms = front["keywords"]
    if not terms or (venue == "kace" and len(set(terms)) not in (5, 6)):
        yield "index_terms", "pending", ("Check the 5–6 keywords suggested by the review form." if venue == "kace"
                                         else "Check the Index Terms. Use a separate Keywords: line.")
    body = mask_code(front["body"])
    references = re.split(r"(?mi)^## +References\s*$", body, maxsplit=1)
    if len(references) == 1:
        yield "references", "pending", "Supply ## References with numbered entries and bracketed citations."
    else:
        numbers = re.findall(r"(?m)^\s*\[(\d+)\]", references[1])
        order = []
        for group in re.findall(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]", references[0]):
            for span in group.split(","):
                ends = re.split("[-–]", span)
                start, end = int(ends[0]), int(ends[-1])
                if not 1 <= start <= end <= len(numbers):
                    yield "citations", "failed", "A citation points outside the numbered reference list."
                    return
                order.extend(range(start, end + 1))
        expected = list(range(1, len(numbers) + 1))
        ok = bool(numbers) and list(map(int, numbers)) == expected == list(dict.fromkeys(order))
        yield "citations", "passed" if ok else "failed", (
            "Numbered references agree with first citation order." if ok else
            "Use [1], [2] … in first citation order. Start each reference on a new line with its number.")
    if venue == "kace":
        identity = front["byline"] or re.search(r"(?im)^\s*(?:authors?|affiliation|orcid)\s*:|[\w.+-]+@[\w.-]+\.\w+", text)
        yield "anonymous_review", "failed" if identity else "passed", (
            "Remove the byline, author fields and email addresses for anonymous review." if identity else
            "No byline or obvious contact field found. Manually inspect indirect identifiers.")
        if re.search("[가-힣]", text.split("## References")[0]):
            yield "english_review", "failed", "Use English only for the Word track. Korean manuscripts use the HWP form."
    else:
        if tex:
            clean = re.sub(r"(?m)(?<!\\)%.*$", "", tex.read_text(encoding="utf-8-sig"))
            if not re.search(r"\\documentclass\s*(?:\[[^]]*])?\s*\{IEEEtran\}", clean) or re.search(
                    r"\\documentclass\s*\[[^]]*\b(?:conference|onecolumn)\b", clean):
                yield "tlt_source", "failed", "Check IEEEtran journal mode against the current TLT LaTeX template."
        if pdf:
            import pypdfium2
            try:
                with pypdfium2.PdfDocument(str(pdf)) as document:
                    pages = len(document)
            except pypdfium2.PdfiumError as exc:
                raise ValueError("Unreadable TLT review PDF") from exc
            yield "tlt_pages", "pending" if pages > 14 else "passed", (
                f"{pages} PDF pages including references. Production budgets are 14 regular and 8 short. "
                "Check type, two-column layout and potential extra-page costs.")
        else:
            yield "review_pdf", "pending", "Attach the initial review PDF and check the production page budget."

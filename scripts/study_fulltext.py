"""Bind local, lawfully obtained texts to retrieved records and page-specific comparisons."""
from datetime import datetime, timezone
import re
import sys
import sysconfig
import unicodedata

from _publication_files import digest_file
from autoresearch import digest
from events import read, sha
import study_literature as literature
from study_prepare import write
from study_replication import checked, resolve_source


def normalized(str_):
    text = unicodedata.normalize("NFKC", str_).replace("\r", "")
    text = re.sub(r"[-\x02]\s*\n(?=[a-z])", "", text).replace("\x02", "")
    return " ".join(text.split())


def pages(path):
    if path.suffix.lower() == ".txt":
        return [normalized(t) for t in path.read_text(encoding="utf-8-sig").split("\f")]
    if path.suffix.lower() != ".pdf":
        raise ValueError("Use a local text PDF or UTF-8 page-separated text")
    # Paper Factory runs without site initialization. Use only the selected venv's package directory.
    if sys.flags.no_site and sys.prefix != sys.base_prefix:
        sys.path.append(sysconfig.get_path("purelib"))
    try:
        import pypdfium2 as pdf
    except ImportError as exc:
        raise ValueError("PDF reading requires pypdfium2 in the selected venv or use page-separated text") from exc
    with pdf.PdfDocument(path) as document:
        return [normalized(page.get_textpage().get_text_bounded()) for page in document]


def key(value):
    return "".join(c for c in normalized(value).casefold() if c.isalnum())


def has_bibliography(body):
    """Recognize bibliographies before long appendices as well as at the end."""
    middle = max(1,(len(body)-1)//2)
    end = " ".join(body[middle:])
    if re.search(r"\b(references|bibliography|literature cited)\b|참고\s*문헌", end, re.I):
        return True
    # A heading in running text is not enough. Confirm a sequence of dated entries.
    cited = re.search(r"\b(?:literatura citada|referências bibliográficas|bibliografía)\s+(?=1\s*\.)", end, re.I)
    if cited and all(re.search(fr"\b{k}\s*\.\s+[A-ZÀ-Ý].{{0,460}}?\b(?:18|19|20)\d{{2}}\b",
                               end[cited.end():cited.end()+1800]) for k in range(1,4)):
        return True
    # A mention in the main text is insufficient. Look for a heading immediately followed
    # by author names and several dated entries, as in proceedings with extensive appendices.
    author = r"\b[A-Z][\w’'-]+,\s+[A-Z]\."
    early = " ".join(body[1:middle])
    for heading in re.finditer(r"\b(?:References|Bibliography)\s+(?="+author+")", early):
        section = early[heading.end():heading.end()+2400]
        if len(re.findall(author+r".{0,420}?\b(?:18|19|20)\d{2}\b",section)) >= 3:
            return True
    # Require successive, substantial entries with publication years, not just citations in running text.
    entries = re.split(r"\[(\d+)\]\s+", end)
    for i in range(1,len(entries)-5,2):
        if [entries[i+j] for j in (0,2,4)] == ["1","2","3"] and all(
                25 <= len(entries[i+j]) <= 600 and re.search(r"\b(?:18|19|20)\d{2}\b", entries[i+j])
                for j in (1,3,5)):
            return True
    # Some publisher PDFs flatten superscript numbers directly into author initials.
    numbers = [int(n) for n in re.findall(
        r"(?:^|\s)(\d{1,3})\s*[A-Z]\.\s*[^\[]{12,155}?\b(?:18|19|20)\d{2}\b", end)]
    return any(numbers[i:i+4] == list(range(n,n+4)) for i,n in enumerate(numbers))


def inspect(folder, source, item, dimensions, *, body=None):
    if (set(item) != {"id", "file", "url", "version", "anchors"}
            or not re.fullmatch(r"https://[\w./:%?&=+#~-]+", item["url"])
            or not item["version"].isprintable() or not 1 <= len(item["version"]) <= 120
            or not isinstance(item["anchors"], list) or not 2 <= len(item["anchors"]) <= 6):
        raise ValueError("Provide a version, public source URL and two to six page anchors")
    path = resolve_source(folder, item["file"])
    checksum = digest_file(path)
    if body is None:
        body = pages(path)
    if (len(body) < 2 or len(body[0]) < 60 or sum(len(p)>=60 for p in body) < max(2, .9*len(body))
            or sum(map(len, body)) < 3000
            or key(source["title"]) not in key(body[0][:3000])
            or not has_bibliography(body)
            or digest_file(path) != checksum):
        raise ValueError(f"Check first-page title, page text, references and version for {source['id']}")
    passages = []
    for page, term in item["anchors"]:
        if (type(page) is not int or not 1 <= page <= len(body) or not isinstance(term, str)
                or not 5 <= len(term.strip()) <= 180):
            raise ValueError("Invalid paper locator")
        text = body[page-1]
        found = re.search(re.escape(term), text, re.I)
        if not found:
            raise ValueError(f"Anchor mismatch for {source['id']} on page {page}")
        lower = max(0, found.start()-140)
        start = text.rfind(". ", lower, found.start())
        start = start+2 if start >= 0 else lower
        stop = text.find(". ", found.end(), start+440)
        passages.append(dict(page=page, offset=start, text=text[start:stop+1 if stop >= 0 else start+440]))
    if len({p["page"] for p in passages}) < 2 or not any(p["page"] > 1 for p in passages):
        raise ValueError("A title or abstract alone is insufficient")
    signals = {name: [i for i, text in enumerate(body, 1) if literature.matches(text, terms)]
               for name, terms in dimensions.items()}
    return dict(id=source["id"], url=item["url"], version=item["version"], sha256=checksum,
                page_hashes=[sha(t) for t in body], characters=sum(map(len, body)),
                passages=passages, signals=signals)


def attach(folder, path, doc):
    target = folder / "fulltext.json"
    if not doc or target.exists() or (folder / "author.request.json").exists():
        raise ValueError("Attach texts once after literature search and before authorship")
    config = read(path)
    by_id = {s["id"]: s for s in doc["records"]}
    dims = config["dimensions"]
    if (not isinstance(dims, dict) or not 1 <= len(dims) <= 8
            or any(not label.isprintable() or not 1 <= len(label) <= 60 or not isinstance(words, list)
                   or not 1 <= len(words) <= 12 or any(not isinstance(w,str) or not w.isprintable()
                   or not 2 <= len(w) <= 70 for w in words) for label, words in dims.items())):
        raise ValueError("Provide one to eight named comparison dimensions and search terms")
    if not 1 <= len(config["papers"]) <= 8:
        raise ValueError("Provide one to eight matched texts")
    works = [inspect(path.parent, by_id[item["id"]], item, dims) for item in config["papers"]]
    if any(len({r[k] for r in works}) != len(works) for k in ("id", "sha256")):
        raise ValueError("Duplicated record or full text")
    result = dict(records=digest(doc), dimensions=dims, works=works, manifest=digest(config),
                  acquired=datetime.now(timezone.utc).isoformat())
    result["sha256"] = digest(result)
    write(target, result)


def enriched(folder, refs, doc, path=None):
    evidence = checked(folder / "fulltext.json")
    if not doc or digest(doc) != evidence["records"]:
        raise ValueError("The source list changed after full-text comparison")
    sources = {s["id"]: s for s in doc["records"]}
    if path:
        config = read(path)
        if digest(config) != evidence["manifest"]:
            raise ValueError("The full-text manifest changed")
        for item, saved in zip(config["papers"], evidence["works"], strict=True):
            if inspect(path.parent, sources[item["id"]], item, config["dimensions"]) != saved:
                raise ValueError("Changed full-text passages or page locations")
    result = []
    original_signals = {r["id"]: r["signals"] for r in refs}
    for record in evidence["works"]:
        src = sources[record["id"]]
        result.append(dict(src, full=record, excerpt=record["passages"][0]["text"],
                           signals=original_signals.get(src["id"],[k for k,hits in record["signals"].items() if hits])))
    ids = {r["id"] for r in result}
    return result + [r for r in refs if r["id"] not in ids]

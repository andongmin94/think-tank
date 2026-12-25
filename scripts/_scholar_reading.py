"""Find potential original studies and bind reusable JATS bodies to their actual DOIs."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
import json
from html import unescape
from html.parser import HTMLParser
import re
import time
import unicodedata
from urllib.parse import unquote
from xml.etree import ElementTree as ET

import _scholar_public as public
import _scholar_sources as sources


_FIELDS = ("id,doi,title,publication_year,authorships,primary_location,"
           "abstract_inverted_index,is_retracted,referenced_works,type")
_PM = re.compile(r"PMC[1-9][0-9]{1,9}")
_WORK = re.compile(r"W[0-9]{1,16}")
_VIA = ("OpenAlex", "Crossref", "PMC JATS", "arXiv HTML")
_LIMIT = 10
_MAX_TEXT = 280_000
_GENERIC = {"in", "of", "on", "an", "to", "as", "at", "by", "or", "is", "it", "its", "this",
            "the", "for", "and", "are", "from", "with", "study", "original", "paper", "using",
            "data", "based", "analysis", "effect", "first", "evidence"}
_ISSUES = (ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError)


def _words(text):
    letters = "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                      if not unicodedata.combining(c))
    return {w for w in re.findall(r"[^\W_]+", letters) if len(w) > 1 and w not in _GENERIC}


def _overlap(phrases, text):
    words = _words(text)
    return max((len(q & words) / max(len(q), 1) for q in phrases), default=0)


def _proximity(queries, sections):
    # A long article often contains scattered matches, e.g. "fault" and "page".
    # Require multiple distinctive terms together, in the same short passage.
    best = 0.0
    for section in sections:
        for para in section["text"].splitlines():
            words = re.sub(r"\bdata\s+set\b", "dataset", para, flags=re.I).split()
            for i in range(0, len(words), 40):
                window = _words(" ".join(words[i:i + 80]))
                for q in queries:
                    hits = len(q & window)
                    if q and hits >= min(2, len(q)) and 2 * hits >= len(q):
                        best = max(best, hits / len(q) + 0.25 * ("dataset" in q & window))
    return best


def _work_id(raw):
    key = (raw or "").removeprefix("https://openalex.org/")
    return key if _WORK.fullmatch(key) else ""


def _openalex(params, maximum=7):
    result = public.read_json(public.OPENALEX + "/works", {
        **params, "per_page": maximum, "select": _FIELDS})
    return result["results"][:maximum]


def _pmc_id(hit, doi):
    pmcid = str(hit.get("pmcid") or "")
    if (str(hit.get("doi") or "").lower() == doi and _PM.fullmatch(pmcid)
            and hit.get("license") in {"cc by", "cc0"} and hit.get("isRetracted") != "Y"):
        return pmcid
    return ""


def _pmc_search(query, maximum=8):
    if _target(query):
        keywords = f'DOI:"{query}"'
    else:
        keywords = " ".join(re.findall(r"[^\W_]+", query))
        keywords = re.sub(r"\b(\w+)\s+data\s*set\b", r'"\1 dataset"', keywords, flags=re.I)
    terms = f'({keywords}) AND OPEN_ACCESS:Y AND (LICENSE:"cc by" OR LICENSE:"cc0")'
    params = {"query": terms, "format": "json", "resultType": "core",
              "pageSize": min(32, maximum)}
    if maximum == 8:  # Preserve v2 and exact DOI lookups. Larger topic searches use relevance.
        params["sort"] = "CITED desc"
    hits = []
    while len(hits) < maximum:
        result = public.read_json(public.EUROPE + "/europepmc/webservices/rest/search", params)
        page = result["resultList"]["result"]
        hits.extend(page[:maximum - len(hits)])
        cursor = result.get("nextCursorMark")
        if not page or not cursor or cursor == params.get("cursorMark"):
            break
        params["cursorMark"] = cursor
    return hits


def _search_one(task):
    provider, query, *limits = task
    limit = limits[0] if limits else None
    try:
        if provider == "OpenAlex":
            return _openalex({"search": query}, max(7, limit)) if limit else _openalex({"search": query})
        if provider == "Europe PMC":
            return _pmc_search(query, max(12, 3 * limit)) if limit else _pmc_search(query)
        maximum = min(25, max(8, limit or 8))
        result = public.read_json(public.CROSSREF + "/works", {
            "query.bibliographic": query, "rows": maximum,
            "select": "DOI,title,author,published,abstract,container-title,type,reference"})
        return result["message"]["items"][:maximum]
    except _ISSUES as error:
        if getattr(error.__cause__, "code", None) == 429:
            return "limited"
        return None


def _query_index(batch):
    provider, phrases, *limits = batch
    results = []
    for phrase in phrases:
        rows = _search_one((provider, phrase, *limits))
        results.append(rows)
        if rows == "limited":
            break
    return provider, results


def _plain(node):
    return " ".join("".join(node.itertext()).split())


def _sections(body):
    parts = []

    def walk(node, titles):
        paragraphs = []

        def flush():
            if paragraphs:
                parts.append({"heading": " / ".join(titles) or "Body", "text": "\n".join(paragraphs)})
                paragraphs.clear()

        for elem in node:
            if elem.tag == "sec":
                flush()
                title = elem.find("title")
                heading = _plain(title) if title is not None else "Untitled section"
                walk(elem, [*titles, heading])
            elif elem.tag not in {"title", "label", "supplementary-material"}:
                text = _plain(elem)
                if text:
                    paragraphs.append(text)
        flush()

    walk(body, [])
    return parts


def _document(ident):
    version = f"{ident}.1"
    return f"{public.PMC}/{version}/{version}.xml"


def _read_pmc(pmcid, doi):
    """Only public main text. No external DTD, embedded object or linked resource is opened."""
    if not _PM.fullmatch(pmcid) or not sources._DOI.fullmatch(doi):
        raise ValueError("PMC 원문 식별자가 잘못되었습니다.")
    url = _document(pmcid)
    raw = public.get(url, limit=4_000_000)
    if b"<!ENTITY" in raw.upper() or b"\x00" in raw:
        raise ValueError("지원하지 않는 XML 형식입니다.")
    try:
        doc = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError("PMC JATS XML이 잘못되었습니다.") from exc
    head = doc.find("./front/article-meta")
    body = doc.find("./body")
    if (doc.tag != "article" or head is None or body is None or doc.get("article-type") in
            {"retraction", "correction", "expression-of-concern"}):
        raise ValueError("원문을 갖춘 연구 논문이 아닙니다.")
    ids = {x.get("pub-id-type"): _plain(x) for x in head.findall("article-id")}
    if (ids.get("doi", "").lower() != doi or ids.get("pmcid") != pmcid
            or ids.get("pmcid-ver") != pmcid + ".1"):
        raise ValueError("PMC 본문의 DOI 또는 판본이 서지와 다릅니다.")
    lic = " ".join(ET.tostring(x, encoding="unicode") for x in head.findall("./permissions/license"))
    matched = re.search(r'https?://creativecommons\.org/(licenses/by|publicdomain/zero)/([1-4]\.0)/', lic, re.I)
    if not matched:
        raise ValueError("본문의 CC BY 또는 CC0 라이선스를 확인할 수 없습니다.")
    license_name = "CC BY " if matched[1].lower() == "licenses/by" else "CC0 "
    sections = _sections(body)
    length = sum(len(p["text"]) for p in sections)
    if not 400 <= length <= _MAX_TEXT or len(sections) > 500:
        raise ValueError("본문이 비었거나 처리 가능한 전문 크기를 벗어났습니다.")
    references = [_plain(x).lower() for x in doc.findall("./back//ref//pub-id[@pub-id-type='doi']")]
    return {"pmcid": pmcid, "url": url, "doi": doi, "format": "JATS XML", "license": license_name + matched[2],
            "retrieved_at": public.now(), "download_sha256": hashlib.sha256(raw).hexdigest(),
            "sections": sections, "references": list(dict.fromkeys(d for d in references if sources._DOI.fullmatch(d)))}


_ARX = re.compile(r"10\.48550/arxiv\.([0-9]{4}\.[0-9]{4,5})")


class _Article(HTMLParser):
    """Read LaTeXML text inside body sections, never scripts, linked assets or navigation."""

    def __init__(self):
        super().__init__()
        self.parts, self.head, self.paragraphs, self.sections, self.references = [], [], [], [], []
        self.article = self.heading = self.bibliography = False
        self.depth = 0
        self.skip = ""

    def finish_text(self):
        paragraph = " ".join("".join(self.parts).split())
        if paragraph:
            self.paragraphs.append(paragraph)
        self.parts.clear()

    def finish_section(self):
        self.finish_text()
        if self.paragraphs:
            self.sections.append({"heading": " ".join("".join(self.head).split()) or "Body",
                                  "text": "\n".join(self.paragraphs)})
            self.paragraphs.clear()
        self.head.clear()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if self.skip:
            return
        if tag in ("script", "style", "nav", "object", "svg", "math"):
            self.skip = tag
            if tag == "math" and self.depth:
                self.parts.append(" " + (attrs.get("alttext") or "") + " ")
        elif tag == "article" and "ltx_document" in classes:
            self.article = True
        elif self.article and tag == "section":
            self.finish_section()
            self.bibliography = "ltx_bibliography" in classes
            self.depth += 1
        elif self.article and self.depth:
            if self.bibliography:
                url = attrs.get("href") or ""
                if tag == "a" and url.startswith("https://doi.org/"):
                    doi = unquote(url.removeprefix("https://doi.org/")).lower()
                    if sources._DOI.fullmatch(doi):
                        self.references.append(doi)
            elif tag in ("h2", "h3", "h4", "h5", "h6"):
                self.heading = True
            elif tag in ("br", "td", "th"):
                self.parts.append(" ")

    def handle_endtag(self, tag):
        if self.skip:
            if self.skip == tag:
                self.skip = ""
        elif self.article:
            if tag == "section" and self.depth:
                self.finish_section()
                self.depth -= 1
                self.bibliography = False
            elif tag in ("h2", "h3", "h4", "h5", "h6"):
                self.heading = False
            elif tag in ("p", "li", "tr"):
                self.finish_text()
            elif tag == "article":
                self.article = False

    def handle_data(self, data):
        if self.article and self.depth and not self.bibliography and not self.skip:
            (self.head if self.heading else self.parts).append(data)


def _read_arxiv(record):
    """Fetch one identified manuscript, not a linked PDF or an arbitrary alternate version."""
    match = _ARX.fullmatch(record["doi"])
    if not match:
        raise ValueError("arXiv 식별자를 확인하세요.")
    key = match[1]
    abstract = public.get(f"{public.ARXIV}/abs/{key}", limit=500_000).decode("utf-8")
    lic = re.search(r'class="abs-license">\s*<a href="https?://creativecommons\.org/'
                    r'(licenses/by|publicdomain/zero)/([1-4]\.0)/"', abstract)
    version = re.search(r'href="(?:https://arxiv\.org)?/html/(' + re.escape(key) + r'v[1-9]\d*)"', abstract)
    title = re.search(r'<meta name="citation_title" content="([^"]+)"', abstract)
    if (not lic or not version or not title
            or sources._key(unescape(title[1])) != sources._key(record["title"])):
        raise ValueError("arXiv HTML의 제목·라이선스·판본이 서지와 일치하지 않습니다.")
    url = f"{public.ARXIV}/html/{version[1]}"
    time.sleep(15)  # arxiv.org crawl delay between metadata and the identified body
    raw = public.get(url, limit=4_000_000)
    html = raw.decode("utf-8")
    if f'href="/abs/{version[1]}"' not in html:
        raise ValueError("arXiv HTML 판본과 서지 주소가 다릅니다.")
    parser = _Article()
    parser.feed(html)
    parser.close()
    if (parser.depth or parser.article or not 400 <= sum(len(p["text"]) for p in parser.sections) <= _MAX_TEXT
            or len(parser.sections) > 500):
        raise ValueError("arXiv 문서 본문의 구조 또는 크기를 확인하세요.")
    return {"arxiv_id": version[1], "url": url, "doi": record["doi"], "format": "arXiv HTML",
            "license": ("CC BY " if lic[1] == "licenses/by" else "CC0 ") + lic[2],
            "retrieved_at": public.now(), "download_sha256": hashlib.sha256(raw).hexdigest(),
            "sections": parser.sections, "references": list(dict.fromkeys(parser.references))}


def _identified(text):
    if text["format"] == "JATS XML":
        return _PM.fullmatch(text["pmcid"]) and text["url"] == _document(text["pmcid"])
    key = text["arxiv_id"]
    doi = _ARX.fullmatch(text["doi"])
    return (text["format"] == "arXiv HTML" and doi
            and re.fullmatch(re.escape(doi[1]) + r"v[1-9]\d*", key)
            and text["url"] == f"{public.ARXIV}/html/{key}")


def _target(doi):
    return bool(sources._DOI.fullmatch(doi) and len(doi) <= 200 and "," not in doi)


class _Index:
    def __init__(self, queries, origins, paper_limit=None):
        self.paper_limit = paper_limit
        self.arxiv_limited = False
        self.topics = [_words(q) for q in queries]
        self.origins = [_words(q) for q in origins]
        self.records = {}
        self.arxiv = []
        self.works = {}
        self.deposits = {}
        self.printed = {}
        self.seeds = {}
        self.refs = {}
        self.texts = {}
        self.inspected = {}
        self.notes = []

    def add(self, provider, item, rank=None):
        if not isinstance(item, dict) or item.get("type") in {"dataset", "erratum", "paratext", "retraction"}:
            return
        try:
            record = sources._normalise(provider, item, public.now())
            if not record:
                return
            ident = record["doi"] or record["url"]
            if provider == "OpenAlex":
                wid = _work_id(item.get("id"))
                if not wid or item.get("is_retracted"):
                    return
                loc = item.get("primary_location") or {}
                if (_ARX.fullmatch(record["doi"]) and loc.get("license") in {"cc-by", "cc0"}
                        and ident not in self.arxiv):
                    self.arxiv.append(ident)
                self.works[wid] = ident
                self.refs[ident] = list(dict.fromkeys(
                    key for r in item.get("referenced_works") or [] if (key := _work_id(r))))
            elif provider == "Crossref":
                cited = [str(r.get("DOI", "")).lower() for r in item.get("reference") or [] if isinstance(r, dict)]
                self.deposits[ident] = list(dict.fromkeys(d for d in cited if _target(d)))
                lines = []
                for ref in item.get("reference") or []:
                    if isinstance(ref, dict) and not ref.get("DOI"):
                        citation = " ".join(str(ref.get(k) or "") for k in ("author", "year", "article-title"))
                        lines.append(("Crossref", sources._text(ref.get("unstructured") or citation, 260)))
                self.printed[ident] = lines
            if ident not in self.records or len(record["abstract"]) > len(self.records[ident]["abstract"]):
                self.records[ident] = record
            if rank is not None:
                self.seeds[ident] = min(rank, self.seeds.get(ident, rank))
        except _ISSUES:
            return

    def expand(self, field, items):
        keys = list(dict.fromkeys(items))
        # Bound each OR request by count and URL length.
        while keys:
            chunk = [keys.pop(0)]
            while keys and len(chunk) < 24 and len("|".join(chunk + keys[:1])) < 1200:
                chunk.append(keys.pop(0))
            try:
                for article in _openalex({"filter": field + ":" + "|".join(chunk)}, len(chunk)):
                    self.add("OpenAlex", article)
            except _ISSUES:
                self.notes.append("Some OpenAlex references could not be resolved.")

    def arxiv_body(self, key):
        if self.arxiv_limited or key not in self.arxiv:
            return None
        if any(_ARX.fullmatch(k) for k in self.inspected):
            if self.paper_limit is None:
                return None
            time.sleep(15)  # Also respect the crawl delay between successive papers.
        self.inspected[key] = None
        try:
            text = _read_arxiv(self.records[key])
        except _ISSUES as exc:
            if getattr(exc.__cause__, "code", None) == 429:
                self.arxiv_limited = True
            raise
        self.inspected[key] = text
        return text

    def bodies(self, hits):
        """Resolve DOI identities through the index before accepting any article text."""
        scores = {}
        for h in hits:
            if not isinstance(h, dict):
                continue
            doi = str(h.get("doi") or "").lower()
            pmcid = _pmc_id(h, doi)
            if not _target(doi) or not pmcid:
                continue
            label = sources._text(h.get("title"))
            abstract = sources._text(h.get("abstractText"), 4500)
            score = (_overlap(self.topics, label) * 2 + _overlap(self.topics, abstract)
                     + (1 if doi in self.seeds else 0))
            scores[doi] = (score, pmcid)
        count = max(5, self.paper_limit * 3) if self.paper_limit else 5
        best = sorted(scores, key=lambda key: -scores[key][0])[:count]
        self.expand("doi", [doi for doi in best if doi not in self.records])
        matches = []
        for doi in best:
            if doi not in self.records:
                continue
            try:
                self.inspected[doi] = None
                text = self.inspected[doi] = _read_pmc(scores[doi][1], doi)
                # Many papers mention the topic only in a citation. Inspect the body itself.
                score = _proximity(self.topics, text["sections"])
                if score:
                    matches.append((score, doi, text))
            except _ISSUES as exc:
                self.notes.append("A PMC article was unavailable, unsuitable or failed its identity/license check.")
                if getattr(exc.__cause__, "code", None) == 429:
                    break
            if self.paper_limit and len(matches) >= self.paper_limit + 2:
                break
        ranked = sorted(self.arxiv, key=lambda k: -_overlap(self.topics, self.records[k]["title"]))
        for key in ranked[:self.paper_limit or 1]:
            if self.arxiv_limited or (self.paper_limit and len(matches) >= self.paper_limit):
                break
            if _overlap(self.topics, self.records[key]["title"]) < 0.33:
                break
            try:
                text = self.arxiv_body(key)
                if text and (score := _proximity(self.topics, text["sections"])):
                    matches.append((score, key, text))
            except _ISSUES:
                self.notes.append("The arXiv edition was unavailable or failed identity, license or format checks.")
        self.retain([(doi, t) for _, doi, t in sorted(matches, key=lambda m: -m[0])])

    def retain(self, ordered):
        remaining = _MAX_TEXT * (self.paper_limit or 1)
        self.texts = {}
        for doi, text in ordered:
            if len(self.texts) == (self.paper_limit or 2):
                break
            size = sum(len(s["text"]) for s in text["sections"])
            if size > remaining:
                self.notes.append("A further article exceeded the remaining full-body limit and was excluded.")
                continue
            self.texts[doi] = text
            remaining -= size

    def read_lead(self, key, pmc_allowed):
        """A citation can identify a primary work absent from the initial full-text search."""
        if key in self.texts or not _target(key):
            return
        text = self.inspected.get(key)
        try:
            if key not in self.inspected:
                if _ARX.fullmatch(key):
                    text = self.arxiv_body(key)
                elif pmc_allowed:
                    for hit in _pmc_search(key):
                        if isinstance(hit, dict) and (pmcid := _pmc_id(hit, key)):
                            text = _read_pmc(pmcid, key)
                            break
        except _ISSUES:
            self.notes.append("The leading candidate's full-text lookup failed a retrieval or validation check.")
        if not text:
            self.notes.append(f"No reusable body was verified for the leading candidate ({key}).")
            return
        citing = {a for a, b, _ in self.edges() if b == key}
        others = sorted(self.texts.items(), key=lambda item: item[0] not in citing)
        self.retain([(key, text), *others])
        if len(others) == (self.paper_limit or 2):
            self.notes.append("The leading candidate was prioritized within the article reading limit.")

    def edges(self):
        for origin, targets in self.refs.items():
            for target in targets:
                if target in self.works and self.works[target] != origin:
                    yield origin, self.works[target], "OpenAlex"
        for origin, targets in self.deposits.items():
            for doi in targets:
                if doi in self.records and doi != origin:
                    yield origin, doi, "Crossref"
        for origin, text in self.texts.items():
            for doi in text["references"]:
                if doi in self.records and doi != origin:
                    yield origin, doi, "PMC JATS" if text["format"] == "JATS XML" else "arXiv HTML"

    def trace(self):
        # Prioritize references shared by different papers, not papers with high global citation counts.
        parents = sorted(self.seeds, key=self.seeds.get) + list(self.texts)
        # Resolve publisher DOIs in a batch, including records absent from keyword results.
        self.expand("doi", [d for d in parents if d not in self.refs and _target(d)][:12])
        counts = Counter(w for k in dict.fromkeys(parents) for w in self.refs.get(k, []))
        self.expand("openalex_id", [w for w, _ in counts.most_common() if w not in self.works][:48])
        cited_dois = Counter(d for text in self.texts.values() for d in text["references"])
        cited_dois.update(d for targets in self.deposits.values() for d in targets)
        self.expand("doi", [d for d, _ in cited_dois.most_common() if _target(d) and d not in self.records][:16])
        voters = {}
        for parent, child, _ in self.edges():
            if parent in parents:
                voters.setdefault(child, set()).add(parent)
        order = []
        for key, row in self.records.items():
            count = len(voters.get(key, ()))
            match = _overlap(self.origins, row["title"])
            named = _overlap(self.origins, " ".join(row["authors"]))
            topical = _overlap(self.topics, row["title"])
            if not (match >= 0.6 or (count and (named or match or topical))):
                continue
            # A close title match and corroborating references are complementary leads.
            score = 4 * match + 2 * named + topical + min(count, 5) + (2 if match == 1 else 0)
            shared = set.intersection(*self.origins)
            if len(self.origins) > 1 and len(shared) > 1:
                score += 3 * _overlap([shared], row["title"] + " " + " ".join(row["authors"]))
            order.append((-score, row["year"] or 9999, key))
        leads = [k for _, _, k in sorted(order)[:3]]
        if leads:
            anchors = [wid for wid, key in self.works.items() if key == leads[0]]
            if anchors:
                try:
                    for item in _openalex({"filter": "cites:" + anchors[0]}, 5):
                        self.add("OpenAlex", item)
                except _ISSUES:
                    self.notes.append("Forward citation lookup was unavailable.")
        else:
            self.notes.append("No sufficiently supported original-study candidate was identified.")
        return leads

    def unresolved(self, key, source_id):
        """Keep useful printed leads even when there is no DOI or matched work to follow."""
        lines = list(self.printed.get(key, []))
        wid = next((wid for wid, value in self.works.items() if value == key), None)
        if wid:
            try:
                printed = public.read_json(f"{public.OPENALEX}/works/{wid}/references")["references"]
                for ref in printed:
                    if not ref.get("raw_doi") and not ref.get("work_id"):
                        lines.append(("OpenAlex", sources._text(ref.get("raw_reference_string"), 260)))
            except _ISSUES:
                self.notes.append("Printed references for the leading candidate could not be fully retrieved.")
        seen = set()
        for provider, text in sorted(lines, key=lambda pair: -_overlap(self.origins, pair[1])):
            words = _words(text)
            best = max(_overlap(self.origins, text), _overlap(self.topics, text))
            if (best < 0.4 or len(words) < 2 or words & {"http", "https", "www"} or "@" in text
                    or any(len(words & other) >= 0.85 * min(len(words), len(other)) for other in seen)):
                continue
            self.notes.append(f"Unresolved reference in {source_id} ({provider}, no linked identifier). "
                              f"{text}. Bibliographic lead only. The work itself was not inspected.")
            seen.add(frozenset(words))
            if len(seen) == 3:
                break

    def finalize(self, leads):
        edges = list(self.edges())

        def relevance(key):
            row = self.records[key]
            return (_overlap(self.topics, row["title"]) + (0.15 if row["abstract"] else 0)
                    + 0.1 / (1 + self.seeds.get(key, 10)))

        # Reserve places for each verified body and the strongest lead's citing works.
        neighbors = {a for a, b, _ in edges if leads and b == leads[0]}
        preferred = sorted(neighbors, key=lambda k: (-relevance(k), k))[:3]
        related = [k for k in self.seeds if _overlap(self.topics, self.records[k]["title"]) >= 0.33
                   or _overlap(self.topics, self.records[k]["abstract"]) >= 0.5]
        ordered = [*self.texts, *leads, *preferred, *sorted(related, key=lambda k: -relevance(k))]
        if self.paper_limit and leads and leads[0] not in self.texts:
            ordered.insert(0, leads[0])
        records = list(sources._unique(self.records[k] for k in dict.fromkeys(ordered)))[:50 if self.paper_limit else _LIMIT]
        if not records:
            raise ValueError("확인 가능한 공개 논문을 찾지 못했습니다.")
        ids = {}
        for i, record in enumerate(records, 1):
            record["id"] = f"S{i}"
            record["sha256"] = sources._digest(record)
            ids[record["doi"] or record["url"]] = record["id"]
        links = [{"citing": ids[a], "cited": ids[b], "via": via}
                 for a, b, via in edges if a in ids and b in ids]
        texts = []
        for doi, text in self.texts.items():
            if doi in ids:
                item = {**text, "source_id": ids[doi]}
                item["sha256"] = public.digest(item)
                texts.append(item)
        candidates = []
        for key in leads:
            if key in ids:
                n = len({e["citing"] for e in links if e["cited"] == ids[key]})
                row = self.records[key]
                overlap = set.union(*self.origins) & _words(row["title"] + " " + " ".join(row["authors"]))
                if not n and not overlap:
                    continue  # A discarded search hit cannot be the only evidence of origin.
                reason = f"{n} retained citing work(s). "
                if overlap:
                    reason += "Matching title or author terms include " + ", ".join(sorted(overlap)[:6]) + ". "
                reason += "Priority has not been established."
                candidates.append({"source_id": ids[key], "reason": reason})
        if leads and leads[0] in ids:
            self.unresolved(leads[0], ids[leads[0]])
        if not texts:
            self.notes.append("No matching reusable full text was verified. Only metadata or abstracts were read.")
        self.notes.append("Bounded citation search. Unindexed, unmatched and inaccessible material may be missing.")
        review = {"texts": texts, "links": links, "candidates": candidates, "notes": list(dict.fromkeys(self.notes)),
                  "examined": len(self.records), "body_mode": "complete"}
        if self.paper_limit:
            review["body_mode"] = "batched"
        review["sha256"] = digest_collection(review) if self.paper_limit else public.digest(review)
        validate(records, review)
        return records, review


def _focus_phrases(queries, origins=()):
    """Prefer shared phrases, then words from the requested original papers."""
    title_words = _words(" ".join(origins))
    spans = []
    for query in queries:
        tokens = re.findall(r"[^\W_]+", query.casefold())
        choices = {}
        if len(tokens) >= 6:
            for i in range(len(tokens) - 2):
                phrase = " ".join(tokens[i:i + 3])
                if len(_words(phrase)) == 3:
                    choices[phrase] = abs(2 * i + 3 - len(tokens))
        spans.append(choices)
    frequency = Counter(p for choices in spans for p in choices)
    selected = [min(c, key=lambda p, c=c: (-frequency[p], -len(_words(p) & title_words), c[p]))
                for c in spans if c]
    existing = {q.casefold() for q in queries}
    return [p for p in dict.fromkeys(selected) if p not in existing]


def search(queries: list[str], origins: list[str], *, paper_limit=None) -> tuple[list[dict], dict]:
    """Search ordinary and origin-oriented phrases separately, then follow verified references."""
    queries, origins = public.terms(queries), public.terms(origins, 2)
    if paper_limit is not None and (type(paper_limit) is not int or not 1 <= paper_limit <= 50):
        raise ValueError("전문 수는 1~50편입니다.")
    focus = _focus_phrases(queries, origins) if paper_limit else []
    topics = queries + focus
    index = _Index(topics, origins, paper_limit)
    if focus:
        index.notes.append("Additional topic phrases from long searches: " + " / ".join(focus))
    terms = list(dict.fromkeys(topics + origins))
    batches = [("OpenAlex", terms), ("Crossref", terms), ("Europe PMC", topics)]
    if paper_limit:
        batches = [(provider, phrases, paper_limit) for provider, phrases in batches]
    hits = []
    pmc_allowed = True
    # Independent indexes can run together; each index receives requests serially.
    with ThreadPoolExecutor(max_workers=3) as pool:
        for provider, responses in pool.map(_query_index, batches):
            for rows in responses:
                if rows == "limited":
                    if provider == "Europe PMC":
                        pmc_allowed = False
                    index.notes.append(f"{provider} rate-limited keyword search. The search was incomplete.")
                elif not isinstance(rows, list):
                    index.notes.append(f"A query to {provider} did not return usable results.")
                elif provider == "Europe PMC":
                    hits.extend(rows)
                else:
                    for i, row in enumerate(rows):
                        index.add(provider, row, i)
    index.bodies(hits)
    leads = index.trace()
    if leads:
        index.read_lead(leads[0], pmc_allowed)
    return index.finalize(leads)


def digest_collection(value):
    """Match the original canonical digest without expanding all Unicode bodies at once."""
    hasher = hashlib.sha256()
    encoder = json.JSONEncoder(allow_nan=False, sort_keys=True, separators=(",", ":"))
    for chunk in encoder.iterencode(value):
        hasher.update(chunk.encode("ascii"))
    return hasher.hexdigest()


def _hash_ok(record):
    checksum = digest_collection if record.get("body_mode") == "batched" else public.digest
    return record.get("sha256") == checksum({k: v for k, v in record.items() if k != "sha256"})


def validate(records: list[dict], review: dict) -> None:
    """Offline verification never downloads a replacement for missing evidence."""
    batched = isinstance(review, dict) and review.get("body_mode") == "batched"
    sources.validate(records, limit=50 if batched else _LIMIT)
    lookup = {r["id"]: r for r in records}
    try:
        if not _hash_ok(review) or not isinstance(review["notes"], list):
            raise ValueError("전문·인용 조사 기록의 해시가 일치하지 않습니다.")
        if (review.get("body_mode") not in (None, "complete", "batched") or len(review["texts"]) > (50 if batched else 2)
                or (review.get("body_mode") == "complete" and
                    sum(len(s["text"]) for t in review["texts"] for s in t["sections"]) > _MAX_TEXT)):
            raise ValueError("허용된 전문 수나 텍스트 크기를 초과했습니다.")
        found = {}
        for item in review["texts"]:
            ref = item["source_id"]
            if (ref in found or not _hash_ok(item) or not _identified(item)
                    or not re.fullmatch(r"CC BY [1-4]\.0|CC0 1\.0", item["license"])
                    or not item["doi"] or item["doi"] != lookup[ref]["doi"]
                    or not re.fullmatch("[0-9a-f]{64}", item["download_sha256"])
                    or datetime.fromisoformat(item["retrieved_at"]).utcoffset() is None
                    or not 1 <= len(item["sections"]) <= 500
                    or sum(len(s["text"]) for s in item["sections"]) > _MAX_TEXT
                    or any(not section["text"] or not section["heading"] for section in item["sections"])):
                raise ValueError("저장한 원문의 출처 또는 본문이 일치하지 않습니다.")
            found[ref] = item
        seen = set()
        for link in review["links"]:
            a, b, via = link["citing"], link["cited"], link["via"]
            if (a not in lookup or b not in lookup or a == b or via not in _VIA or (a, b, via) in seen
                    or (via in {"PMC JATS", "arXiv HTML"} and (lookup[b]["doi"] not in found[a]["references"]
                                             or (via == "PMC JATS") != (found[a]["format"] == "JATS XML")))):
                raise ValueError("인용한 논문과 인용된 논문의 식별자를 확인하세요.")
            seen.add((a, b, via))
        if any(c["source_id"] not in lookup or not c["reason"] for c in review["candidates"]):
            raise ValueError("원논문 후보에 대한 근거가 없습니다.")
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("전문 또는 인용 기록이 올바르지 않습니다.") from exc


def next_batch(review, count):
    """Each article appears in one request, always with every section."""
    batch, size = [], 0
    for text in review["texts"][count:]:
        length = sum(len(s["text"]) for s in text["sections"])
        if len(batch) == 5 or size + length > _MAX_TEXT:
            break
        batch.append({k: text[k] for k in ("source_id", "format", "license", "sections")})
        size += length
    return batch


def context(review: dict, evidence=None) -> dict:
    """Design and review read the whole body. Writers receive the passage and nearby text."""
    out = {k: review[k] for k in ("links", "candidates", "notes")}
    out["texts"] = []
    complete = review.get("body_mode") in ("complete", "batched")
    quotes = {item["source_id"]: item["quote"].strip() for item in evidence or []
              if item["field"] == "full_text"}
    for text in review["texts"]:
        article = {k: text[k] for k in ("source_id", "format", "license", "url")}
        sections = text["sections"]
        total = sum(len(s["text"]) for s in sections)
        if complete and evidence is not None:
            quote = quotes.get(text["source_id"])
            if not quote:
                continue
            for s in sections:
                start = s["text"].find(quote)
                if start >= 0:
                    window = s["text"][max(0, start-1200):start + len(quote) + 1200]
                    article.update(coverage="Selected passage and its context",
                                   sections=[{"heading": s["heading"], "text": window}])
                    break
            else:
                raise ValueError("채택된 인용문을 본문에서 찾을 수 없습니다.")
        elif complete or total <= 70_000:
            label = "JATS" if text["format"] == "JATS XML" else "arXiv HTML"
            article.update(coverage=f"Complete {label} body text, excluding external supplements", sections=sections)
        else:
            # A prior study must replay against the exact passages its design saw.
            per_section = 70_000 // len(sections)
            article.update(coverage="Section excerpts only. Complete body retained locally.",
                           sections=[{"heading": s["heading"], "text": s["text"][:per_section]} for s in sections])
        out["texts"].append(article)
    return out

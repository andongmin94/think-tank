"""Bounded, public scholarly search with source-level provenance and offline replay.

Only search terms are sent, to https://api.openalex.org/works and
https://api.crossref.org/works. Returned URLs are never fetched.
"""

from datetime import datetime, timezone
from difflib import SequenceMatcher
import hashlib
from html.parser import HTMLParser
import http.client
import json
import re
import unicodedata
from urllib.parse import quote, urlencode
import urllib.request

_PROVIDERS = ("OpenAlex", "Crossref")
_DOI = re.compile(r"10\.[0-9]{4,9}/[a-zA-Z0-9._():/;+\-]+")
_OA = re.compile(r"https://openalex\.org/W[0-9]+")
_FIELDS = {"id", "title", "authors", "year", "venue", "doi", "url", "abstract",
           "provider", "retrieved_at", "sha256"}
_MAX_PAPERS = 10


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _request(provider, query):
    if provider == "OpenAlex":
        endpoint = "https://api.openalex.org/works"
        params = {"search": query, "per_page": 8, "select": (
            "id,doi,title,publication_year,authorships,primary_location,abstract_inverted_index,is_retracted")}
    else:
        endpoint = "https://api.crossref.org/works"
        params = {"query.bibliographic": query, "rows": 8,
                  "select": "DOI,title,author,published,abstract,container-title,type"}
    request = urllib.request.Request(endpoint + "?" + urlencode(params), headers={
        "User-Agent": "ThinkTank/1.0 (https://github.com/andongmin94/think-tank)",
        "Accept": "application/json",
    })
    limit = 3_000_000
    with urllib.request.build_opener(_NoRedirect()).open(request, timeout=15) as response:
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("검색 응답이 크기 한도를 넘었습니다.")
    data = json.loads(raw)
    rows = data["results"] if provider == "OpenAlex" else data["message"]["items"]
    if not isinstance(rows, list):
        raise ValueError("예상한 검색 결과 목록이 없습니다.")
    return rows[:8]


class _Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def _text(value, limit=700):
    if not isinstance(value, str):
        return ""
    if "<" in value or "&" in value:
        parser = _Markup()
        parser.feed(value)
        parser.close()
        value = " ".join(parser.parts)
    clean = " ".join(value.replace("\x00", "").split())
    return clean if len(clean) <= limit else clean[:limit - 1] + "…"


def _abstract(index):
    # The OpenAlex inverted index contains zero-based word positions.
    if not isinstance(index, dict) or not index:
        return ""
    words = {}
    for word, positions in index.items():
        if not isinstance(positions, list) or not isinstance(word, str):
            return ""
        for pos in positions:
            if type(pos) is not int or not 0 <= pos < 20_000 or pos in words:
                return ""
            words[pos] = word
    if not words or max(words) + 1 != len(words):
        return ""
    return " ".join(words[i] for i in range(len(words)))


def _first(value):
    return value[0] if isinstance(value, list) and value else ""


def _normalise(provider, item, time):
    if provider == "OpenAlex":
        if item.get("is_retracted"):
            return None
        title = item.get("title")
        year = item.get("publication_year")
        authors = [(a.get("author") or {}).get("display_name") for a in item.get("authorships") or []]
        venue = ((item.get("primary_location") or {}).get("source") or {}).get("display_name")
        abstract = _abstract(item.get("abstract_inverted_index"))
        doi = (item.get("doi") or "").removeprefix("https://doi.org/")
        url = item.get("id") or ""
    else:
        if item.get("type") in {"peer-review", "component", "grant"}:
            return None
        title = _first(item.get("title"))
        year = _first(_first((item.get("published") or {}).get("date-parts")))
        authors = [a.get("name") or " ".join(filter(None, [a.get("given"), a.get("family")]))
                   for a in item.get("author") or []]
        venue = _first(item.get("container-title"))
        abstract = item.get("abstract")
        doi = item.get("DOI") or ""
        url = ""
    title = _text(title)
    if not title or re.match(r"^(retracted|retraction|withdrawn|erratum|correction)\b", title, re.I):
        return None
    doi = doi.strip().lower()
    if len(doi) <= 240 and _DOI.fullmatch(doi):
        url = "https://doi.org/" + quote(doi, safe="/._-")
    elif provider == "OpenAlex" and _OA.fullmatch(url):
        doi = ""
    else:
        return None
    names = [n for name in authors if (n := _text(name, 160))]
    return {"title": title, "authors": names if len(names) <= 40 else names[:40] + ["others"],
            "year": year if type(year) is int and 1000 <= year <= 9999 else None,
            "venue": _text(venue), "doi": doi, "url": url, "abstract": _text(abstract, 4500),
            "provider": provider, "retrieved_at": time}


def _digest(record):
    data = {k: v for k, v in record.items() if k != "sha256"}
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def _key(title):
    return "".join(c for c in unicodedata.normalize("NFKD", title.casefold()) if c.isalnum())


def _unique(records):
    seen, urls = {}, set()
    for item in records:
        title = _key(item["title"])
        if not title or title in seen or item["url"] in urls:
            continue
        # A conference and a journal version can have distinct DOIs and even
        # a typo in the title. Do not count a near-identical abstract twice.
        terms = set(re.findall(r"\w+", item["abstract"].casefold()))
        year = item["year"]
        if year and len(terms) >= 30 and any(
                year == prior_year and len(terms & prior_terms) >= 0.9 * len(terms | prior_terms)
                and SequenceMatcher(None, title, prior_title).ratio() >= 0.94
                for prior_title, (prior_year, prior_terms) in seen.items()):
            continue
        seen[title] = year, terms
        urls.add(item["url"])
        yield item


def search(queries: list[str]) -> list[dict]:
    """Search both indexes, keeping coverage across queries and favouring readable evidence."""
    if (not isinstance(queries, list) or not 1 <= len(queries) <= 3
            or any(not isinstance(q, str) or not 2 <= len(q.strip()) <= 200
                   or not q.isprintable() or "://" in q or "@" in q for q in queries)):
        raise ValueError("공개 학술 검색어 1~3개를 입력하세요. 각 검색어는 주소나 이메일 없이 2~200자입니다.")
    candidates, failures = [], []
    for query in dict.fromkeys(q.strip() for q in queries):
        for provider in _PROVIDERS:
            try:
                rows = _request(provider, query)
            except (OSError, http.client.HTTPException, KeyError, TypeError, ValueError, RecursionError) as exc:
                failures.append(f"{provider} ({getattr(exc, 'code', type(exc).__name__)})")
                continue
            now = datetime.now(timezone.utc).isoformat()
            for rank, item in enumerate(rows):
                try:
                    entry = _normalise(provider, item, now)
                except (AttributeError, TypeError, ValueError, AssertionError):
                    continue
                if entry:
                    candidates.append((rank, entry))
    # Interleave the queries and indexes at each rank. A readable abstract
    # takes priority over a second index's bare metadata for the same paper.
    candidates.sort(key=lambda x: (x[0] + (0 if x[1]["abstract"] else 3), not x[1]["abstract"], x[0]))
    results = []
    for item in _unique(row for _, row in candidates):
        item["id"] = f"S{len(results) + 1}"
        item["sha256"] = _digest(item)
        results.append(item)
        if len(results) == _MAX_PAPERS:
            break
    if not results:
        problem = ", ".join(dict.fromkeys(failures)) or "사용할 수 있는 검색 결과 없음"
        raise ValueError(f"공개 학술 자료를 확보하지 못했습니다. {problem}")
    validate(results)
    return results


def validate(records: list[dict], *, limit=_MAX_PAPERS) -> None:
    """Check the retained evidence without network access, not the truth of a paper."""
    if not isinstance(records, list) or not 1 <= len(records) <= limit <= 50:
        raise ValueError(f"문헌 목록에는 1~{limit}개 레코드가 필요합니다.")
    for i, rec in enumerate(records, 1):
        if (not isinstance(rec, dict) or set(rec) != _FIELDS
                or not all(isinstance(rec[k], str) for k in _FIELDS - {"authors", "year"})
                or rec["id"] != f"S{i}" or rec["provider"] not in _PROVIDERS
                or not rec["title"] or len(rec["title"]) > 700 or len(rec["venue"]) > 700
                or len(rec["abstract"]) > 4500 or not isinstance(rec["authors"], list)
                or len(rec["authors"]) > 41
                or any(not isinstance(n, str) or not 1 <= len(n) <= 160 for n in rec["authors"])
                or (rec["year"] is not None and (type(rec["year"]) is not int or not 1000 <= rec["year"] <= 9999))
                or rec["sha256"] != _digest(rec)):
            raise ValueError(f"S{i} 문헌 정보 또는 해시가 일치하지 않습니다.")
        doi, url = rec["doi"], rec["url"]
        if doi:
            ok = len(doi) <= 240 and _DOI.fullmatch(doi) and url == "https://doi.org/" + quote(doi, safe="/._-")
        else:
            ok = rec["provider"] == "OpenAlex" and _OA.fullmatch(url)
        if not ok or datetime.fromisoformat(rec["retrieved_at"]).utcoffset() is None:
            raise ValueError(f"S{i} 문헌 식별자 또는 조회 시각을 확인하세요.")
    if len(list(_unique(records))) != len(records):
        raise ValueError("중복된 문헌이나 잘못된 제목이 있습니다.")


def _tex(text):
    escape = {c: "\\" + c for c in "{}%&#_$"}
    escape.update({"\\": r"\textbackslash{}", "^": r"\textasciicircum{}", "~": r"\textasciitilde{}"})
    return "".join(escape.get(c, c) for c in " ".join(text.split()))


def bibtex(records: list[dict], *, limit=_MAX_PAPERS) -> str:
    """Use only retained fields. Never guess author names, publication types or dates."""
    validate(records, limit=limit)
    entries = []
    for record in records:
        names = " and ".join("{" + _tex(n) + "}" if n != "others" else "others" for n in record["authors"])
        fields = [("title", "{" + _tex(record["title"]) + "}"), ("author", names),
                  ("year", str(record["year"] or "")), ("howpublished", _tex(record["venue"])),
                  ("doi", _tex(record["doi"])), ("url", _tex(record["url"]))]
        body = ",\n".join(f"  {key} = {{{value}}}" for key, value in fields if value)
        entries.append("@misc{" + record["id"] + ",\n" + body + "\n}")
    return "\n\n".join(entries) + "\n"

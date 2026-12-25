"""Shared transport for public scholarly indexes, PMC and open CSV repositories."""

from datetime import datetime, timezone
import gzip
import hashlib
import http.client
from io import BytesIO
import json
import re
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener
import zlib

from _scholar_sources import _NoRedirect

OPENALEX = "https://api.openalex.org"
CROSSREF = "https://api.crossref.org"
EUROPE = "https://www.ebi.ac.uk"
PMC = "https://pmc-oa-opendata.s3.amazonaws.com"
ARXIV = "https://arxiv.org"
UCI = "https://archive.ics.uci.edu"
ZENODO = "https://zenodo.org"
_HOSTS = frozenset(urlsplit(site).netloc for site in (OPENALEX, CROSSREF, EUROPE, PMC, ARXIV, UCI, ZENODO))


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False,
                                     separators=(",", ":")).encode("ascii")).hexdigest()


def terms(queries, maximum=3):
    """Only short public keyword phrases. No URLs, paths or contact addresses."""
    if not isinstance(queries, list) or not 1 <= len(queries) <= maximum:
        raise ValueError(f"공개 검색어를 1~{maximum}개로 지정하세요.")
    result = []
    for q in queries:
        if (not isinstance(q, str) or not 2 <= len(q.strip()) <= 120 or not q.isprintable()
                or re.search(r"[@\\/:?]|www\.|\d{8,}", q, re.I) or not any(c.isalpha() for c in q)):
            raise ValueError("경로·주소·개인 식별 정보가 없는 짧은 공개 검색어가 필요합니다.")
        result.append(" ".join(q.split()))
    return list(dict.fromkeys(result))


def get(url, params=None, *, limit=3_000_000):
    """Callers build paths from validated IDs, never links returned in metadata."""
    dest = urlsplit(url)
    if (dest.scheme != "https" or dest.netloc not in _HOSTS or dest.query or dest.fragment
            or "\\" in url or ".." in dest.path.split("/")):
        raise ValueError("허용된 공개 저장소의 자료 요청만 가능합니다.")
    # Large Europe PMC result pages contain abstracts and repeated metadata.
    compress = url == EUROPE + "/europepmc/webservices/rest/search"
    req = Request(url + ("?" + urlencode(params) if params else ""), headers={
        "User-Agent": "ThinkTank/2.0 (https://github.com/andongmin94/think-tank)",
        "Accept-Encoding": "gzip" if compress else "identity",
    })
    try:
        with build_opener(_NoRedirect()).open(req, timeout=15) as response:
            raw = response.read(limit + 1)
            if compress and len(raw) <= limit and response.headers.get("Content-Encoding", "").lower() == "gzip":
                with gzip.GzipFile(fileobj=BytesIO(raw), mode="rb") as stream:
                    raw = stream.read(limit + 1)
    except (OSError, http.client.HTTPException, EOFError, zlib.error) as exc:
        raise ValueError(f"{dest.netloc} 조회 실패 ({getattr(exc, 'code', type(exc).__name__)})") from exc
    if not raw or len(raw) > limit:
        raise ValueError(f"{dest.netloc} 응답이 비었거나 크기 한도를 넘었습니다.")
    return raw


def read_json(url, params=None):
    try:
        raw = json.loads(get(url, params))
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError) as exc:
        raise ValueError("공개 저장소의 JSON을 읽을 수 없습니다.") from exc
    if not isinstance(raw, dict):
        raise ValueError("공개 저장소 응답 형식이 다릅니다.")
    return raw

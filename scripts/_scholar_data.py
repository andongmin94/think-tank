"""Find and freeze a reusable, complete CSV from UCI or Zenodo. No downloaded code."""

import csv
from datetime import datetime
import hashlib
import io
import math
import re
from urllib.parse import quote

import _scholar_public as public
from _scholar_sources import _DOI, _text

_MAX_BYTES = 2_000_000
_LICENSES = {"cc-by-4.0": "CC BY 4.0", "cc-zero": "CC0 1.0", "cc0-1.0": "CC0 1.0"}
_UCI = "UCI Machine Learning Repository"
_EMPTY = {"", "?", "NA", "N/A", "NaN", "null", "NULL"}
_NUMBER = re.compile(r"[+-]?(?:(?:0|[1-9][0-9]*)(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")
_HEX = re.compile(r"[0-9a-f]{64}")


def _words(title):
    return [s for s in re.findall(r"[^\W_]+", title.casefold())
            if s not in {"uci", "zenodo", "dataset", "data", "set", "datasets", "csv", "repository"}]


def _rank(title, query):
    name, words = _words(title), _words(query)
    common = len(set(name) & set(words))
    if not common or common < min(len(set(name)), len(set(words))):
        return 0
    return 2 * common / (len(set(words)) + len(set(name)))


def _column(values, kind):
    """Keep codes such as 001 unchanged. Never turn missing values into zeros."""
    data = [s for s in values if s is not None]
    if not data or kind in {"categorical", "binary", "date", "text"}:
        return values
    if all(_NUMBER.fullmatch(s) for s in data):
        def convert(s):
            if s is None:
                return None
            n = float(s) if re.search(r"[.eE]", s) else int(s)
            if not math.isfinite(n) or (type(n) is int and n.bit_length() > 256):
                raise ValueError("CSV의 수치가 유효 범위를 넘었습니다.")
            return n
        return [convert(s) for s in values]
    return values


def _parse(raw, variables, missing):
    if len(raw) > _MAX_BYTES or b"\x00" in raw:
        raise ValueError("크기 한도를 넘었거나 텍스트 CSV가 아닙니다.")
    empty = _EMPTY | ({missing} if missing else set())
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        headers = [h.strip() for h in next(reader, [])]
        if (not 1 <= len(headers) <= 50 or len(set(headers)) != len(headers)
                or any(not h or len(h) > 100 or not h.isprintable() for h in headers)
                or not any(c.isalpha() for h in headers for c in h)
                or all(_NUMBER.fullmatch(h) or h in empty for h in headers)):
            raise ValueError("고유한 열 이름이 있는 CSV만 읽을 수 있습니다.")
        table = []
        for row in reader:
            if not row:
                continue
            if len(table) >= 5000 or len(row) != len(headers) or any(len(v) > 1024 for v in row):
                raise ValueError("5,000행을 넘거나 행 길이 또는 셀 값이 잘못된 CSV입니다.")
            table.append([None if v.strip() in empty else v.strip() for v in row])
    except (csv.Error, UnicodeError) as exc:
        raise ValueError("UTF-8 CSV를 읽을 수 없습니다.") from exc
    if not table:
        raise ValueError("데이터 행이 없습니다.")
    kinds = {var["name"]: var["type"].lower() for var in variables}
    cols = [_column(c, kinds.get(h)) for h, c in zip(headers, zip(*table, strict=True), strict=True)]
    return headers, [dict(zip(headers, row, strict=True)) for row in zip(*cols, strict=True)]


def _table(meta, raw, missing="", expected=None):
    columns, rows = _parse(raw, meta["variables"], missing)
    if expected and len(rows) != expected:
        raise ValueError("카탈로그의 행 수와 CSV 전체 행 수가 다릅니다.")
    info = {**meta, "retrieved_at": public.now(), "columns": columns, "row_count": len(rows),
            "download_sha256": hashlib.sha256(raw).hexdigest(), "sha256": public.digest(rows),
            "missing_values": {c: sum(r[c] is None for r in rows) for c in columns}}
    result = {**info, "metadata_sha256": public.digest(info), "rows": rows}
    validate(result)
    return result


def _uci(query, entry, fetch=None):
    key = entry["id"]
    if type(key) is not int or not 0 < key <= 9999999:
        raise ValueError("UCI 식별자를 확인하세요.")
    meta = public.read_json(public.UCI + "/api/dataset", {"id": key})["data"]
    page = meta["repository_url"]
    download = f"{public.UCI}/static/public/{key}/data.csv"
    if (meta.get("uci_id") != key or meta["name"] != entry["name"] or meta["data_url"] != download
            or not _uci_page(key, page) or meta["num_instances"] < 1
            or (fetch is None and meta["num_instances"] > 5000)):
        raise ValueError("UCI 원본 식별자, CSV 주소 또는 전체 표본 크기를 확인하세요.")
    license_page = public.get(page)
    if not re.search(rb'This dataset is licensed under a\s*<a [^>]*href="https://creativecommons\.org/licenses/by/4\.0/', license_page, re.I):
        raise ValueError("UCI 자료에서 허용하는 CC BY 4.0 라이선스를 확인할 수 없습니다.")
    variables = [{key: _text(v.get(key), 128) for key in ("name", "type", "units", "role")}
                 for v in meta.get("variables") or []]
    record = {"provider": _UCI, "id": key, "title": _text(meta["name"]), "url": page,
              "download_url": download, "doi": _text(meta.get("dataset_doi"), 240),
              "license": "CC BY 4.0", "description": _text(meta.get("abstract"), 800),
              "authors": [_text(c, 150) for c in (meta.get("creators") or [])[:40]],
              "matched_query": query, "variables": variables}
    missing = _text(meta.get("missing_values_symbol"), 32)
    if fetch:
        return fetch(record, missing=missing, expected=meta["num_instances"])
    return _table(record, public.get(download, limit=_MAX_BYTES), missing, meta["num_instances"])


def _uci_page(key, page):
    return (isinstance(page, str) and re.fullmatch(
        re.escape(public.UCI) + rf"/dataset/{key}/[A-Za-z0-9%._+~-]+", page) and not page.endswith(("/.", "/..")))


def _zen_url(key, filename):
    if not re.fullmatch(r"[\w .()+-]{1,160}\.csv", filename, re.I):
        raise ValueError("Zenodo의 단일 CSV 파일 이름이 필요합니다.")
    return f"{public.ZENODO}/api/records/{key}/files/{quote(filename, safe='')}/content"


def _zenodo(query, hit, fetch=None):
    meta, key = hit["metadata"], hit["id"]
    if (type(key) is not int or key <= 0 or meta["access_right"] != "open"
            or meta["resource_type"]["type"] != "dataset" or meta["license"]["id"] not in _LICENSES):
        raise ValueError("공개 재사용 조건을 확인할 수 없는 자료입니다.")
    files = [f for f in hit["files"] if f["key"].lower().endswith(".csv")]
    if len(files) != 1 or files[0]["size"] <= 0 or (fetch is None and files[0]["size"] > _MAX_BYTES):
        raise ValueError("데이터를 일부만 읽지 않도록 단일 CSV가 있는 레코드만 사용합니다.")
    file = files[0]
    url = _zen_url(key, file["key"])
    record = {"provider": "Zenodo", "id": key, "title": _text(meta["title"]),
              "url": f"{public.ZENODO}/records/{key}", "download_url": url, "filename": file["key"],
              "doi": _text(hit.get("doi"), 240), "license": _LICENSES[meta["license"]["id"]],
              "authors": [_text(c.get("name"), 150) for c in (meta.get("creators") or [])[:40]],
              "description": _text(meta.get("description"), 800),
              "matched_query": query, "variables": []}
    if fetch:
        return fetch(record, size=file["size"], checksum=file["checksum"])
    raw = public.get(url, limit=_MAX_BYTES)
    # Zenodo publishes an MD5 transport checksum. The study itself records SHA-256.
    if (len(raw) != file["size"]
            or file["checksum"] != "md5:" + hashlib.md5(raw, usedforsecurity=False).hexdigest()):
        raise ValueError("Zenodo에서 제공한 CSV 체크섬 또는 크기와 다릅니다.")
    return _table(record, raw)


def search(queries: list[str], *, fetch=None) -> dict:
    """Check the catalog locally before querying Zenodo for a matching open title."""
    queries = public.terms(queries)
    skipped, ranked = [], []
    try:
        catalog = public.read_json(public.UCI + "/api/datasets/list", {"filter": "python"})["data"]
        for entry in catalog:
            best = max(queries, key=lambda q: _rank(entry["name"], q))
            if _rank(entry["name"], best) >= 0.5:
                ranked.append((_rank(entry["name"], best), best, entry))
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        skipped.append(str(exc))
    for _, query, entry in sorted(ranked, key=lambda a: -a[0])[:3]:
        try:
            return _uci(query, entry, fetch)
        except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as exc:
            skipped.append(str(exc))
    for query in queries:
        phrase = " ".join(_words(query))
        if not phrase:
            continue
        try:
            result = public.read_json(public.ZENODO + "/api/records", {
                "q": 'resource_type.type:dataset AND access.status:open AND filetype:csv '
                     f'AND metadata.title:"{phrase}"', "size": 8, "sort": "bestmatch"})
            hits = result["hits"]["hits"]
            candidates = sorted(hits, key=lambda h: -_rank(h["metadata"]["title"], query))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            skipped.append(str(exc))
            continue
        for hit in candidates[:3]:
            try:
                if _rank(hit["metadata"]["title"], query):
                    return _zenodo(query, hit, fetch)
            except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError) as exc:
                skipped.append(str(exc))
    reason = " · ".join(dict.fromkeys(skipped))[:350] or "일치하는 제목 없음"
    raise ValueError(f"UCI·Zenodo에서 검증 가능한 공개 CSV 전체를 확보하지 못했습니다. {reason}")


def valid_source(info):
    """Both storage modes bind downloads to the original repository and its license."""
    key = info["id"]
    if type(key) is not int or key <= 0 or not isinstance(info["title"], str) or not info["title"]:
        return False
    if info["provider"] == _UCI:
        return (_uci_page(key, info["url"]) and info["license"] == "CC BY 4.0"
                and info["download_url"] == f"{public.UCI}/static/public/{key}/data.csv")
    return (info["provider"] == "Zenodo" and info["url"] == f"{public.ZENODO}/records/{key}"
            and info["download_url"] == _zen_url(key, info["filename"])
            and info["license"] in _LICENSES.values())


def validate(dataset: dict) -> None:
    """Offline consistency, including the identity of the source and all recorded observations."""
    try:
        info = {k: v for k, v in dataset.items() if k not in ("rows", "metadata_sha256")}
        headers, rows = info["columns"], dataset["rows"]
        if (not valid_source(info)
                or (info["doi"] and not _DOI.fullmatch(info["doi"]))
                or not _HEX.fullmatch(info["download_sha256"]) or info["sha256"] != public.digest(rows)
                or public.digest(info) != dataset["metadata_sha256"]
                or datetime.fromisoformat(info["retrieved_at"]).utcoffset() is None
                or not isinstance(headers, list) or not 1 <= len(headers) <= 50 or len(set(headers)) != len(headers)
                or not isinstance(rows, list) or not 1 <= len(rows) <= 5000 or info["row_count"] != len(rows)
                or any(not isinstance(h, str) or not h or len(h) > 100 for h in headers)):
            raise ValueError("공개 데이터셋의 출처, 행 수 또는 해시가 일치하지 않습니다.")
        fields = set(headers)
        for row in rows:
            if not isinstance(row, dict) or row.keys() != fields or any(
                    type(v) not in (str, int, float, type(None)) or (isinstance(v, str) and len(v) > 1024)
                    for v in row.values()):
                raise ValueError("행 또는 셀의 형식이 잘못되었습니다.")
        if {c: sum(row[c] is None for row in rows) for c in headers} != info["missing_values"]:
            raise ValueError("결측치 집계가 일치하지 않습니다.")
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("유효한 공개 데이터셋 기록이 필요합니다.") from exc


def context(dataset: dict) -> dict:
    """The model needs a schema and representative formatting, not a copy of the data."""
    result = {k: dataset[k] for k in ("title", "provider", "url", "doi", "license", "description", "variables",
                                      "row_count", "matched_query", "columns", "missing_values")}
    rows = dataset["rows"]
    result["sample_rows"] = [
        {k: v[:96] if isinstance(v, str) else v for k, v in rows[i].items()}
        for i in sorted({0, len(rows) // 2, len(rows) - 1})]
    return result

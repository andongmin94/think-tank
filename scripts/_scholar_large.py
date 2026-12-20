"""Stream a licensed CSV and verify two independent, read-only SQLite analyses."""

from contextlib import closing
import csv
from datetime import datetime
from functools import lru_cache
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from urllib.request import Request, build_opener

from _publication_files import digest_file, ensure_unlinked
import _scholar_data as data
import _scholar_public as public
from _scholar_sources import _DOI, _NoRedirect


_MAX_BYTES = 2 * 1024**3
_MAX_COLUMNS = 256
_MAX_RECORD = 1024 * 1024
_FUNCTIONS = ("avg count sum total min max abs round coalesce ifnull nullif iif lower upper "
              "trim ltrim rtrim length substr substring instr").split()
GUIDE = """Return a brief approach and a single plain SQLite SELECT (or nonrecursive WITH ... SELECT) in code.
The local table observations contains the full download, not just the sample. Double-quote exact column names.
Use column_types and NULLs, and follow the planned filters and missingness rules. Return exactly one row,
one finite numeric result per metric, using its exact key as the column alias. Aggregate over rows.
No Python, files, parameters, extension loading, data changes, PRAGMAs, randomness, row identifiers,
recursive queries, joins between individual observations or external tables. No hardcoded results.
Use CASE WHEN, CAST and arithmetic as needed. Force real division with 1.0, guard zero denominators.
Permitted functions: """ + ", ".join(_FUNCTIONS) + """. Derive each metric from observations. Prefer direct
conditional aggregates for the primary and a distinct algebraic or grouped calculation for replication.
Both implementations must agree before presentation rounding. A smaller subset must change each metric."""


def _path(project):
    path = Path(project) / "scholar" / "dataset.csv"
    ensure_unlinked(path)
    return path


def _download(meta, target, size=None, checksum=None):
    # Both providers have a fixed origin and an identifier-derived path. Never open a supplied URL.
    if not data.valid_source(meta) or (size is not None and not 0 < size <= _MAX_BYTES):
        raise ValueError("허용된 공개 저장소의 2 GiB 이하 CSV만 받을 수 있습니다.")
    request = Request(meta["download_url"], headers={"Accept-Encoding": "identity",
                      "User-Agent": "ThinkTank/3.0 (https://github.com/andongmin94/think-tank)"})
    sha = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False) if size is not None else None
    length = 0
    try:
        with build_opener(_NoRedirect()).open(request, timeout=45) as response, target.open("xb") as output:
            declared = int(response.headers.get("Content-Length", 0))
            if (response.status != 200 or response.headers.get("Content-Range")
                    or not 0 <= declared <= _MAX_BYTES or (size and declared and declared != size)):
                raise ValueError("CSV 응답이 전체 원본이 아니거나 크기 한도를 넘습니다.")
            while block := response.read(1024 * 1024):
                length += len(block)
                if length > _MAX_BYTES or (size and length > size):
                    raise ValueError("CSV가 허용된 크기를 초과합니다.")
                sha.update(block)
                if md5 is not None:
                    md5.update(block)
                output.write(block)
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError("공개 CSV를 완전히 내려받지 못했습니다.") from exc
    if (not length or (declared and length != declared)
            or (md5 is not None and (length != size or "md5:" + md5.hexdigest() != checksum))):
        raise ValueError("CSV 바이트 수 또는 저장소 체크섬이 일치하지 않습니다.")
    return length, sha.hexdigest()


def _headers_ok(names):
    return (1 <= len(names) <= _MAX_COLUMNS and len({c.casefold() for c in names}) == len(names)
            and all(0 < len(c) <= 100 and c.isprintable() for c in names)
            and any(c.isalpha() for name in names for c in name)
            and not {"rowid", "oid", "_rowid_"}.issubset(c.casefold() for c in names))


def _rows(stream, marker, digest):
    """Hash ordered JSON lines of trimmed fields with a single representation for missing cells."""
    remaining = _MAX_RECORD

    def lines():
        nonlocal remaining
        while line := stream.readline(remaining + 1):
            remaining -= len(line)
            if remaining < 0 or "\0" in line:
                raise ValueError("CSV 레코드가 너무 길거나 잘못된 문자를 포함합니다.")
            yield line

    empty = data._EMPTY | {marker}
    encode = json.JSONEncoder(ensure_ascii=False, separators=(",", ":")).encode
    try:
        reader = csv.reader(lines(), strict=True)
        headers = [h.strip() for h in next(reader, [])]
        if not _headers_ok(headers) or all(data._NUMBER.fullmatch(h) or h in empty for h in headers):
            raise ValueError("서로 다른 열 이름이 있는 256열 이하 CSV가 필요합니다.")
        digest.update((encode(headers) + "\n").encode())
        remaining = _MAX_RECORD
        yield headers
        for row in reader:
            remaining = _MAX_RECORD
            if not row:
                continue
            if len(row) != len(headers) or any(len(v) > 4096 for v in row):
                raise ValueError("CSV 열 수가 일치하지 않거나 셀이 4096자를 초과합니다.")
            clean = [None if (v := x.strip()) in empty else v for x in row]
            digest.update((encode(clean) + "\n").encode())
            yield clean
    except (csv.Error, UnicodeError) as exc:
        raise ValueError("UTF-8 CSV 형식이 아닙니다.") from exc


def _kind(v):
    if not data._NUMBER.fullmatch(v):
        return 2  # identifiers such as 001 are text
    if any(c in v for c in ".eE"):
        if not math.isfinite(float(v)):
            raise ValueError("CSV 실수의 표현 범위를 넘었습니다.")
        return 1
    return 0 if -2**63 <= int(v) < 2**63 else 2


def _profile(path, variables, missing, expected):
    declared = {v["name"]: v["type"].lower() for v in variables}
    digest = hashlib.sha256()
    kind = lru_cache(4096)(_kind)
    preview = []
    count = 0
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = _rows(stream, missing, digest)
        cols = next(rows)
        types = [2 if declared.get(c) in {"categorical", "text", "date"} else 0 for c in cols]
        nulls = [0] * len(cols)
        for count, row in enumerate(rows, 1):
            if count <= 5:
                preview.append(row)
            for j, value in enumerate(row):
                if value is None:
                    nulls[j] += 1
                elif types[j] < 2 and value not in ("0", "1"):
                    inferred = kind(value)
                    if inferred > types[j]:
                        types[j] = inferred
    if not count or (expected is not None and count != expected):
        raise ValueError("CSV 전체 행 수가 카탈로그와 다르거나 관측값이 없습니다.")
    kinds = {c: ("INTEGER", "REAL", "TEXT")[types[j]] if nulls[j] < count else "TEXT"
             for j, c in enumerate(cols)}
    casts = {"INTEGER": int, "REAL": float, "TEXT": str}
    sample = [{c: casts[kinds[c]](v) if v is not None else None for c, v in zip(cols, row, strict=True)}
              for row in preview]
    return {"columns": cols, "column_types": kinds, "row_count": count, "rows": sample,
            "missing_symbol": missing, "missing_values": dict(zip(cols, nulls, strict=True)),
            "sha256": digest.hexdigest()}


def search(queries, project):
    path = _path(project)
    if path.exists():
        raise ValueError("기존 scholar/dataset.csv를 덮어쓰지 않습니다.")

    def fetch(meta, missing="", expected=None, size=None, checksum=None):
        path.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent, prefix=".csv-") as folder:
            temp = Path(folder) / "download.csv"
            length, sha = _download(meta, temp, size, checksum)
            profile = _profile(temp, meta["variables"], missing, expected)
            info = {**meta, **profile, "storage": "csv", "byte_count": length,
                    "download_sha256": sha, "retrieved_at": public.now()}
            table = {**info, "metadata_sha256": public.digest(info)}
            _validate_meta(table)
            ensure_unlinked(path)
            # Both operations fail if another file appeared while we were downloading.
            if os.name == "nt":
                temp.rename(path)
            else:
                os.link(temp, path)
            return table

    return data.search(queries, fetch=fetch)


def _validate_meta(table):
    try:
        meta = {k: v for k, v in table.items() if k != "metadata_sha256"}
        n, cols, preview = table["row_count"], table["columns"], table["rows"]
        missing, kinds = table["missing_values"], table["column_types"]
        if (not data.valid_source(meta) or table["storage"] != "csv"
                or type(n) is not int or n <= 0 or type(table["byte_count"]) is not int
                or not 0 < table["byte_count"] <= _MAX_BYTES
                or not _headers_ok(cols) or set(cols) != missing.keys() or set(cols) != kinds.keys()
                or any(kind not in {"INTEGER", "REAL", "TEXT"} for kind in kinds.values())
                or any(type(v) is not int or not 0 <= v <= n for v in missing.values())
                or len(preview) != min(n, 5) or any(row.keys() != set(cols) for row in preview)
                or (meta["doi"] and not _DOI.fullmatch(meta["doi"]))
                or datetime.fromisoformat(meta["retrieved_at"]).utcoffset() is None
                or not all(data._HEX.fullmatch(meta[k]) for k in ("sha256", "download_sha256"))
                or public.digest(meta) != table["metadata_sha256"]):
            raise ValueError("대용량 CSV의 출처·열·미리보기 또는 해시가 일치하지 않습니다.")
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("유효한 대용량 CSV 기록이 필요합니다.") from exc


def validate(dataset, project, *, verify=False):
    _validate_meta(dataset)
    path = _path(project)
    if (not path.is_file() or path.stat().st_size != dataset["byte_count"]
            or (verify and digest_file(path) != dataset["download_sha256"])):
        raise ValueError("보존한 scholar/dataset.csv 파일이 없거나 변경되었습니다.")


def context(dataset):
    return {**data.context(dataset), "storage": "csv", "column_types": dataset["column_types"],
            "byte_count": dataset["byte_count"]}


def _load(db, path, table):
    """Build a private, disk-backed scratch table. No CSV row or generated SQL becomes DDL."""
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA temp_store=FILE")
    db.execute("PRAGMA cache_size=-16384")
    cols = table["columns"]
    types = table["column_types"]
    names = ['"' + name.replace('"', '""') + '" ' + types[name] for name in cols]
    db.execute("CREATE TABLE observations (" + ",".join(names) + ")")
    normalized = hashlib.sha256()
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = _rows(stream, table["missing_symbol"], normalized)
        if next(rows) != cols:
            raise ValueError("보존한 CSV의 열 순서가 달라졌습니다.")
        db.executemany("INSERT INTO observations VALUES (" + ",".join("?" * len(cols)) + ")", rows)
    if db.total_changes != table["row_count"] or normalized.hexdigest() != table["sha256"]:
        raise ValueError("정규화한 전체 데이터의 행 수 또는 해시가 일치하지 않습니다.")
    db.commit()
    db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 32_768)
    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2 * _MAX_RECORD)
    db.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 100)
    db.setlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 8)
    db.setlimit(sqlite3.SQLITE_LIMIT_VDBE_OP, 25_000)
    db.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 0)


def _authorize(action, table, arg, database, source):
    if (action == sqlite3.SQLITE_SELECT
            or (action == sqlite3.SQLITE_READ and table == "observations" and database in {"main", "temp"})
            or (action == sqlite3.SQLITE_FUNCTION and arg in _FUNCTIONS)):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _run(db, code, keys, n, *, probe=False):
    if not re.match(r"\s*(SELECT|WITH)\b", code, re.I) or len(code) > 16_000:
        raise ValueError("하나의 SQLite SELECT 또는 WITH 집계 쿼리가 필요합니다.")
    budget = max(200, min(n // 20, 200_000))

    def tick():
        nonlocal budget
        budget -= 1
        return budget < 0

    db.execute("PRAGMA query_only=ON")
    db.set_authorizer(_authorize)
    db.set_progress_handler(tick, 10_000)
    try:
        # Ignore formatting, comments and alias changes when comparing the two plans.
        shape = tuple(op[1] for op in db.execute("EXPLAIN " + code)) if not probe else None
        result = db.execute(code)
        fields = [item[0] for item in result.description]
        records = result.fetchmany(2)
        if len(records) != 1 or len(fields) != len(keys) or set(fields) != set(keys):
            raise ValueError("등록한 지표 이름과 정확히 일치하는 한 행만 반환하세요.")
        values = dict(zip(fields, records[0], strict=True))
        if not probe and any(type(v) not in (int, float) or not math.isfinite(v) for v in values.values()):
            raise ValueError("모든 지표에 유한한 숫자가 필요합니다. NULL과 분모를 확인하세요.")
        return values, shape
    except (sqlite3.Error, MemoryError, OverflowError) as exc:
        reason = str(exc).split(":", 1)[0]
        if reason not in {"no such column", "no such function", "no such table", "ambiguous column name",
                          "interrupted", "integer overflow", "not authorized", "not authorized to use function"}:
            reason = "invalid or unsupported SQL"
        raise ValueError(f"SQLite {reason}. Check identifiers, permitted functions and query complexity.") from exc
    finally:
        db.set_progress_handler(None, 0)
        db.set_authorizer(None)
        db.execute("PRAGMA query_only=OFF")


def _calculate(db, code, keys, table):
    n = table["row_count"]
    values, shape = _run(db, code, keys, n)
    if _run(db, code, keys, n)[0] != values:
        raise ValueError("같은 표 전체를 두 번 계산한 결과가 다릅니다.")
    # A temporary view shadows the table only during dependence checks.
    id_column = next(c for c in ("rowid", "_rowid_", "oid")
                     if c not in {k.casefold() for k in table["columns"]})
    unchanged = set(keys)
    for subset in ("% 2 = 0", f"<= {max(1, n // 3)}", f"> {n - max(1, n // 5)}"):
        if n < 2:
            break
        db.execute(f"CREATE TEMP VIEW observations AS SELECT * FROM main.observations WHERE {id_column} {subset}")
        try:
            sample, _ = _run(db, code, keys, n, probe=True)
            unchanged = {k for k in unchanged if sample[k] is None or sample[k] == values[k]}
        finally:
            db.execute("DROP VIEW temp.observations")
        if not unchanged:
            return values, shape
    raise ValueError("부분집합에서도 입력 의존성을 확인하지 못한 지표입니다. " + ", ".join(sorted(unchanged)))


def compare(plan, records, primary, replica, dataset, project):
    """Repeat each query and compare the metrics on one complete, verified snapshot."""
    from _scholar_evidence import TOLERANCE

    if plan["kind"] != "dataset":
        raise ValueError("공개 데이터 분석 설계가 필요합니다.")
    validate(dataset, project, verify=True)
    keys = [metric["key"] for metric in plan["metrics"]]
    results, errors, hashes, shapes = {}, {}, {}, {}
    with closing(sqlite3.connect("", cached_statements=0)) as db:
        try:
            _load(db, _path(project), dataset)
        except sqlite3.Error as exc:
            raise ValueError("원본 전체를 SQLite 임시 표에 적재하지 못했습니다. 디스크 여유 공간을 확인하세요.") from exc
        for name, item in (("experiment", primary), ("replicate", replica)):
            code = item["code"]
            hashes[name] = hashlib.sha256(code.encode()).hexdigest()
            try:
                results[name], shapes[name] = _calculate(db, code, keys, dataset)
            except ValueError as exc:
                errors[name] = str(exc)[:400]
    if not errors and shapes["experiment"] == shapes["replicate"]:
        errors["replicate"] = "두 SQL의 연산 구조가 같습니다. 별도의 집계 방식으로 검산하세요."
    if not errors:
        for key in keys:
            a, b = results["experiment"][key], results["replicate"][key]
            if not (a == b if type(a) is type(b) is int else math.isclose(a, b, **TOLERANCE)):
                errors["experiment"] = errors["replicate"] = f"{key} 불일치. 집계 대상·결측 처리와 계산을 재검토하세요."
                break
    return {"passed": not errors, "code_sha256": hashes, "values": results, "errors": errors}

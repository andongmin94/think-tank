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
For a binary confusion matrix design, explicitly name the confusion matrix and its TP, FP, FN and TN
in the method. Define disjoint groups in metric order and state the required input columns.
The runner verifies the full row count and hashes separately. Do not gate results on a fixed row count
or full-data totals. The same SQL must also return one row on smaller subsets. On repair, retain the
assigned strategy and fix the failing condition. Each metric must vary on at least one subset.
Both implementations must agree before rounding."""


def binary_matrix(plan):
    """Apply the cell-count contract to designs that specify a binary confusion matrix."""
    method = plan.get("method", "")
    return bool(re.search(r"confusion[\s-]+matri(?:x|ces)\b|혼동\s*행렬", method, re.I)
                and (re.search(r"\bbinary\b|이진|이항", method, re.I)
                     or {"tp", "fp", "fn", "tn"} <= set(re.findall(r"\b\w+\b", method.lower()))))


def guide(role, plan):
    if not plan or not binary_matrix(plan):
        return GUIDE
    strategy = (
        "Primary: use direct conditional aggregates on input rows without GROUP BY. Derive cells "
        "from the group total, actual positives, predicted positives and true positives."
        if role == "experiment" else
        "Verifier: first GROUP BY the group (if multiple), actual label and predicted label as separate "
        "keys, with COUNT(*) per cell. Compute every metric from those frequencies. Preserve this GROUP BY "
        "on repair. Never substitute direct conditional counts over observations, even with another function."
    )
    return GUIDE + "\n" + strategy + """
In the SAME single result row, also return these exact integer audit columns, separate from the metrics:
__excluded (distinct input rows excluded, counted once each), __tp1, __fp1, __fn1, __tn1 for the first
group in registered metric order, __tp2, __fp2, __fn2, __tn2 for the second if present, and so on.
Count each retained row once. Use zero for absent cells. For each required source column X, also return
"__missing_X" and "__invalid_X" with X replaced by the exact column name. Count NULLs and invalid non-NULLs
separately over all input rows before filtering. No other columns. Keep all audit outputs on subsets."""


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


def _direct_counts(ops):
    # SUM(CASE ... THEN 1 ELSE 0 END) and COUNT(CASE ... THEN 1 END) compile
    # to the same indicator calculation except for the last Integer/Null.
    steps = [i for i, op in enumerate(ops) if op[1] == "AggStep"]
    if (any(op[1] == "Compare" for op in ops)
            or any(ops[i][5] not in {"sum(1)", "total(1)", "count(1)", "count(0)"} for i in steps)):
        return False
    return any(ops[i-3][1:3] == ("Integer", 1) and ops[i-2][1] == "Goto"
               and ops[i-1][1:3] in (("Integer", 0), ("Null", 0)) for i in steps if i >= 3)


def _matrix_strategy(db, code, ops, role):
    # The scratch table has no indexes. Inspect the compiled query, not comments or an unused CTE.
    grouped = any(row[3].endswith(" FOR GROUP BY") for row in db.execute("EXPLAIN QUERY PLAN " + code))
    if role == "experiment":
        if grouped:
            raise ValueError("첫 SQL은 GROUP BY 없이 원본 행을 조건별로 직접 집계하세요.")
        return 0
    width = max((row[4] for row in ops if row[1] == "Compare"), default=0)
    if not grouped or width < 2 or not any(row[1] == "AggStep" and row[5] == "count(0)" for row in ops):
        raise ValueError("검산 SQL은 실제·예측 값을 별도 열로 GROUP BY 하고 COUNT(*)로 센 혼동행렬을 사용하세요.")
    return width


def _matrix_counts(counts, table, n, *, probe):
    if any(type(v) is not int or not 0 <= v <= n for v in counts.values()):
        raise ValueError("혼동행렬과 제외·결측·무효 건수는 음수가 아닌 정수여야 합니다.")
    groups = sum(k.startswith("__tp") for k in counts)
    cells = {f"__{cell}{i}" for i in range(1, groups + 1) for cell in ("tp", "fp", "fn", "tn")}
    cols = [c for c in table["columns"] if "__missing_" + c in counts]
    quality = {prefix + c for c in cols for prefix in ("__missing_", "__invalid_")}
    if not groups or not cols or counts.keys() != cells | quality | {"__excluded"}:
        raise ValueError("집단별 혼동행렬 네 칸과 제외 건수, 각 입력 열의 결측·무효 건수를 모두 반환하세요.")
    excluded = counts["__excluded"]
    if sum(counts[k] for k in cells) + excluded != n:
        raise ValueError("혼동행렬과 제외 건수의 합이 입력 행 수와 다릅니다. 부분 표에서도 직접 세세요.")
    for col in cols:
        missing = counts["__missing_" + col]
        if (missing + counts["__invalid_" + col] > excluded
                or (not probe and missing != table["missing_values"][col])):
            raise ValueError("열별 결측·무효 건수를 제외 전 자료와 대조하세요.")


def _run(db, code, keys, n, *, probe=False, matrix=None):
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
        ops = list(db.execute("EXPLAIN " + code)) if not probe else []
        shape = tuple(op[1] for op in ops)
        width = _matrix_strategy(db, code, ops, matrix) if matrix and not probe else 0
        result = db.execute(code)
        fields = [item[0] for item in result.description]
        records = result.fetchmany(2)
        metrics = [f for f in fields if not (matrix and f.startswith("__"))]
        if len(records) != 1 or len(fields) != len(set(fields)) or set(metrics) != set(keys):
            raise ValueError("등록한 지표 이름과 정확히 일치하는 한 행만 반환하세요.")
        values = dict(zip(fields, records[0], strict=True))
        if width == 2 and "__tp2" in values:
            raise ValueError("검산 SQL은 집단·실제·예측 세 열을 함께 GROUP BY 하세요.")
        if not probe and any(type(v) not in (int, float) or not math.isfinite(v) for v in values.values()):
            raise ValueError("모든 지표에 유한한 숫자가 필요합니다. NULL과 분모를 확인하세요.")
        return values, shape, _direct_counts(ops)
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


def _calculate(db, code, keys, table, *, matrix=None):
    n = table["row_count"]
    values, shape, direct = _run(db, code, keys, n, matrix=matrix)
    if _run(db, code, keys, n, matrix=matrix)[0] != values:
        raise ValueError("같은 표 전체를 두 번 계산한 결과가 다릅니다.")
    if matrix:
        _matrix_counts({k: v for k, v in values.items() if k not in keys}, table, n, probe=False)
    # A temporary view shadows the table only during dependence checks.
    id_column = next(c for c in ("rowid", "_rowid_", "oid")
                     if c not in {k.casefold() for k in table["columns"]})
    unchanged = set(keys)
    first, last = max(1, n // 3), max(1, n // 5)
    for subset, size in (("% 2 = 0", n // 2), (f"<= {first}", first), (f"> {n - last}", last)):
        if n < 2:
            break
        db.execute(f"CREATE TEMP VIEW observations AS SELECT * FROM main.observations WHERE {id_column} {subset}")
        try:
            sample = _run(db, code, keys, n, probe=True, matrix=matrix)[0]
            if matrix:
                _matrix_counts({k: v for k, v in sample.items() if k not in keys}, table, size, probe=True)
            unchanged = {k for k in unchanged if sample[k] is None or sample[k] == values[k]}
        finally:
            db.execute("DROP VIEW temp.observations")
        if not unchanged:
            return values, shape, direct
    if matrix:
        raise ValueError("부분 표에서 지표가 모두 NULL이거나 변하지 않습니다. 전체 행 수 고정 조건을 빼고 집계 방식은 유지하세요. "
                         + ", ".join(sorted(unchanged)))
    raise ValueError("부분집합에서도 입력 의존성을 확인하지 못한 지표입니다. " + ", ".join(sorted(unchanged)))


def compare(plan, records, primary, replica, dataset, project, *, legacy=False):
    """Repeat each query and compare the metrics on one complete, verified snapshot."""
    from _scholar_evidence import TOLERANCE

    if plan["kind"] != "dataset":
        raise ValueError("공개 데이터 분석 설계가 필요합니다.")
    validate(dataset, project, verify=True)
    keys = [metric["key"] for metric in plan["metrics"]]
    matrix = not legacy and binary_matrix(plan)
    audits = {}
    results, errors, hashes, shapes, direct = {}, {}, {}, {}, {}
    with closing(sqlite3.connect("", cached_statements=0)) as db:
        try:
            _load(db, _path(project), dataset)
        except sqlite3.Error as exc:
            raise ValueError("원본 전체를 SQLite 임시 표에 적재하지 못했습니다. 디스크 여유 공간을 확인하세요.") from exc
        for name, item in (("experiment", primary), ("replicate", replica)):
            code = item["code"]
            hashes[name] = hashlib.sha256(code.encode()).hexdigest()
            try:
                values, shapes[name], direct[name] = _calculate(db, code, keys, dataset, matrix=name if matrix else None)
                results[name] = {k: v for k, v in values.items() if k in keys}
                if matrix:
                    audits[name] = {k: v for k, v in values.items() if k not in keys}
            except ValueError as exc:
                errors[name] = str(exc)[:400]
    if not errors and shapes["experiment"] == shapes["replicate"]:
        errors["replicate"] = "두 SQL의 연산 구조가 같습니다. 별도의 집계 방식으로 검산하세요."
    elif not errors and not legacy and all(direct.values()):
        errors["replicate"] = "두 SQL 모두 조건을 직접 세고 있습니다. 함수만 바꾸지 말고 GROUP BY로 묶은 건수에서 계산하세요."
    if not errors and matrix and audits["experiment"] != audits["replicate"]:
        errors["experiment"] = errors["replicate"] = "혼동행렬 또는 제외·결측·무효 건수가 다릅니다. 집단 순서와 분류 기준을 확인하세요."
    if not errors:
        for key in keys:
            a, b = results["experiment"][key], results["replicate"][key]
            if not (a == b if type(a) is type(b) is int else math.isclose(a, b, **TOLERANCE)):
                errors["experiment"] = errors["replicate"] = f"{key} 불일치. 집계 대상·결측 처리와 계산을 재검토하세요."
                break
    result = {"passed": not errors, "code_sha256": hashes, "values": results, "errors": errors}
    if matrix:
        result["counts"] = audits
    return result

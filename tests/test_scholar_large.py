"""Large public CSV acquisition, whole-input SQL and independent offline verification."""

import hashlib
import io
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _scholar_large as large
import _scholar_public as public


class Response(io.BytesIO):
    status = 200

    def __init__(self, body):
        super().__init__(body)
        self.headers = {"Content-Length": str(len(body))}
        self.blocks = 0

    def read(self, size=-1):
        assert 0 < size <= 1024 * 1024
        self.blocks += 1
        return super().read(size)


def install(monkeypatch, body, count, *, license_ok=True):
    page = public.UCI + "/dataset/21/observations"
    raw = public.UCI + "/static/public/21/data.csv"
    meta = {"repository_url": page, "data_url": raw, "uci_id": 21, "num_instances": count,
            "name": "Measurements", "dataset_doi": "10.1234/test",
            "missing_values_symbol": "MISSING", "variables": []}
    response = Response(body)
    opened = []

    def catalog(url, params):
        if url.endswith("/list"):
            return {"data": [{"name": "Measurements", "id": 21}]}
        if url == public.UCI + "/api/dataset":
            return {"data": meta}
        return {"hits": {"hits": []}}

    def get(url):
        assert url == page
        return b'This dataset is licensed under a <a href="https://creativecommons.org/licenses/by/4.0/">' if license_ok else b""

    class Opener:
        def open(self, req, timeout):
            assert req.full_url == raw
            opened.append(raw)
            return response

    monkeypatch.setattr(public, "read_json", catalog)
    monkeypatch.setattr(public, "get", get)
    monkeypatch.setattr(large, "build_opener", lambda handler: Opener())
    return response, opened


def evaluate(tmp_path, table, sql, other, *keys):
    plan = {"kind": "dataset", "metrics": [{"key": k} for k in keys]}
    return large.compare(plan, [], {"code": sql}, {"code": other}, table, tmp_path)


def test_wide_complete_download_and_repeatable_sql(tmp_path, monkeypatch):
    count = 12_345
    header = ['"a""b"', "code", "class", "description"] + [f"col{i}" for i in range(51)]
    body = (",".join(header) + "\r\n" + "".join(
        f"{i},001,{'MISSING' if i % 7 == 0 else 'Y'},\"{'a'*72},b\"" + ",0" * 51 + "\r\n"
        for i in range(1, count + 1))).encode()
    response, calls = install(monkeypatch, body, count)
    table = large.search(["Measurements"], tmp_path)
    raw = tmp_path / "scholar" / "dataset.csv"
    assert len(body) == table["byte_count"] > 2_000_000
    assert len(calls) == 1 and response.blocks > 2
    assert table["row_count"] == count and len(table["columns"]) == 55
    assert len(table["rows"]) == 5 and table["rows"][0]["code"] == "001"
    assert table["missing_values"]["class"] == count // 7
    ctx = large.context(table)
    assert len(ctx["sample_rows"]) == 3 and "rows" not in ctx and "metadata_sha256" not in ctx
    assert table["download_sha256"] == hashlib.sha256(body).hexdigest()
    with pytest.raises(ValueError, match="dataset.csv"):
        large.search(["Measurements"], tmp_path)
    assert len(calls) == 1
    monkeypatch.setattr(large, "build_opener", lambda *a: pytest.fail("offline verification tried to download"))
    first = 'SELECT count(*) n, avg("a""b") x, count(class) valid FROM observations'
    second = ('WITH t AS (SELECT sum(1) k, sum("a""b") s, sum(class IS NOT NULL) v FROM observations '
              'GROUP BY class) SELECT sum(k) n, 1.0 * sum(s) / sum(k) x, sum(v) valid FROM t')
    r = evaluate(tmp_path, table, first, second, "n", "x", "valid")
    assert r["passed"] and r["values"]["experiment"] == r["values"]["replicate"]
    assert r["values"]["experiment"] == {"n": count, "x": 6173., "valid": count - count // 7}
    assert [p.name for p in raw.parent.iterdir()] == ["dataset.csv"]
    with raw.open("r+b") as stream:
        stream.seek(-3, 2)
        stream.write(b"9")
    with pytest.raises(ValueError, match="dataset.csv"):
        large.validate(table, tmp_path, verify=True)
    with pytest.raises(ValueError, match="dataset.csv"):
        evaluate(tmp_path, table, first, second, "n", "x", "valid")


def test_fit_off_site_then_evaluate_entire_holdout(tmp_path, monkeypatch):
    body = b"h,cls,holdout\n" + b"".join(f"{i},{(i % 3)+1},{int(i % 5 == 0)}\n".encode() for i in range(1, 12011))
    install(monkeypatch, body, 12010)
    table = large.search(["Measurements"], tmp_path)
    first = """WITH model AS (
        SELECT (avg(CASE WHEN cls=1 THEN h END) + avg(CASE WHEN cls=2 THEN h END))/2.0 AS boundary
        FROM observations WHERE holdout=0 AND cls IN (1,2))
        SELECT count(*) AS n, avg((h>=(SELECT boundary FROM model))=(cls=1)) AS accuracy
        FROM observations WHERE holdout=1 AND cls IN (1,2)"""
    other = """WITH means AS (SELECT cls, total(h)/count(*) AS m FROM observations
                              WHERE holdout=0 AND cls IN (1,2) GROUP BY cls),
                  test AS (SELECT cls, sum(CASE WHEN h>=(SELECT avg(m) FROM means) THEN 1 ELSE 0 END) pos,
                           count(*) k FROM observations WHERE holdout=1 AND cls IN (1,2) GROUP BY cls)
             SELECT sum(k) n, 1.0*sum(CASE WHEN cls=1 THEN pos ELSE k-pos END)/sum(k) accuracy FROM test"""
    result = evaluate(tmp_path, table, first, other, "n", "accuracy")
    data = [i for i in range(1, 12011) if i % 3 != 2]
    groups = [[i for i in data if i % 3 == k and i % 5] for k in (0, 1)]
    midpoint = sum(sum(g)/len(g) for g in groups)/2
    test = [i for i in data if i % 5 == 0]
    score = sum((i >= midpoint) == (i % 3 == 0) for i in test)/len(test)
    assert result["passed"] and result["values"]["experiment"] == {"n": len(test), "accuracy": score}


def test_download_rejects_incomplete_unlicensed_and_oversize(tmp_path, monkeypatch):
    body = b"a,b\n1,2\n"
    for mode in ("incomplete", "partial", "license", "count", "limit"):
        response, calls = install(monkeypatch, body, 2 if mode == "count" else 1, license_ok=mode != "license")
        if mode == "incomplete":
            response.headers["Content-Length"] = "321"
        if mode == "partial":
            response.status = 206
        if mode == "limit":
            response.headers["Content-Length"] = str(large._MAX_BYTES + 1)
        with pytest.raises(ValueError):
            large.search(["Measurements"], tmp_path)
        assert bool(calls) == (mode != "license")
        assert not list((tmp_path / "scholar").glob("*"))


def test_zenodo_identity_and_checksum(tmp_path, monkeypatch):
    raw = b"x,group\n1,g\n2,h\n3,h\n4,g\n"
    file = {"size": len(raw), "key": "test 1.csv", "checksum": "md5:wrong"}
    record = {"id": 42, "files": [file], "doi": "10.5281/zenodo.42",
              "metadata": {"title": "Measurements", "resource_type": {"type": "dataset"},
                           "access_right": "open", "license": {"id": "cc-zero"}}}
    monkeypatch.setattr(public, "read_json", lambda url, params: {"data": []} if url.startswith(public.UCI)
                        else {"hits": {"hits": [record]}})

    class Zenodo:
        def open(self, req, timeout):
            assert req.full_url == "https://zenodo.org/api/records/42/files/test%201.csv/content"
            return Response(raw)

    monkeypatch.setattr(large, "build_opener", lambda handler: Zenodo())
    with pytest.raises(ValueError, match="체크섬"):
        large.search(["Measurements"], tmp_path)
    file["checksum"] = "md5:" + hashlib.md5(raw, usedforsecurity=False).hexdigest()
    table = large.search(["Measurements"], tmp_path)
    assert table["license"] == "CC0 1.0" and table["row_count"] == 4
    large.validate(table, tmp_path, verify=True)


@pytest.mark.parametrize("body", [
    b"foo,FOO\n1,2\n", b"1,2\n3,4\n", b"x,y\n1\n", b"x\n\n", b"x\n1e999", b"a\nnul\x00",
    b'a\n"unclosed\n', b'a\n' + b'x' * 4100, b'a\n\xff',
])
def test_bad_large_csv_leaves_no_result(tmp_path, monkeypatch, body):
    install(monkeypatch, body, 1)
    with pytest.raises(ValueError):
        large.search(["Measurements"], tmp_path)
    assert not list((tmp_path / "scholar").glob("*"))


def test_only_read_only_aggregates_with_distinct_calculations(tmp_path, monkeypatch):
    body = b'v,label\n1,"a,b"\n-2,"a\nb"\n4,ok\n8,off\n'
    install(monkeypatch, body, 4)
    table = large.search(["Measurements"], tmp_path)
    assert table["rows"][1]["label"] == "a\nb"
    first = "SELECT sum(v) x FROM observations"
    for bad in ("DELETE FROM observations", "SELECT 11 x", "SELECT 11 x FROM observations LIMIT 1",
                "SELECT v x FROM observations", "SELECT sum(v) x FROM observations; DELETE FROM observations",
                "SELECT random() x FROM observations", "SELECT count(*) x FROM sqlite_schema",
                "SELECT sum(v) x FROM observations WHERE v=119", "SELECT avg(v) wrong FROM observations",
                "SELECT avg(v) x FROM observations", " SELECT SUM(v) AS x FROM observations -- identical",
                "SELECT load_extension('no') x", "PRAGMA query_only=OFF", "ATTACH DATABASE '' AS x"):
        r = evaluate(tmp_path, table, first, bad, "x")
        assert not r["passed"] and "replicate" in r["errors"], bad
    assert (tmp_path / "scholar" / "dataset.csv").read_bytes() == body
    for field, value in (("rows", []), ("byte_count", 1), ("column_types", {"v": "INTEGER"})):
        with pytest.raises(ValueError):
            large.validate({**table, field: value}, tmp_path)

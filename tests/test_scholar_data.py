"""Open datasets are selected from a live-shaped catalog; no user paths or code."""

import copy
import hashlib
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _scholar_data as data
import _scholar_public as public


def uci_fixture(monkeypatch):
    url = public.UCI + "/dataset/5/example"
    csv_url = public.UCI + "/static/public/5/data.csv"
    record = {"uci_id": 5, "name": "Example measurements", "repository_url": url,
              "data_url": csv_url, "dataset_doi": "10.1234/e.05", "num_instances": 4,
              "variables": [{"name": "value", "type": "Continuous", "units": "m"}],
              "creators": ["Research Group"], "abstract": "Observations."}
    allowed = b'This dataset is licensed under a <a href="https://creativecommons.org/licenses/by/4.0/legalcode">'
    files = {url: allowed, csv_url: b'id,value,type\n001,1.20,"x,y"\n002,,z\n003,2e1,y\n004,-3,x\n'}
    catalog = [{"id": 33, "name": "Unrelated"}, {"id": 5, "name": record["name"]}]
    seen = []

    def get(url, **kwargs):
        seen.append(url)
        return files[url]

    def read(url, params):
        if url.endswith("/list"):
            return {"data": catalog}
        assert params == {"id": 5}
        return {"data": record}

    monkeypatch.setattr(public, "read_json", read)
    monkeypatch.setattr(public, "get", get)
    return record, files, seen


def test_uci_download_only_matched_open_csv_and_share_limited_sample(monkeypatch):
    meta, files, seen = uci_fixture(monkeypatch)
    result = data.search(["UCI Example measurements dataset"])
    assert seen == [meta["repository_url"], meta["data_url"]]
    assert result["rows"][0] == {"id": "001", "value": 1.2, "type": "x,y"}
    assert result["rows"][1]["value"] is None and result["rows"][2]["value"] == 20
    assert result["missing_values"] == {"id": 0, "value": 1, "type": 0}
    assert result["download_sha256"] == hashlib.sha256(files[meta["data_url"]]).hexdigest()
    assert result["sha256"] == public.digest(result["rows"])
    assert result["variables"][0]["units"] == "m"
    model = data.context(result)
    assert "rows" not in model and len(model["sample_rows"]) == 3
    monkeypatch.setattr(public, "get", lambda *a, **kw: pytest.fail("replay used network"))
    data.validate(result)
    for field, value in (("license", "unknown"), ("row_count", 10), ("download_url", "file:///tmp/x"),
                         ("title", "Different data"), ("rows", result["rows"][1:])):
        with pytest.raises(ValueError):
            data.validate({**result, field: value})


def test_no_redirect_from_metadata_no_unlicensed_or_partial_data(monkeypatch):
    meta, files, seen = uci_fixture(monkeypatch)
    original = meta.copy()
    entry = {"id": 5, "name": meta["name"]}
    for key in ("repository_url", "data_url"):
        meta[key] = "https://example.com/unsafe"
        with pytest.raises(ValueError):
            data._uci("Example", entry)
        meta.update(original)
    assert not seen
    meta["num_instances"] = 5
    with pytest.raises(ValueError):
        data._uci("Example", entry)
    files[meta["repository_url"]] = b"no license"
    seen.clear()
    with pytest.raises(ValueError):
        data._uci("Example", entry)
    assert seen == [meta["repository_url"]]


def test_zenodo_canonical_endpoint_license_and_checksum(monkeypatch):
    csv = b"sample,units\nfirst,4\nlast,8\n"
    hit = {"id": 37, "doi": "10.5281/zenodo.37",
           "metadata": {"title": "Glacier runoff", "resource_type": {"type": "dataset"},
                        "access_right": "open", "license": {"id": "cc-zero"}},
           "files": [{"key": "Full table.csv", "size": len(csv), "links": {"self": "http://localhost/"},
                      "checksum": "md5:" + hashlib.md5(csv, usedforsecurity=False).hexdigest()}]}

    def read(url, params):
        return {"data": []} if url.startswith(public.UCI) else {"hits": {"hits": [hit]}}

    def get(url, **kwargs):
        assert url == "https://zenodo.org/api/records/37/files/Full%20table.csv/content"
        return csv

    monkeypatch.setattr(public, "read_json", read)
    monkeypatch.setattr(public, "get", get)
    recorded = data.search(["Glacier runoff"])
    assert recorded["license"] == "CC0 1.0" and recorded["rows"][1]["units"] == 8
    for key, value in (("key", "../bad.csv"), ("checksum", "md5:" + "0" * 32), ("size", len(csv) + 1)):
        bad = copy.deepcopy(hit)
        bad["files"][0][key] = value
        with pytest.raises(ValueError):
            data._zenodo("glacier", bad)
    hit["metadata"]["access_right"] = "restricted"
    with pytest.raises(ValueError):
        data.search(["Glacier runoff"])


@pytest.mark.parametrize("body", [b"a,a\n1,2", b"1,2\n3,4", b"col\n", b"units,value\n4\n",
                                  b"id\nno\x00", b"v\n1e999", b"id\n" + b"1\n" * 5001])
def test_reject_incomplete_or_nonfinite_csv(body):
    with pytest.raises(ValueError):
        data._parse(body, [], "")

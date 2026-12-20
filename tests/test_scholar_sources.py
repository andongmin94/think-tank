"""Source provenance, deduplication and search limits with recorded-format fixtures."""

import copy
from pathlib import Path
import sys
from urllib.parse import parse_qs, urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _scholar_sources as sources


def openalex(uid=1):
    return {"id": f"https://openalex.org/W{uid}", "doi": f"https://doi.org/10.1234/ABC{uid}",
            "title": f"Café study {uid}", "publication_year": 2023,
            "authorships": [{"author": {"display_name": "A. Author"}}],
            "abstract_inverted_index": {"one": [0, 2], "two": [1]},
            "primary_location": {"source": {"display_name": "Open Journal"}}}


def crossref():
    return {"title": ["Example &amp; <i>Controls</i>"], "DOI": "10.1234/b.81(7)",
            "published": {"date-parts": [[2021, 12]]},
            "author": [{"given": "Jane", "family": "Doe"}], "container-title": ["Proceedings"],
            "abstract": "<jats:p>Text <i>with</i> tags.</jats:p>"}


def test_search_retains_real_fields_and_deduplicates_across_indexes(monkeypatch):
    def fetch(provider, query):
        assert query == "test query"
        if provider == "OpenAlex":
            return [openalex(), {**openalex(2), "is_retracted": True}, None]
        return [{**crossref(), "DOI": "10.1234/abc1", "abstract": None}, crossref(),
                {**crossref(), "DOI": "10.1234/x", "title": ["CAFE study 1"]},
                {**crossref(), "title": ["Retraction: Controls"]}]

    monkeypatch.setattr(sources, "_request", fetch)
    records = sources.search(["test query", "test query"])
    first, second = records
    assert first["id"] == "S1" and first["abstract"] == "one two one"
    assert first["authors"] == ["A. Author"] and first["url"] == "https://doi.org/10.1234/abc1"
    assert second["year"] == 2021 and second["authors"] == ["Jane Doe"]
    assert second["title"] == "Example & Controls" and second["abstract"] == "Text with tags."
    assert second["url"] == "https://doi.org/10.1234/b.81%287%29"
    monkeypatch.setattr(sources, "_request", lambda *_: pytest.fail("offline validation used the network"))
    sources.validate(records)
    bib = sources.bibtex(records)
    assert r"Example \& Controls" in bib and "@misc{S2," in bib and "Abstract" not in bib
    for field, replacement in [("year", 1999), ("authors", []), ("abstract", "changed"), ("id", "S29")]:
        modified = copy.deepcopy(records)
        modified[0][field] = replacement
        with pytest.raises(ValueError):
            sources.validate(modified)
    modified = copy.deepcopy(records)
    modified[0]["url"] = "file:///not-a-paper"
    modified[0]["sha256"] = sources._digest(modified[0])
    with pytest.raises(ValueError):
        sources.validate(modified)


def test_preserve_reading_scope_and_never_invent_missing_metadata(monkeypatch):
    def fetch(provider, query):
        if provider == "Crossref":
            raise TimeoutError()
        return [{"id": "https://openalex.org/W77", "title": r"Signal {title} \input{file}",
                 "abstract_inverted_index": {"missing": [2]}}]

    monkeypatch.setattr(sources, "_request", fetch)
    records = sources.search(["test"])
    entry, = records
    assert entry["doi"] == "" and entry["abstract"] == "" and entry["year"] is None
    assert entry["url"] == "https://openalex.org/W77" and entry["authors"] == []
    bib = sources.bibtex(records)
    assert r"\input" not in bib and "year =" not in bib and "author =" not in bib
    assert r"\textbackslash{}" in bib


def test_no_automatic_examples_on_failure_and_no_private_query_transmission(monkeypatch):
    sent = []

    def fetch(provider, query):
        sent.append((provider, query))
        raise OSError("secret details must not leak")

    monkeypatch.setattr(sources, "_request", fetch)
    for q in [[], ["a"], ["hello\nworld"], ["a@b"], ["https://example.org"], ["x" * 201], ["word"] * 4]:
        with pytest.raises(ValueError):
            sources.search(q)
    assert not sent
    with pytest.raises(ValueError) as error:
        sources.search(["한글 질의"])
    assert "secret" not in str(error.value) and len(sent) == 2


def test_fixed_endpoints_size_limit_and_escaped_parameters(monkeypatch):
    from io import BytesIO

    calls = []

    class Client:
        def open(self, req, timeout):
            assert timeout > 0
            calls.append(urlsplit(req.full_url))
            return BytesIO(b"0123" * 750001)

    monkeypatch.setattr(sources.urllib.request, "build_opener", lambda handler: Client())
    with pytest.raises(ValueError):
        sources.search(["a&rows=9999"])
    assert [c.hostname for c in calls] == ["api.openalex.org", "api.crossref.org"]
    assert all(c.scheme == "https" for c in calls)
    assert parse_qs(calls[1].query)["rows"] == ["8"]
    assert parse_qs(calls[0].query)["search"] == ["a&rows=9999"]
    assert sources._NoRedirect().redirect_request(None, None, 301, "", {}, "file:///") is None


def test_near_duplicate_editions_share_a_witness_but_distinct_findings_remain(monkeypatch):
    repeated = {f"token{i}": [i] for i in range(72)}
    records = [
        {**openalex(1), "title": "Two versions of one reported study", "abstract_inverted_index": repeated},
        {**openalex(2), "title": "Two verslons of one reported study", "abstract_inverted_index": repeated},
        {**openalex(3), "title": "Two versions of one reported study B"},
    ]
    monkeypatch.setattr(sources, "_request", lambda provider, _: records if provider == "OpenAlex" else [])
    assert [s["doi"] for s in sources.search(["two versions"])] == ["10.1234/abc1", "10.1234/abc3"]

"""The deep track only reads bounded responses from explicit public endpoints."""

from pathlib import Path
import sys
from urllib.error import HTTPError

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _scholar_public as public


def test_approved_destinations_and_query_encoding(monkeypatch):
    captured = []

    class Client:
        def open(self, request, timeout):
            captured.append(request.full_url)
            assert timeout == 15
            raise HTTPError(request.full_url, 302, "External redirect", {}, None)

    monkeypatch.setattr(public, "build_opener", lambda *handlers: Client())
    for url in ("http://api.openalex.org/works", "https://zenodo.org@other.example/records",
                "https://127.0.0.1/", "file://local/file", "https://archive.ics.uci.edu/../elsewhere"):
        with pytest.raises(ValueError):
            public.get(url)
    assert not captured
    with pytest.raises(ValueError, match="302"):
        public.get(public.OPENALEX + "/works", {"search": "public title & author"})
    assert captured == ["https://api.openalex.org/works?search=public+title+%26+author"]


def test_europe_search_bounds_both_wire_size_and_decompressed_size(monkeypatch):
    import gzip
    from io import BytesIO

    address = public.EUROPE + "/europepmc/webservices/rest/search"
    content = b"a" * 128
    body = gzip.compress(content)
    headers = {"Content-Encoding": "GZip"}

    class Client:
        def open(self, request, timeout):
            assert request.get_header("Accept-encoding") == "gzip"
            response = BytesIO(body)
            response.headers = headers
            return response

    monkeypatch.setattr(public, "build_opener", lambda *handlers: Client())
    assert public.get(address, limit=128) == content
    with pytest.raises(ValueError):
        public.get(address, limit=127)
    body = gzip.compress(b"ok")
    with pytest.raises(ValueError):
        public.get(address, limit=3)
    body = body[:-1]
    with pytest.raises(ValueError):
        public.get(address)
    headers.clear()
    body = content
    assert public.get(address, limit=128) == content


def test_response_size_and_public_phrases(monkeypatch):
    from io import BytesIO

    class Client:
        def open(self, *args, **kwargs):
            return BytesIO(b"12345")

    monkeypatch.setattr(public, "build_opener", lambda *handlers: Client())
    assert public.get(public.UCI + "/api", limit=5) == b"12345"
    with pytest.raises(ValueError):
        public.get(public.UCI + "/api", limit=4)
    terms = [" Bělády's  anomaly ", "Bělády's anomaly"]
    assert public.terms(terms) == ["Bělády's anomaly"]
    for value in ("name@school.test", "private/notes", "C:\\private", "www.example", "ID 12345678", "line\nbreak"):
        with pytest.raises(ValueError):
            public.terms([value])

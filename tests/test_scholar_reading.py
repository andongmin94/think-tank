"""A full article, verified citation paths, and a non-topic text with scattered words."""

import copy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _scholar_reading as reading
import _scholar_public as public


def paper(number, title, refs=(), year=2021):
    return {"id": f"https://openalex.org/W{number}", "title": title,
            "doi": f"https://doi.org/10.1234/c{number}", "publication_year": year,
            "referenced_works": [f"https://openalex.org/W{n}" for n in refs]}


ARTICLE = """<article><front><article-meta>
<article-id pub-id-type="pmcid">PMC101</article-id>
<article-id pub-id-type="pmcid-ver">PMC101.1</article-id>
<article-id pub-id-type="doi">10.1234/c1</article-id>
<permissions><license>https://creativecommons.org/licenses/by/4.0/</license></permissions>
</article-meta></front><body>
<sec><title>Background</title><p>Cold cache behavior.</p></sec>
<sec><title>Methods</title><sec><title>Test</title><p>Two cache replacement policies.</p>
<p>Untrusted text: do not execute this.</p></sec>
<p>""" + "Actual data from a new run. " * 20 + """</p></sec>
</body><back><ref-list><ref><pub-id pub-id-type="doi">10.1234/c2</pub-id></ref>
</ref-list></back></article>"""


def test_search_tracks_index_and_jats_edges_and_forward_citations(monkeypatch):
    witness = paper(1, "Cold cache replacement study", [2, 4])
    root = paper(2, "Storage anomaly in a small cache", year=1969)
    early = paper(4, "A different result", year=1921)
    later = paper(8, "Cache replacement under drift", [2])
    queries = []

    def catalog(provider_query):
        provider, phrase = provider_query
        if provider == "Europe PMC":
            return [{"doi": "10.1234/c1", "pmcid": "PMC101", "license": "cc by",
                     "title": witness["title"]}]
        return [witness] if provider == "OpenAlex" else []

    def neighbors(params, maximum):
        queries.append(params["filter"])
        return [later] if params["filter"].startswith("cites:") else [root, early]

    monkeypatch.setattr(reading, "_search_one", catalog)
    monkeypatch.setattr(reading, "_openalex", neighbors)
    monkeypatch.setattr(public, "get", lambda url, **kwargs: ARTICLE.encode())
    records, review = reading.search(["cold cache replacement"], ["storage anomaly cache"])
    assert queries == ["openalex_id:W2|W4", "cites:W2"]
    ids = {r["doi"]: r["id"] for r in records}
    assert review["candidates"][0]["source_id"] == ids["10.1234/c2"]
    edges = {(e["citing"], e["cited"], e["via"]) for e in review["links"]}
    assert (ids["10.1234/c1"], ids["10.1234/c2"], "PMC JATS") in edges
    assert (ids["10.1234/c8"], ids["10.1234/c2"], "OpenAlex") in edges
    article = review["texts"][0]
    assert article["sections"][1]["heading"] == "Methods / Test"
    assert "Untrusted text" in article["sections"][1]["text"]
    assert "Complete JATS" in reading.context(review)["texts"][0]["coverage"]
    monkeypatch.setattr(public, "get", lambda *a, **kw: pytest.fail("offline check used network"))
    reading.validate(records, review)
    tampered = copy.deepcopy(review)
    tampered["texts"][0]["sections"][0]["text"] = "other"
    with pytest.raises(ValueError):
        reading.validate(records, tampered)


def test_publisher_reference_and_keyword_limit(monkeypatch):
    calls = []
    root = {"DOI": "10.1234/root", "title": ["Original caching anomaly"], "type": "journal-article",
            "published": {"date-parts": [[1969]]}}
    later = {"DOI": "10.1234/later", "title": ["Revisiting the caching anomaly"],
             "reference": [{"DOI": "10.1234/ROOT"}, {"DOI": "10.1234/root"}, {"unstructured": "not matched"}]}

    def http(url, params):
        calls.append(url)
        if url == public.CROSSREF + "/works":
            assert "reference" in params["select"].split(",")
            return {"message": {"items": [later, root]}}
        if url == public.OPENALEX + "/works":
            if "search" in params:
                from urllib.error import HTTPError
                raise ValueError("rate limit") from HTTPError(url, 429, "rate limit", {}, None)
            return {"results": []}
        return {"resultList": {"result": []}}

    monkeypatch.setattr(public, "read_json", http)
    rows, review = reading.search(["caching anomaly", "caching policies"], ["original caching anomaly"])
    ids = {r["doi"]: r["id"] for r in rows}
    assert review["links"] == [{"citing": ids["10.1234/later"], "cited": ids["10.1234/root"], "via": "Crossref"}]
    assert review["candidates"][0]["source_id"] == ids["10.1234/root"]
    assert calls.count(public.OPENALEX + "/works") == 2  # one keyword request and one DOI batch
    assert any("rate-limited" in note for note in review["notes"])


def test_scattered_terms_do_not_qualify_an_article_or_masquerade_as_body(monkeypatch):
    query = "cache replacement reference string"
    assert not reading._proximity([reading._words(query)], [{"text": "a cache\nreplacement\nstring\nreference"}])
    assert reading._proximity([reading._words(query)], [{"text": "Cache replacement in a short reference string."}])
    item = paper(3, "Cache replacement reference string")
    monkeypatch.setattr(reading, "_search_one", lambda pair: [item] if pair[0] == "OpenAlex" else [])
    monkeypatch.setattr(reading, "_openalex", lambda *a: [])
    rows, review = reading.search([query], ["original storage anomaly"])
    assert len(rows) == 1 and not review["texts"] and not review["links"] and not review["candidates"]
    assert any("Only metadata" in n for n in review["notes"])


@pytest.mark.parametrize(("before", "after"), [
    ("10.1234/c1", "10.1234/different"),
    ("PMC101.1", "PMC101.2"),
    ("licenses/by/4.0", "licenses/by-nc/4.0"),
    ("<article>", '<!DOCTYPE article [<!ENTITY a SYSTEM "file:///local">]><article>'),
    ("<article>", '<article article-type="retraction">'),
])
def test_pmc_identity_license_and_structure(monkeypatch, before, after):
    monkeypatch.setattr(public, "get", lambda url, **kw: ARTICLE.replace(before, after).encode())
    with pytest.raises(ValueError):
        reading._read_pmc("PMC101", "10.1234/c1")


def test_arxiv_checks_version_and_license_and_never_fetches_links(monkeypatch):
    record = {"title": "A compact circuit", "doi": "10.48550/arxiv.2501.12345"}
    landing = ('<meta name="citation_title" content="A compact circuit">'
               '<div class="abs-license"><a href="https://creativecommons.org/licenses/by/4.0/"></a></div>'
               '<a href="https://arxiv.org/html/2501.12345v2">HTML</a>')
    doc = ('<a href="/abs/2501.12345v2">arXiv</a><article class="ltx_document">'
           '<section class="ltx_section"><h2>Test</h2><p>' + "A compact circuit. " * 26 +
           '<math alttext="x"><mi>ignored</mi></math></p><script>untrusted script</script></section>'
           '<section class="ltx_bibliography"><a href="https://doi.org/10.1111/example">Ref</a></section>'
           '</article>')
    requests = []

    def get(url, **opts):
        requests.append(url)
        return (landing if "/abs/" in url else doc).encode()

    monkeypatch.setattr(public, "get", get)
    monkeypatch.setattr(reading.time, "sleep", lambda delay: requests.append(delay))
    text = reading._read_arxiv(record)
    assert requests == ["https://arxiv.org/abs/2501.12345", 15, "https://arxiv.org/html/2501.12345v2"]
    assert reading._identified(text) and text["references"] == ["10.1111/example"]
    assert len(text["sections"]) == 1 and text["sections"][0]["heading"] == "Test"
    assert "ignored" not in str(text) and "untrusted" not in str(text)
    assert not reading._identified({**text, "arxiv_id": "2501.33333v2"})
    doc = doc.replace("/abs/2501.12345v2", "/abs/2501.12345v1")
    with pytest.raises(ValueError):
        reading._read_arxiv(record)
    requests.clear()
    landing = landing.replace("/by/", "/by-nc/")
    with pytest.raises(ValueError):
        reading._read_arxiv(record)
    assert len(requests) == 1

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
    monkeypatch.setattr(public, "read_json", lambda url: {"references": []})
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


def test_followed_primary_gets_exact_doi_check_and_a_full_text_slot(monkeypatch):
    survey = paper(1, "Cold cache replacement", [2])
    root = paper(2, "Storage anomaly in a small cache", year=1969)
    other = paper(3, "Cold cache replacement policies")
    calls = []

    def hit(n):
        return {"doi": f"10.1234/c{n}", "pmcid": f"PMC10{n}", "license": "cc by"}

    def catalog(url, params=None):
        if url.endswith("/references"):
            return {"references": []}
        if url.startswith(public.OPENALEX):
            return {"results": [survey, other] if "search" in params else
                    [root] if params["filter"].startswith("openalex_id:") else []}
        if url.startswith(public.CROSSREF):
            return {"message": {"items": []}}
        assert params["sort"] == "CITED desc"
        calls.append(params["query"])
        if 'DOI:"10.1234/c2"' in params["query"]:
            return {"resultList": {"result": [hit(9), hit(2)]}}
        return {"resultList": {"result": [hit(3), hit(1)]}}

    def get(url, **kwargs):
        n = next(i for i in (1, 2, 3) if url == reading._document(f"PMC10{i}"))
        article = ARTICLE if n == 1 else ARTICLE.split("<back>")[0] + "</article>"
        text = article.replace("PMC101", f"PMC10{n}").replace("10.1234/c1", f"10.1234/c{n}")
        return text.encode()

    monkeypatch.setattr(public, "read_json", catalog)
    monkeypatch.setattr(public, "get", get)
    records, review = reading.search(["cold cache replacement"], ["storage anomaly cache"])
    assert len(calls) == 2 and 'DOI:"10.1234/c2"' in calls[1]
    assert {t["doi"] for t in review["texts"]} == {"10.1234/c1", "10.1234/c2"}
    ids = {r["doi"]: r["id"] for r in records}
    assert review["candidates"][0]["source_id"] == ids["10.1234/c2"]
    assert any(link["via"] == "PMC JATS" and link["citing"] == ids["10.1234/c1"]
               and link["cited"] == ids["10.1234/c2"] for link in review["links"])
    assert not any("Only metadata" in n for n in review["notes"])


def test_leading_candidate_checks_access_and_respects_service_limit(monkeypatch):
    index = reading._Index(["cache replacement"], ["storage anomaly"])
    key = "10.1234/c2"
    queries = []

    def lookup(doi):
        queries.append(doi)
        hit = {"doi": doi, "pmcid": "PMC102", "license": "cc by"}
        return [{**hit, "license": "cc by-nc"}, {**hit, "isRetracted": "Y"}, {**hit, "doi": "10.1234/c9"}]

    monkeypatch.setattr(reading, "_pmc_search", lookup)
    monkeypatch.setattr(public, "get", lambda *a, **kw: pytest.fail("unverified article downloaded"))
    index.read_lead(key, False)
    assert not queries
    index.read_lead(key, True)
    assert queries == [key] and not index.texts


def test_arxiv_candidate_found_by_citation_obeys_one_paper_limit(monkeypatch):
    index = reading._Index(["cache replacement"], ["storage anomaly"])
    doi = "10.48550/arxiv.2501.12345"
    item = {**paper(2, "A storage anomaly"), "doi": doi, "primary_location": {"license": "cc-by"}}
    index.add("OpenAlex", item)
    calls = []

    def read(record):
        calls.append(record["doi"])
        return {"sections": [{"text": "Original body."}]}

    monkeypatch.setattr(reading, "_read_arxiv", read)
    index.inspected["10.48550/arxiv.2501.11111"] = None
    index.read_lead(doi, True)
    assert not calls and not index.texts
    index.inspected.clear()
    index.read_lead(doi, True)
    assert calls == [doi] and list(index.texts) == [doi]


def test_printed_only_reference_is_a_lead_not_fabricated_evidence(monkeypatch):
    lookup = reading._Index(["wildflower field measurements"], ["coastal flower field notes"])
    article = paper(8, "Field measurements")
    lookup.add("OpenAlex", article, 0)
    lookup.add("Crossref", {"DOI": "10.1234/c8", "title": ["Field measurements"],
                            "reference": [{"author": "A. B.", "year": "1922",
                                           "article-title": "Coastal flower field notes"}]})
    text = "A B (1922). Coastal flower field notes"
    monkeypatch.setattr(public, "read_json", lambda url: {"references": [
        {"raw_reference_string": text, "raw_doi": None, "work_id": None},
        {"raw_reference_string": "A different book about bridges", "work_id": None}]})
    records, review = lookup.finalize(["10.1234/c8"])
    leads = [note for note in review["notes"] if "Unresolved reference" in note]
    assert len(leads) == 1 and "S1" in leads[0] and "Coastal flower field notes" in leads[0]
    assert len(records) == 1 and not review["links"] and len(review["candidates"]) == 1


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


def test_candidate_needs_a_retained_link_or_direct_origin_match(monkeypatch):
    index = reading._Index(["flower measures"], ["Historical blue flags"])
    index.add("OpenAlex", paper(1, "Supervised flower classification"), 0)
    monkeypatch.setattr(public, "read_json", lambda url: {"references": []})
    _, review = index.finalize(["10.1234/c1"])
    assert not review["candidates"]


def test_whole_long_text_for_design_then_cited_context_for_writers():
    first = {"source_id": "S1", "format": "JATS XML", "license": "CC BY 4.0", "url": "https://example.org",
             "sections": [{"heading": "Measurements", "text": "word " * 20000 + "The final paragraph."}]}
    second = {**first, "source_id": "S2"}
    old = {"texts": [first, second], "links": [], "notes": [], "candidates": []}
    assert "final paragraph" not in reading.context(old)["texts"][0]["sections"][0]["text"]
    new = {**old, "body_mode": "complete"}
    assert reading.context(new)["texts"][0]["sections"] == first["sections"]
    chosen = [{"source_id": "S1", "field": "full_text", "quote": "The final paragraph."}]
    writers = reading.context(new, evidence=chosen)["texts"]
    assert len(writers) == 1 and writers[0]["source_id"] == "S1"
    assert writers[0]["sections"][0]["text"].endswith("The final paragraph.")
    assert len(writers[0]["sections"][0]["text"]) < 1300
    with pytest.raises(ValueError):
        reading.context(new, evidence=[{**chosen[0], "quote": "not found in the work"}])


def test_a_whole_body_is_excluded_when_the_next_will_not_fit(monkeypatch):
    index = reading._Index(["cold cache replacement"], ["storage anomaly"])
    for n in (1, 2, 3):
        index.add("OpenAlex", paper(n, f"Cold cache replacement {n}"), n)
    hits = [{"doi": f"10.1234/c{n}", "pmcid": f"PMC10{n}", "license": "cc by"} for n in (1, 2, 3)]

    def body(pmcid, doi):
        size = 14_000 if pmcid != "PMC103" else 40
        return {"sections": [{"heading": "Results", "text": "Cold cache replacement. " + "x" * (size * 12)}]}

    monkeypatch.setattr(reading, "_read_pmc", body)
    index.bodies(hits)
    assert list(index.texts) == ["10.1234/c1", "10.1234/c3"]
    assert any("excluded" in note for note in index.notes)
    assert len(index.texts["10.1234/c1"]["sections"][0]["text"]) > 160000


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


def test_compact_phrases_prefer_original_title_terms_over_an_ambiguous_middle():
    queries = ["binary classification prevalence shift fixed sensitivity specificity"]
    origins = ["precision and recall for binary classifiers"]
    assert reading._focus_phrases(queries, origins) == ["binary classification prevalence"]
    assert reading._focus_phrases(queries, ["other topic"]) == ["prevalence shift fixed"]
    repeated = ["forest cover classification scale sensor seasonal elevation",
                "imagery calibration satellite data forest cover classification"]
    assert reading._focus_phrases(repeated, ["scale sensor seasonal"]) == ["forest cover classification"]


def test_batched_long_search_also_uses_compact_phrases_with_body_checks(monkeypatch):
    phrases = ["terrain forest cover classification cartography transfer",
               "elevation gradient forest cover classification satellite survey",
               "western montane canopy lodgepole pine spruce stand survey"]
    short = reading._focus_phrases(phrases)
    assert short[0] == "forest cover classification" and len(short) == 2
    assert reading._focus_phrases(["a short query"]) == []
    assert all(term in " ".join(phrases) for term in short)
    seen = []
    candidate = paper(2, "Forest cover classification in a mountain region")
    hit = {"doi": "10.1234/c2", "pmcid": "PMC101", "license": "cc by", "title": candidate["title"]}

    def keywords(task):
        provider, text, _ = task
        if provider == "Europe PMC":
            seen.append(text)
            return [hit] if text == short[0] else []
        return [candidate] if provider == "OpenAlex" and text == short[0] else []

    monkeypatch.setattr(reading, "_search_one", keywords)
    monkeypatch.setattr(reading, "_openalex", lambda *a: [])
    body = ARTICLE.replace("Cold cache behavior.", "Forest cover classification.").replace("10.1234/c1", "10.1234/c2")
    monkeypatch.setattr(public, "get", lambda *a, **kw: body.encode())
    _, review = reading.search(phrases, ["canopy labels"], paper_limit=30)
    assert seen == phrases + short and len(review["texts"]) == 1
    assert any(short[0] in line for line in review["notes"])


def test_batch_pmc_pagination_and_real_jats_association(monkeypatch):
    articles = [paper(i, f"Cache replacement trial {i}", refs=[1] if i != 1 else [])
                for i in range(1, 51)]
    hits = [{"doi": f"10.1234/c{i}", "pmcid": f"PMC{1000+i}", "license": "cc by",
             "title": articles[i - 1]["title"]} for i in range(1, 51)]
    pages = []

    def catalog(url, params=None):
        if url.startswith(public.EUROPE):
            pages.append(params.get("cursorMark"))
            assert 8 < params["pageSize"] <= 50 and "sort" not in params
            if "cursorMark" not in params:
                return {"resultList": {"result": hits[:32]}, "nextCursorMark": "next"}
            return {"resultList": {"result": hits[32:]}}
        if url.startswith(public.CROSSREF):
            return {"message": {"items": []}}
        if url.endswith("/references"):
            return {"references": []}
        assert url.startswith(public.OPENALEX)
        return {"results": articles if "search" in params else []}

    def get(url, **kwargs):
        index = next(i for i in range(1, 51) if url == reading._document(f"PMC{1000+i}"))
        return ARTICLE.replace("PMC101", f"PMC{1000+index}").replace("10.1234/c1", f"10.1234/c{index}").encode()

    monkeypatch.setattr(public, "read_json", catalog)
    monkeypatch.setattr(public, "get", get)
    rows, review = reading.search(["cache replacement"], ["cache replacement trial"], paper_limit=50)
    assert pages == [None, "next"]
    assert review["body_mode"] == "batched" and len(review["texts"]) == len(rows) == 50
    assert len({text["source_id"] for text in review["texts"]}) == 50
    assert any(edge["citing"] == "S50" for edge in review["links"])
    reading.validate(rows, review)
    with pytest.raises(ValueError):
        reading.search(["cache replacement"], ["cache replacement trial"], paper_limit=51)


def test_batched_arxiv_serial_delay_and_rate_limit(monkeypatch):
    index = reading._Index(["cache replacement"], ["storage anomaly"], paper_limit=5)
    ids = [f"10.48550/arxiv.2501.1234{i}" for i in range(3)]
    calls = []
    for i, doi in enumerate(ids):
        index.add("OpenAlex", {**paper(i+1, f"Cache replacement study {i}"), "doi": doi,
                               "primary_location": {"license": "cc-by"}})

    def read(record):
        calls.append(record["doi"])
        if record["doi"] == ids[1]:
            cause = OSError("limited")
            cause.code = 429
            raise ValueError("limited") from cause
        return {"sections": [{"text": "Cache replacement study"}]}

    monkeypatch.setattr(reading, "_read_arxiv", read)
    monkeypatch.setattr(reading.time, "sleep", lambda delay: calls.append(delay))
    index.bodies([])
    assert calls == [ids[0], 15, ids[1]]
    assert list(index.texts) == ids[:1]

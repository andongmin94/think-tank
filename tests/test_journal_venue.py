"""Venue policies, journal-scoped literature and private author files without a network or account."""
from io import BytesIO
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import journal
import journal_sources
import journal_submission as submission
import journal_target as target
import journal_venue as venue
from journal_export import latex


def save(path, data):
    path.write_text(json.dumps(data), encoding="utf8")
    return path


@pytest.fixture
def catalog():
    guide = {k: "https://example.org/" + k for k in ("scope", "fees", "instructions", "ai")}
    fees = dict.fromkeys(("submission", "publication", "pages", "colour"), "free")
    ranking = dict(system="JCR", year=2024, field="Engineering", value="2.3", quartile=3, rank=6, total=10,
                   source="secondary", url="https://example.org/metrics")
    limits = dict(words=5000, abstract=200, running=60, keywords=[2, 5], graphic_words=40,
                  figure_mm=[50, 60], format="latex", orcid=False)
    row = dict(name="Example Journal", issn="1234-5679", route="subscription", checked="2025-06-14",
               basis="Example policy.", guidance=guide, fees=fees, metrics=[ranking], limits=limits,
               drafting="disclose", topics=["Sensors", "Motion"])
    return dict(venues=[row], topics=["sensors", "latency"], selected=row["issn"], query="sensor delay")


def test_compare_without_preselection_or_network(tmp_path, catalog, monkeypatch):
    monkeypatch.setattr(venue, "urlopen", lambda *_a, **_k: pytest.fail("unexpected request"))
    del catalog["query"], catalog["selected"]
    path = save(tmp_path/"venues.json", catalog)
    response = journal.execute(tmp_path, "venues", path=path)
    assert response["selected"] == "" and response["venues"][0]["matched"] == ["sensors"]
    assert response["venues"][0]["fee_status"] == "free"
    with pytest.raises(ValueError, match="ISSN"):
        journal.execute(tmp_path, "queries", path=path)
    charges = catalog["venues"][0]["fees"]
    charges["submission"] = "unknown"
    assert venue.compare(catalog)[0]["fee_status"] == "unknown"
    charges["colour"] = "paid"
    assert venue.compare(catalog)[0]["fee_status"] == "paid"
    del charges["pages"]
    with pytest.raises(ValueError, match="charges"):
        venue.compare(catalog)


def test_categories_years_and_metrics_stay_separate(catalog):
    measures = catalog["venues"][0]["metrics"]
    measures.extend([dict(measures[0], system="SJR", quartile=1, source="index"),
                     dict(measures[0], field="Devices", rank=1, quartile=1)])
    assert [v["quartile"] for v in venue.compare(catalog)[0]["metrics"]] == [3, 1, 1]
    measures[0]["quartile"] = 1
    with pytest.raises(ValueError, match="rank"):
        venue.compare(catalog)
    measures[0]["quartile"] = 3
    measures.append(dict(measures[0], field="engineering"))
    with pytest.raises(ValueError, match="category"):
        venue.compare(catalog)
    assert venue.issn("0378-5955") and venue.issn("2434-561X") and not venue.issn("1234-5670")


def test_exact_search_consent_and_pinned_results(tmp_path, catalog, monkeypatch):
    calls = []
    row = dict(DOI="10.1000/test", title=["Timing"], ISSN=[catalog["selected"]])
    response = {"message": {"items": [row, row, dict(row, DOI="10.1000/wrong", ISSN=["0378-5955"])]}}

    def search(url, timeout):
        calls.append(url)
        return BytesIO(json.dumps(response).encode())

    monkeypatch.setattr(venue, "urlopen", search)
    path = save(tmp_path/"venues.json", catalog)
    preview = journal.execute(tmp_path, "queries", path=path)
    assert not calls and "/journals/1234-5679/works?" in preview["preview"]
    other = save(tmp_path/"other.json", dict(catalog, query="another topic"))
    with pytest.raises(ValueError, match="Approve"):
        journal.execute(tmp_path, "search", path=other, consent=preview["token"])
    for _ in range(2):
        result = journal.execute(tmp_path, "search", path=path, consent=preview["token"])
        assert result["matches"] == {"10.1000/test": "Timing"}
    new = journal.execute(tmp_path, "queries", path=other)
    with pytest.raises(ValueError, match="earlier search"):
        journal.execute(tmp_path, "search", path=other, consent=new["token"])
    assert calls == [preview["preview"]]


@pytest.fixture
def example(tmp_path, catalog, monkeypatch):
    folder = tmp_path / "journal"
    folder.mkdir()
    article = dict(DOI="10.1000/test", title=["Sensor delays"], ISSN=[catalog["selected"]], volume="1", page="2-7",
                   author=[dict(family="Doe", given="A")], published={"date-parts": [[2023]]},
                   **{"container-title": ["Example Journal"]})
    save(tmp_path/"cross.json", dict(message=article))
    link = "https://example.org/10.1000/test"
    sections = dict(Methods="We examined tool latency using a timer.", Results="The maximum latency decreased.")
    save(tmp_path/"body.json", dict(doi=article["DOI"], title=article["title"][0], url=link,
                                    access="Article excerpts", sections=sections))
    item = dict(doi=article["DOI"], metadata="cross.json", sections="body.json", url=link,
                anchors=dict(Methods="examined tool latency", Results="maximum latency decreased"),
                overlap="Sensor delay.", difference="Multiple designs.", limit="No priority claim.")
    raw = json.dumps({"message": {"items": [article]}}).encode()
    monkeypatch.setattr(venue, "urlopen", lambda *a, **k: BytesIO(raw))
    policy = save(tmp_path / "venues.json", catalog)
    token = journal.execute(tmp_path, "queries", path=policy)["token"]
    journal.execute(tmp_path, "search", path=policy, consent=token)
    table = dict(title="Delay", columns=["Group", "Left", "Right"],
                 rows=[["A", "11", "23"], ["B", "3", "7"]], note="ms")
    chart = dict(table="Delay", by="Group", rows={"B": "Batch B", "A": "Batch A"},
                 fields=["Left", "Right"], labels=["First", "Last"], unit="Milliseconds", title="Delay")
    plan = dict(catalog=policy.name, papers=[item], graphic=chart, highlight="In B, {1:Left} vs {1:Right} ms.",
                keywords=["delay", "sensors"], contribution="The result.", relation="The context.",
                ai="AI helped with writing.", summary="Timing varies.")
    return folder, plan, table


def test_bound_evidence_and_table_preflight(tmp_path, example):
    folder, plan, table = example
    path = tmp_path/"target.json"

    def choose(create=True):
        return target.attach(folder, save(path, plan), {"works": []}, {}, create, [table])

    plan["highlight"] = "Measured 11 instead of {1:Right}."
    with pytest.raises(ValueError, match="placeholders"):
        choose()
    assert not (folder / "target.json").exists()
    plan["highlight"] = "In B, {1:Left} versus {1:Right}."
    selected = choose()
    assert target.linked(selected["target"], [table])[1] == "In B, 3 versus 7."
    assert choose(False) == selected
    private = selected["works"][0]
    public = journal_sources.public(private)
    assert "pages" not in public and len(public["excerpts"]) == 2
    assert str(tmp_path) not in json.dumps(public)
    plan["papers"][0]["difference"] = "Changed after the assessment."
    with pytest.raises(ValueError, match="changed"):
        choose(False)


def test_wrong_journal_duplicate_study_and_contact_in_excerpt(tmp_path, example):
    folder, plan, table = example
    item = plan["papers"][0]

    def configure():
        return target.configure(folder.parent, save(tmp_path / "target.json", plan), {"works": []})

    plan["papers"].append(item)
    with pytest.raises(ValueError, match="twice"):
        configure()
    plan["papers"].pop()
    source = tmp_path/"body.json"
    data = json.loads(source.read_text(encoding="utf8"))
    data["sections"]["Methods"] += " Contact person@example.org"
    save(source, data)
    with pytest.raises(ValueError, match="contacts"):
        configure()
    meta = tmp_path/"cross.json"
    data = json.loads(meta.read_text(encoding="utf8"))
    data["message"]["ISSN"] = ["0378-5955"]
    save(meta, data)
    with pytest.raises(ValueError, match="DOI"):
        configure()
    with pytest.raises(ValueError, match="directory"):
        target.neighbor(tmp_path/"plan.json", "../private.json")


def test_draft_has_a_separate_author_gate(tmp_path, example):
    folder, plan, table = example
    selected = target.configure(folder.parent, save(tmp_path/"target.json", plan), {"works": []})
    blocks = [("title", "Timing"), ("short", "Delay"), ("section", "Abstract"), ("p", "Results."),
              ("table", table), ("section", "References"), ("reference", "Source."),
              ("section", "Supporting information"), ("p", "Tables.")]
    state = dict(target=target.summary(selected, blocks), article_hash="a"*64, accepted_as_written=True)
    form = submission.form(state, False)
    form["authors"][0].update(name="Example Author", affiliations=["Example Lab"],
                              email="example@example.org", corresponding=True)
    draft = submission.prepare(state, blocks, False, form, draft=True)
    assert "example@example.org" in draft["paper"] and "example@example.org" in draft["cover"]
    assert "Example Author*" in draft["graphical"] and "example@example.org" not in draft["graphical"]
    assert "Example Author" not in latex(blocks, target=state["target"])
    assert draft["paper"].index("Supporting information") < draft["paper"].index("References}")
    assert blocks[-1] == ("p", "Tables.")
    with pytest.raises(ValueError, match="private confirmation"):
        submission.prepare(state, blocks, False, form, draft=False)
    form["confirmed"] = dict.fromkeys(form["confirmed"], True)
    for field in ("author_verification", "code_availability", "contributions", "funding", "interests"):
        form[field] = "Verified for this test."
    final = submission.prepare(state, blocks, False, form, draft=False)
    assert not final["pending"] and "AUTHOR DRAFT" not in final["cover"]
    state["target"]["fee_status"] = "unknown"
    with pytest.raises(ValueError, match="private confirmation"):
        submission.prepare(state, blocks, False, form, draft=False)
    form["fees_checked"] = "Editor confirmed the fee."
    state["target"]["violations"].append("abstract")
    with pytest.raises(ValueError, match="private confirmation"):
        submission.prepare(state, blocks, False, form, draft=False)

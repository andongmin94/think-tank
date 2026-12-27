"""Post-design literature and destination rules. Never change the registered comparisons."""

from pathlib import Path
import re

from _publication_files import digest_file, ensure_unlinked
from autoresearch import digest
from events import read
from journal_analysis import signed
from journal_values import require
from journal_venue import compare, line, link, request
from study_replication import checked


def neighbor(plan, filename):
    require(line(filename) and not Path(filename).anchor and ".." not in Path(filename).parts
            and (plan.parent / filename).resolve().is_relative_to(plan.parent.resolve()),
            "Select a file in the plan directory")
    file = plan.parent / filename
    ensure_unlinked(file)
    return file


def selected_paper(plan, entry, search, venue, key):
    meta = neighbor(plan, entry["metadata"])
    raw = read(meta)["message"]
    doi = raw["DOI"].lower()
    title = raw["title"][0]
    require(doi == entry["doi"].lower() and search["works"].get(doi) == title
            and venue["issn"] in raw["ISSN"], "Match the DOI, title and journal to the recorded search")
    authors = []
    for person in raw["author"]:
        if person.get("family"):
            initials = "".join(t[0] for t in person.get("given", "").split())
            authors.append((person["family"] + " " + initials).strip())
        else:
            authors.append(person["name"])
    publication = dict(doi=doi, authors=", ".join(authors), journal=raw["container-title"][0],
                       volume=raw.get("volume", ""), issue=raw.get("issue", ""),
                       pages=raw.get("page") or raw.get("article-number"))
    require(all(line(publication[k], 1500) for k in ("authors", "journal", "volume", "pages")) and
            link(entry["url"]) and line(entry["overlap"]) and line(entry["difference"]) and
            line(entry["limit"]), "Give the published source and a bounded comparison")
    evidence = neighbor(plan, entry["sections"])
    sections = read(evidence)
    require(doi == sections["doi"].lower() and sections["url"] == entry["url"]
            and title == sections["title"] and line(sections["access"]),
            "Check the source of the article passages")
    anchors = entry["anchors"]
    require(isinstance(anchors, dict) and 2 <= len(anchors) <= 6, "Locate at least two different body sections")
    excerpts = []
    for name, anchor in anchors.items():
        text = sections["sections"][name]
        require(line(name, 160) and name.lower() not in {"abstract", "references"} and line(anchor, 160)
                and len(anchor.split()) >= 3 and len(anchor) >= 12 and text.count(anchor) == 1
                and not re.search(r"@|://|[\\/]", anchor), "Select a unique, short body passage")
        require(line(text, 650) and not re.search(r"@|://|[A-Za-z]:[\\/]", text),
                "Use short public passages without contacts or filenames")
        excerpts.append(dict(section=name, text=text, anchor=anchor))
    require(len(set(anchors.values())) == len(excerpts), "Duplicate comparison anchor")
    doc = dict(version=sections["access"], url=entry["url"], sha256=digest_file(evidence),
               metadata_sha256=digest_file(meta), sections=excerpts)
    work = dict(id=key, title=title, authors=publication["authors"], year=raw["published"]["date-parts"][0][0],
                venue=publication["journal"], doi=doi, publication=publication, document=doc)
    return work, dict(doi=doi, sections=list(anchors), **{k: entry[k] for k in ("overlap", "difference", "limit")})


def configure(project, path, book):
    ensure_unlinked(path)
    plan = read(path)
    catalog = read(neighbor(path, plan["catalog"]))
    options = compare(catalog)
    url = request(catalog)
    venue = next(row for row in options if row["issn"] == catalog["selected"])
    require(venue["drafting"] != "prohibited", "This destination disallows AI-assisted drafting")
    profile = next(row for row in catalog["venues"] if row["issn"] == catalog["selected"])
    limits = profile["limits"]
    require(limits["format"] == "latex" and type(limits["orcid"]) is bool and all(
        type(limits[k]) is int and limits[k] > 0 for k in ("words", "abstract", "running", "graphic_words")),
        "Select an explicit LaTeX-compatible author profile")
    index = project / "venue-search.json"
    ensure_unlinked(index)
    search = checked(index)
    require(search["url"] == url, "Use the selected journal and the approved query")
    require(1 <= len(plan["papers"]) <= 12, "Select studies from the journal")
    works = list(book["works"])
    comparisons = []
    for entry in plan["papers"]:
        item, comparison = selected_paper(path, entry, search, venue, "R" + str(len(works) + 1))
        require(not any((old["doi"] or "").casefold() == item["doi"] or old["id"] == item["id"]
                        for old in works), "Do not count a study twice")
        works.append(item)
        comparisons.append(comparison)
    keys = plan["keywords"]
    low, high = limits["keywords"]
    require(isinstance(keys, list) and low <= len(keys) <= high and all(line(s, 64) for s in keys)
            and len(set(k.lower() for k in keys)) == len(keys), "Check journal keyword limits")
    require(all(line(plan[k], 1300) for k in ("contribution", "relation", "ai")),
            "Provide the contribution, prior work and actual AI use")
    require(line(plan["summary"]) and len(plan["summary"].split()) <= limits["graphic_words"],
            "Graphical abstract text exceeds the journal limit")
    evidence = dict(journal=venue["name"], issn=venue["issn"], query=catalog["query"],
                    url=search["url"], records=len(search["works"]), retrieved=search["received"],
                    search_sha256=search["response"], comparisons=comparisons)
    target = dict(venue=venue, limits=limits, evidence=evidence, highlight=plan.get("highlight"),
                  **{k: plan[k] for k in ("keywords", "graphic", "summary", "contribution", "relation", "ai")})
    return dict(book, works=works, target=target)


def attach(folder, path, book, narrative, create, tables):
    marker = folder / "target.json"
    ensure_unlinked(marker)
    if create:
        require(not any((folder / name).exists() for name in
                        ("review.request.json", "correction.json", "bundle.json", "target.json")),
                "Select a journal before final corrections and assessment")
        require(path.is_absolute(), "Use the full path to the local target plan")
    else:
        path = Path(checked(marker)["plan"])
    new = configure(folder.parent, path, book)
    stamp = dict(plan=str(path), before=digest(narrative), selection=digest(new))
    if create:
        # An invalid cell or an unreadable chart must not lock the study to a broken profile.
        from journal_figures import graphical_abstract
        from journal_round import project_packages
        figure, _ = linked(new["target"], tables)
        project_packages()
        graphical_abstract(figure, new["target"]["limits"]["figure_mm"])
        signed(marker, **stamp)
    saved = checked(marker)
    require(all(saved[k] == v for k, v in stamp.items()), "Journal selection, evidence or base text changed")
    return new


def linked(target, tables):
    """Use the same row selections for the numerical abstract and graphical abstract."""
    spec = target["graphic"]
    choices = [t for t in tables if t["title"] == spec["table"]]
    require(len(choices) == 1, "Select exactly one named measurement table")
    table = choices[0]
    fields = spec["fields"]
    require(len(set(fields)) == len(fields) and 2 <= len(fields) <= 4
            and all(s in table["columns"] for s in [*fields, spec["by"]])
            and len(spec["labels"]) == (3 if len(fields) == 4 else len(fields))
            and all(line(s, 38) for s in spec["labels"]) and line(spec["title"], 55)
            and line(spec["unit"], 52), "Choose two or three measures, optionally with a range as the last")
    groups = spec["rows"]
    require(1 <= len(groups) <= 3 and all(line(k, 50) and line(v, 30) for k,v in groups.items()),
            "Select up to three labelled rows")
    rows = []
    for group in groups:
        match = [dict(zip(table["columns"], row, strict=True)) for row in table["rows"]
                 if row[table["columns"].index(spec["by"])] == group]
        require(len(match) == 1, "Table row key must be unique")
        row = match[0]
        require(all(re.fullmatch(r"\d+(?:\.\d+)?", row[c]) for c in fields)
                and (len(fields) != 4 or float(row[fields[2]]) <= float(row[fields[3]])),
                "Use non-negative values and ordered range endpoints")
        rows.append(row)
    highlight = target.get("highlight")
    if highlight is not None:
        require(line(highlight, 1100), "Provide a one-paragraph table reading")
        def expand(m):
            i, field = int(m[1]), m[2]
            require(1 <= i <= len(rows) and field in table["columns"], "Unknown abstract cell")
            return rows[i-1][field]
        content, n = re.subn(r"\{(\d+):([^{}]+)\}", expand, highlight)
        require(n and not re.search(r"[{}]|\d", re.sub(r"\{\d+:[^{}]+\}", "", highlight)),
                "Use table placeholders for all numerical abstract results")
        highlight = content
    return dict(spec, values=rows), highlight


def summary(book, blocks):
    info = book["target"]
    profile = info["venue"]
    limits = info["limits"]
    title, running = blocks[0][1], blocks[1][1]
    n = blocks.index(("section", "References"))
    # Include all table cell text in this conservative upper estimate.
    words = sum(len(v.split()) if isinstance(v, str) else
                sum(len(x.split()) for row in v["rows"] for x in row) + sum(len(c.split()) for c in v["columns"])
                for kind, v in blocks[:n] if kind != "figure")
    abstract = blocks[blocks.index(("section", "Abstract")) + 1][1]
    checks = dict(words=words, abstract=len(abstract.split()), running=len(running))
    violations = [key for key, val in checks.items() if val > limits[key]]
    figure, _ = linked(info, [v for k, v in blocks if k == "table"])
    return dict(profile, title=title, limits=limits, checks=checks, violations=violations, keywords=info["keywords"], figure=figure,
                evidence=info["evidence"], summary=info["summary"], ai=info["ai"],
                contribution=info["contribution"], relation=info["relation"])

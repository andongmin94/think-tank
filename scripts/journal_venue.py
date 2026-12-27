"""Match a study to documented journal policies, then search the selected ISSN only."""

from datetime import date, datetime, timezone
import hashlib
import json
import re
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen

from _publication_files import ensure_unlinked
from autoresearch import digest
from events import read
from journal_analysis import signed
from journal_values import require
from study_replication import checked


def line(s, limit=440):
    return isinstance(s, str) and 0 < len(s.strip()) <= limit and s.isprintable()


def link(s):
    if not line(s, 600):
        return False
    url = urlsplit(s)
    return url.scheme == "https" and url.hostname and not url.username and " " not in s


def issn(s):
    if not re.fullmatch(r"\d{4}-\d{3}[\dX]", s):
        return False
    return sum(i * int(d) if d != "X" else i * 10
               for i, d in enumerate(reversed(s.replace("-", "")), 1)) % 11 == 0


def metrics(items):
    seen = set()
    for item in items:
        kind, year, field = item["system"], item["year"], item["field"]
        key = (kind, year, field.casefold())
        require(kind in ("JCR", "SJR", "CiteScore") and type(year) is int and 1900 <= year <= date.today().year
                and line(field) and link(item["url"]) and key not in seen
                and item["source"] in ("publisher", "index", "secondary"), "Specify metric, category, year and source")
        seen.add(key)
        rank, total = item.get("rank"), item.get("total")
        q, value = item.get("quartile"), item.get("value")
        require((q is None or type(q) is int and 1 <= q <= 4) and
                (value is None or re.fullmatch(r"\d+(?:\.\d+)?", value)), "Invalid metric or quartile")
        if rank is not None or total is not None:
            require(type(rank) is int and type(total) is int and 1 <= rank <= total, "Invalid category rank")
            if kind == "JCR" and q is not None:
                require(q == (4 * rank + total - 1) // total, "JIF rank disagrees with the reported quartile")
    return items


def compare(config):
    tags = config["topics"]
    require(isinstance(tags, list) and tags and all(line(t, 70) for t in tags), "Specify the study topics")
    topics = {t.casefold() for t in tags}
    results = []
    for profile in config["venues"]:
        name, code = profile["name"], profile["issn"]
        require(line(name, 180) and issn(code) and code not in {row["issn"] for row in results},
                "Check the journal name and unique ISSN")
        sources = profile["guidance"]
        require({"scope", "fees", "instructions", "ai"} <= sources.keys() and all(map(link, sources.values())),
                "Link to scope, fees, instructions and AI policy")
        require(date.fromisoformat(profile["checked"]) <= date.today(), "Future policy check")
        costs = profile["fees"]
        require(set(costs) == {"submission", "publication", "pages", "colour"}
                and all(v in ("free", "paid", "unknown") for v in costs.values()), "Separate all required charges")
        route = profile["route"]
        require(route in ("subscription", "open") and line(profile["basis"], 850), "Document the publication route")
        free = "paid" if "paid" in costs.values() else "unknown" if "unknown" in costs.values() else "free"
        ai = profile["drafting"]
        require(ai in ("disclose", "permission", "prohibited", "unknown"), "Specify AI writing conditions")
        require(isinstance(profile["topics"], list) and all(line(t, 70) for t in profile["topics"]), "Check scope")
        matched = sorted(topics.intersection(t.casefold() for t in profile["topics"]))
        results.append(dict(name=name, issn=code, matched=matched, route=route, costs=costs, fee_status=free,
                            drafting=ai, metrics=metrics(profile["metrics"]), checked=profile["checked"],
                            guidance=sources, basis=profile["basis"]))
    require(results and (not config.get("selected") or config["selected"] in {row["issn"] for row in results}),
            "Select a journal from the comparison")
    return sorted(results, key=lambda r: (r["drafting"] == "prohibited", r["fee_status"] == "paid",
                                           -len(r["matched"]), r["fee_status"] != "free", r["name"]))


def request(config):
    query = config.get("query", "")
    require(issn(config.get("selected", "")) and re.fullmatch(r"[A-Za-z][A-Za-z0-9 -]{4,149}", query),
            "Use only short public title terms and an ISSN")
    params = {"query.title": query, "rows": 25, "select": "title,author,DOI,published,URL,container-title,ISSN"}
    return "https://api.crossref.org/journals/" + config["selected"] + "/works?" + urlencode(params, safe=",")


def records(raw, code):
    result = {}
    for row in raw["message"]["items"]:
        doi = row.get("DOI", "").lower()
        if (code in row.get("ISSN", []) and re.fullmatch(r"10\.\d{4,9}/[-._();/:a-z0-9]+", doi)
                and row.get("title") and line(row["title"][0], 700)):
            result.setdefault(doi, row["title"][0])
    return result


def find(project, step, path, consent):
    ensure_unlinked(path)
    config = read(path)
    rows = compare(config)
    result = dict(kind="venues", venues=rows, selected=config.get("selected", ""), article="", requests=0,
                  errors=[], notes=[], author_checks=[], accepted_as_written=False, corrections_verified=False,
                  references=0, records=0, next_stage=None)
    if step == "venues":
        return result
    url = request(config)
    if step == "queries":
        return dict(result, next_stage="search", preview=url, token=digest(url))
    file = project / "venue-search.json"
    ensure_unlinked(file)
    require(step == "search" and consent == digest(url), "Approve the exact public Crossref URL first")
    if not file.exists():
        with urlopen(url, timeout=35) as response:
            body = response.read(2_000_001)
        require(len(body) <= 2_000_000, "Oversized Crossref result")
        works = records(json.loads(body), config["selected"])
        require(works, "No matching DOI in the selected journal")
        signed(file, url=url, works=works, received=datetime.now(timezone.utc).isoformat(),
               response=hashlib.sha256(body).hexdigest())
    saved = checked(file)
    require(saved["url"] == url, "Keep the earlier search intact and select a new project")
    return dict(result, records=len(saved["works"]), matches=saved["works"])

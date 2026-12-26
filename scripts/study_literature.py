"""Rank traceable public abstracts against declared concepts. A match is not proof of novelty."""
import argparse
import json
from pathlib import Path
import re

from _publication_files import ensure_unlinked
import _scholar_sources as sources
from autoresearch import digest
from study_prepare import protocol, write


def matches(text, terms):
    lower = text.casefold()
    return [term for term in terms if re.search(r"(?<!\w)" + re.escape(term.casefold()), lower)]


def candidates(plan, document):
    if document["plan"] != digest(plan):
        raise ValueError("The search belongs to a different plan")
    records = document["records"]
    sources.validate(records, limit=30)
    terms = plan["concepts"]
    ranked = []
    for item in records:
        title = matches(item["title"], terms)
        words = matches(item["title"] + " " + item["abstract"], terms)
        if not words or len(item["abstract"]) < 80:
            continue
        # Give the author actual passages, not a summary invented from a title.
        sentences = re.split(r"(?<=[.!?])\s+", item["abstract"])
        excerpt = max(sentences, key=lambda s: (len(matches(s, terms)), min(len(s), 140)))[:420]
        position = item["abstract"].index(excerpt)
        names = item["authors"][:3] + (["et al."] if len(item["authors"]) > 3 else [])
        ranked.append(dict(id=item["id"], title=item["title"], url=item["url"], year=item["year"],
                           authors=names, venue=item["venue"], abstract=item["abstract"][:2200],
                           signals=words, excerpt=excerpt, offset=position,
                           score=len(words) + 2*len(title)))
    # Reserve a slot for each requested line of work before filling by overall similarity.
    selected, covered = [], set()
    for group in plan.get("topics", []):
        if covered.intersection(group):
            continue
        pool = [r for r in ranked if set(group).intersection(r["signals"])]
        if pool:
            def relevance(r, group=group):
                title = set(re.findall(r"\w+", r["title"].casefold()))
                overlap = max(len(title.intersection(re.findall(r"\w+", q.casefold()))) for q in plan["queries"])
                return len(matches(r["title"], group)), overlap, r["score"]
            best = max(pool, key=relevance)
            ranked.remove(best)
            selected.append(best)
            covered.update(best["signals"])
    while ranked and len(selected) < 4:
        if plan.get("topics"):
            # Prefer another study on a requested topic over a companion dataset or a broad term match.
            pool = [r for r in ranked if any(set(g).intersection(r["signals"]) for g in plan["topics"])
                    and not any(s["title"].casefold() in r["abstract"].casefold() for s in selected)]
            if not pool:
                break
            phrases = {term.split()[-1] for term in terms if len(term.split()) > 1}
            best = max(pool, key=lambda r: (len(matches(r["abstract"], phrases)), r["score"]))
        else:
            best = max(ranked, key=lambda row: row["score"] + 3 * len(set(row["signals"]) - covered))
        ranked.remove(best)
        selected.append(best)
        covered.update(best["signals"])
    if document.get("evidence") == "abstract":
        for item in selected:
            item["abstract_only"] = True
    return selected


def uncovered(plan, refs):
    terms = {t for item in refs for t in item["signals"]}
    return [group for group in plan.get("topics", []) if not terms.intersection(group)]


def collect(folder, plan):
    ensure_unlinked(folder)
    target = folder / "literature.json"
    ensure_unlinked(target)
    if target.exists():
        raise ValueError("Search evidence already exists")
    hits, missed = [], []
    for query in plan["queries"]:
        try:
            hits.extend(sources.search([query]))
        except ValueError:
            missed.append(query)
    if not hits:
        raise ValueError("No public evidence retrieved. Check the connection and the public queries.")
    records = list(sources._unique(hits))
    for i, row in enumerate(records, 1):
        row["id"] = f"S{i}"
        row["sha256"] = sources._digest(row)
    document = dict(plan=digest(plan), records=records, missed=missed, evidence="abstract")
    chosen = candidates(plan, document)
    folder.mkdir(exist_ok=True)
    write(target, document)
    return dict(retrieved=len(records), missed=missed, shortlist=[
        {k: rec[k] for k in ("id", "title", "signals", "url")} for rec in chosen])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--allow-search", action="store_true", required=True)
    args = parser.parse_args()
    ensure_unlinked(args.plan)
    plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
    protocol(plan)
    print(json.dumps(collect(args.project / "study", plan)))

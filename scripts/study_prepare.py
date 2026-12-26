"""Prepare observation units for a reproducible study. No model, literature service or generated code."""
import argparse
import json
from pathlib import Path
import sys

from _publication_files import digest_file, ensure_unlinked
from autoresearch import digest, write_atomic
from event_prepare import locked
import research


def protocol(plan):
    if plan["design"] == "events":
        import _study_events as adapter
        fields = {"gaps_minutes"}
    elif plan["design"] in ("independent", "paired"):
        import _study_units as adapter
        fields = set()
    else:
        raise ValueError("Unknown design")
    optional = {"population", "unit_note", "topics"}
    if plan["design"] == "events":
        optional.add("history")
    if set(plan) - optional != fields | {"design", "queries", "concepts", "data"}:
        raise ValueError("Unexpected research plan fields")
    for key in ("population", "unit_note"):
        if key in plan and (not isinstance(plan[key], str) or not plan[key].strip()
                            or not plan[key].isprintable() or len(plan[key]) > 600):
            raise ValueError(f"Provide a short public {key} note")
    if "topics" in plan:
        topics = plan["topics"]
        if (not isinstance(topics, list) or not 1 <= len(topics) <= 4
                or any(not isinstance(group, list) or not group
                       or any(term not in plan["concepts"] for term in group) for group in topics)):
            raise ValueError("Use one to four groups of declared concepts for literature coverage")
    for name, limit, width in (("queries", 3, 180), ("concepts", 24, 60)):
        terms = plan[name]
        if (not isinstance(terms, list) or not 1 <= len(terms) <= limit
                or any(not isinstance(t, str) or not t.strip() or len(t) > width or len(t.splitlines()) != 1
                       for t in terms) or len(set(t.casefold() for t in terms)) != len(terms)):
            raise ValueError(f"Provide distinct public {name}")
    adapter.validate(plan)
    return adapter


def write(path, obj):
    ensure_unlinked(path)
    write_atomic(path, (json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))+"\n").encode(),
                 new=True)


def prepare(project, path):
    target = project / "study" / "observations.json"
    ensure_unlinked(target)
    ensure_unlinked(path)
    if target.exists():
        raise ValueError("Observations already exist. Open the project or prepare a new one.")
    plan = json.loads(path.read_text(encoding="utf-8-sig"))
    adapter = protocol(plan)
    question = research.read_project(project / "research.json")["question"]
    engine = digest_file(Path(adapter.__file__))
    observations = [adapter.reduce(path.parent, plan, src) for src in plan["data"]["sources"]]
    fingerprints = [f["sha256"] for obs in observations for f in obs["files"]]
    if len(set(fingerprints)) != len(fingerprints):
        raise ValueError("Duplicate data across sources")
    if engine != digest_file(Path(adapter.__file__)) or plan != json.loads(path.read_text(encoding="utf-8-sig")):
        raise ValueError("Input plan or adapter changed during preparation")
    data = dict(plan=plan, question=question, sources=observations, adapter=engine)
    if plan["design"] == "events":
        data["rate_format"] = "adaptive"
    data["sha256"] = digest(data)
    target.parent.mkdir(exist_ok=True)
    write(target, data)
    return {"prepared": True, "rows": sum(f["rows"] for obs in observations for f in obs["files"])}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--plan", type=Path, required=True)
    args = parser.parse_args()
    try:
        with locked(args.project):
            print(json.dumps(prepare(args.project, args.plan)))
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        sys.exit(2)
